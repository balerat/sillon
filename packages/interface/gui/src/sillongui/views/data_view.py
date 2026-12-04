"""The Data tab: the selected run's HDF5 glob in silx's tree and data viewer."""

import h5py
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSplitter, QStackedWidget, QVBoxLayout, QWidget
from silx.gui.data.DataViewerFrame import DataViewerFrame
from silx.gui.hdf5 import Hdf5TreeView

from sillongui import theme
from sillongui.project import ProjectHandle, glob_path
from sillongui.views.errors import show_error
from sillongui.workers.task import run_in_pool

__all__ = ["DataView"]


def open_glob(path):
    """Opens a glob read-only.

    No `locking=` here on purpose: file locking is off for the whole process
    (see `sillongui/__init__.py`), and an explicit flag that differed from
    silloncore's opens of the same file would make HDF5 refuse one of them.
    """
    return h5py.File(path, "r")


class DataView(QWidget):
    """Shows one run's glob at a time, and closes it when the run changes."""

    def __init__(self, project: ProjectHandle, parent=None):
        super().__init__(parent)
        self.project = project
        self.uuid = None  # the run being shown, or about to be
        self.h5file = None
        self._tasks = []

        self.tree = Hdf5TreeView()
        model = self.tree.findHdf5TreeModel()
        # A viewer: no dropping files in, no rearranging them.
        model.setFileDropEnabled(False)
        model.setFileMoveEnabled(False)
        self.tree.setAlternatingRowColors(True)
        self.viewer = DataViewerFrame()
        # silx paints its plots white; restyle each view as the viewer builds it.
        self.viewer.displayedViewChanged.connect(lambda *_: theme.style_plots(self.viewer))
        self.tree.selectionModel().selectionChanged.connect(self._show_selected_node)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.tree)
        splitter.addWidget(self.viewer)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([250, 550])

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
        self._tasks.append(
            run_in_pool(
                open_glob,
                path,
                on_finished=lambda h5file, uuid=uuid: self._attach(uuid, h5file),
                on_failed=lambda details, uuid=uuid: self._open_failed(uuid, path, details),
            )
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
        self._forget_finished_tasks()
        if uuid != self.uuid:
            h5file.close()  # the selection moved on while this was opening
            return
        self.h5file = h5file
        self.tree.findHdf5TreeModel().insertH5pyObject(h5file, text="glob.hdf5")
        self.tree.expandToDepth(1)  # file and its groups: result/score is in sight
        self.stack.setCurrentIndex(1)

    def _open_failed(self, uuid, path, details) -> None:
        self._forget_finished_tasks()
        if uuid != self.uuid:
            return
        self._show_message(f"Could not open this run's data.\n\n{path}")
        show_error(self, f"Could not open {path}", details)

    def _show_selected_node(self, *_):
        nodes = list(self.tree.selectedH5Nodes(ignoreBrokenLinks=False))
        self.viewer.setData(nodes[0] if len(nodes) == 1 else None)

    def _show_message(self, text) -> None:
        self.message.setText(text)
        self.stack.setCurrentIndex(0)

    def _forget_finished_tasks(self) -> None:
        self._tasks = [task for task in self._tasks if not task.done]
