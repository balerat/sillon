"""The Data tab: the selected run's HDF5 glob in silx's tree and data viewer."""

import logging
import math
import traceback

import h5py
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHeaderView,
    QLabel,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from silx.gui.data.DataViewerFrame import DataViewerFrame
from silx.gui.hdf5 import Hdf5TreeModel, Hdf5TreeView

from sillongui import theme
from sillongui.project import ProjectHandle, glob_path
from sillongui.workers.task import TaskRunner

__all__ = ["DataView", "display_data"]

logger = logging.getLogger(__name__)

# What silx may read for one view of one dataset. Its axis selector reads the
# whole displayed frame, three times over, so this keeps a selection's peak
# near the 100 MB limit (`project.MAX_LOAD_BYTES`).
PREVIEW_BYTES = 32 * 1024 * 1024


def display_data(dataset, budget=None):
    """What to hand silx for `dataset`: `(data, note)`.

    silx reads one frame at a time: the last two axes (the last one for a 1D
    dataset). Where a frame fits the budget, the dataset itself goes through,
    lazy, and `note` is None. Where it does not, `data` is a preview read here
    within the budget (index 0 of any leading axis, then the frame's top-left
    corner), and `note` says what is shown.
    """
    budget = PREVIEW_BYTES if budget is None else budget
    if not isinstance(dataset, h5py.Dataset) or dataset.dtype.kind not in "biufc":
        return dataset, None  # strings, compounds: silx reads them as they are
    shape, itemsize = dataset.shape, dataset.dtype.itemsize
    if len(shape) == 0 or itemsize * math.prod(shape[-2:]) <= budget:
        return dataset, None

    lead = (0,) * max(len(shape) - 2, 0)
    frame = shape[len(lead):]
    cols = min(frame[-1], max(1, budget // itemsize))
    rows = min(frame[0], max(1, budget // (itemsize * cols))) if len(frame) == 2 else None
    corner = (slice(0, rows), slice(0, cols)) if rows else (slice(0, cols),)
    data = dataset[lead + corner]

    shown = " × ".join(f"0–{n - 1} of {total}" for n, total in zip(data.shape, frame, strict=True))
    where = "".join(f"[{i}]" for i in lead)
    note = (
        f"Preview of {where}[{shown}] — {data.nbytes / 1e6:.0f} of "
        f"{itemsize * math.prod(shape) / 1e6:.0f} MB. "
        "The whole frame is too large to read for display."
    )
    return data, note


def open_glob(path):
    """Opens a glob read-only.

    No `locking=` here on purpose: file locking is off for the whole process
    (see `sillongui/__init__.py`), and an explicit flag that differed from
    silloncore's opens of the same file would make HDF5 refuse one of them.
    """
    return h5py.File(path, "r")


class DataView(QWidget):
    """Shows one run's glob at a time, and closes it when the run changes.

    Emits `failed(message, traceback)` when a glob cannot be opened.
    """

    failed = Signal(str, str)

    def __init__(self, project: ProjectHandle, parent=None):
        super().__init__(parent)
        self.project = project
        self.uuid = None  # the run being shown, or about to be
        self.h5file = None
        self._tasks = TaskRunner(self)

        self.tree = Hdf5TreeView()
        model = self.tree.findHdf5TreeModel()
        # A viewer: no dropping files in, no rearranging them.
        model.setFileDropEnabled(False)
        model.setFileMoveEnabled(False)
        self.tree.setAlternatingRowColors(True)
        # Name, type and shape; silx's value/description/node/link columns
        # only squeeze those three into clipping.
        self.tree.header().setSections(
            [Hdf5TreeModel.NAME_COLUMN, Hdf5TreeModel.TYPE_COLUMN, Hdf5TreeModel.SHAPE_COLUMN]
        )
        self.viewer = DataViewerFrame()
        self.notice = QLabel(objectName="dataNotice", wordWrap=True)
        self.notice.hide()
        # silx paints its plots white; restyle each view as the viewer builds it.
        self.viewer.displayedViewChanged.connect(lambda *_: theme.style_plots(self.viewer))
        self.tree.selectionModel().selectionChanged.connect(self._show_selected_node)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.tree)
        viewer_pane = QWidget()
        viewer_layout = QVBoxLayout(viewer_pane)
        viewer_layout.setContentsMargins(0, 0, 0, 0)
        viewer_layout.setSpacing(0)
        viewer_layout.addWidget(self.notice)
        viewer_layout.addWidget(self.viewer)
        splitter.addWidget(viewer_pane)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([330, 550])

        self.message = QLabel(alignment=Qt.AlignCenter, objectName="emptyState")
        self.message.setWordWrap(True)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.message)
        self.stack.addWidget(splitter)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)
        self._show_message("Select one run to browse its data.")

    # -- Public -- #

    def show_run(self, uuid) -> None:
        """Switches to run `uuid` (None: no run). Opens its glob off the GUI thread."""
        if uuid == self.uuid:
            return
        self.close_file()
        self.uuid = uuid
        if uuid is None:
            self._show_message("Select one run to browse its data.")
            return

        path = glob_path(self.project, uuid)
        if not path.is_file():
            # Not an error: runs that logged no arrays, pruned runs, imported stubs.
            self._show_message(f"This run has no HDF5 data.\n\n{path}")
            return
        self._show_message("Opening…")
        self._tasks.run(
            open_glob,
            path,
            on_finished=lambda h5file, uuid=uuid: self._attach(uuid, h5file),
            on_failed=lambda details, uuid=uuid: self._open_failed(uuid, path, details),
        )

    def close_file(self) -> None:
        """Detaches the viewer and tree from the open glob, then closes it."""
        self.viewer.setData(None)
        self.tree.findHdf5TreeModel().clear()
        if self.h5file is not None:
            self.h5file.close()
            self.h5file = None

    # -- Internals -- #

    def _attach(self, uuid, h5file) -> None:
        if uuid != self.uuid:
            h5file.close()  # the selection moved on while this was opening
            return
        self.h5file = h5file
        self.tree.findHdf5TreeModel().insertH5pyObject(h5file, text="glob.hdf5")
        self.tree.expandToDepth(1)  # file and its groups: result/score is in sight
        # Fit the names and types shown now; "complex128" is wider than the default.
        self.tree.header().resizeSections(QHeaderView.ResizeToContents)
        self.stack.setCurrentIndex(1)

    def _open_failed(self, uuid, path, details) -> None:
        if uuid != self.uuid:
            return
        self._show_message(f"Could not open this run's data.\n\n{path}")
        self.failed.emit(f"Could not open {path}.", details)

    def _show_selected_node(self, *_):
        nodes = list(self.tree.selectedH5Nodes(ignoreBrokenLinks=False))
        node = nodes[0] if len(nodes) == 1 else None
        data, note = (node, None) if node is None else self._fit(node)
        self.notice.setText(note or "")
        self.notice.setVisible(note is not None)
        self.viewer.setData(data)

    def _fit(self, node):
        """The node itself, or a preview of it where silx would read too much."""
        try:
            data, note = display_data(node.h5py_object)
        except Exception:
            logger.exception("Could not read a preview of %s", node.local_name)
            self.failed.emit(f"Could not read {node.local_name}.", traceback.format_exc())
            return None, f"Could not read {node.local_name}: see the Output tab."
        return (node, None) if note is None else (data, note)

    def _show_message(self, text) -> None:
        self.message.setText(text)
        self.stack.setCurrentIndex(0)
