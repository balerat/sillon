"""The run list: a filter box over a sortable table of runs."""

from PySide6.QtCore import (
    QItemSelection,
    QItemSelectionModel,
    QSortFilterProxyModel,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtWidgets import QHeaderView, QLineEdit, QTreeView, QVBoxLayout, QWidget

from sillongui import theme
from sillongui.models.run_model import SORT_ROLE, UUID_ROLE, build_run_model

__all__ = ["RunList"]

NAME_WIDTH = (120, 340)  # the Name column's first width: at least, at most


class RunList(QWidget):
    """The project's runs, newest first. Emits `selection_changed` on any change."""

    selection_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.search = QLineEdit(placeholderText="Filter runs (name, status, date…)")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(theme.icon("mdi6.magnify", "dim"), QLineEdit.LeadingPosition)

        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)  # match any column
        self.proxy.setSortRole(SORT_ROLE)
        self.search.textChanged.connect(self.proxy.setFilterFixedString)

        self.view = QTreeView()
        self.view.setModel(self.proxy)
        self.view.setRootIsDecorated(False)
        self.view.setSortingEnabled(True)
        self.view.setUniformRowHeights(True)
        self.view.setAlternatingRowColors(True)
        self.view.setSelectionMode(QTreeView.ExtendedSelection)
        self.view.setSelectionBehavior(QTreeView.SelectRows)
        self.view.setTextElideMode(Qt.ElideMiddle)  # run names differ at their ends
        self.view.header().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        selection = self.view.selectionModel()
        selection.selectionChanged.connect(lambda *_: self.selection_changed.emit())

        self._sorted_by_user = False
        self.view.header().sortIndicatorChanged.connect(self._note_user_sort)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.search)
        layout.addWidget(self.view)

    def set_runs(self, runs: list) -> None:
        """Shows `runs` (engine order, oldest first), keeping the selection and sort."""
        keep = self.selected_uuids()
        old = self.proxy.sourceModel()
        # Newest first, in the engine's order: it sorts by the timezone-correct
        # key, which the naive local `Date` column cannot reproduce.
        self.proxy.setSourceModel(build_run_model(list(reversed(runs)), self))
        if old is None:
            self._size_columns()
        else:
            old.deleteLater()
        if not self._sorted_by_user:
            self.view.header().setSortIndicator(-1, Qt.AscendingOrder)
        self.select(keep)
        self.selection_changed.emit()  # a model reset drops the selection silently

    def selected_uuids(self, chronological=False) -> list:
        """The uuids of the selected runs: top to bottom, or oldest first."""
        rows = self.view.selectionModel().selectedRows(0)
        if chronological:
            # Source rows are newest first, whatever column the view is sorted by.
            rows = sorted(rows, key=lambda i: -self.proxy.mapToSource(i).row())
        else:
            rows = sorted(rows, key=lambda i: i.row())
        return [index.data(UUID_ROLE) for index in rows]

    def select(self, uuids) -> None:
        wanted = set(uuids)
        selection = QItemSelection()
        for row in range(self.proxy.rowCount()):
            index = self.proxy.index(row, 0)
            if index.data(UUID_ROLE) in wanted:
                selection.select(index, index)
        self.view.selectionModel().select(
            selection, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows
        )

    def _size_columns(self) -> None:
        # The name is what tells runs apart, so it is sized first, to fit
        # (within reason), and stays draggable; the rest fit their content and
        # the last takes the slack.
        header = self.view.header()
        header.setResizeContentsPrecision(200)  # measure 200 rows, not ten thousand
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.Interactive)
        header.setStretchLastSection(True)
        fit = self.view.sizeHintForColumn(0) + 16
        header.resizeSection(0, max(NAME_WIDTH[0], min(fit, NAME_WIDTH[1])))
        # Then give back what overflows, once the scroll bar and the other
        # columns are laid out: a sideways scroll bar on first sight is clipping.
        QTimer.singleShot(0, self._unclip_name)

    def _unclip_name(self) -> None:
        header = self.view.header()
        overflow = header.length() - self.view.viewport().width()
        if overflow > 0:
            width = max(NAME_WIDTH[0], header.sectionSize(0) - overflow)
            header.resizeSection(0, width)

    def _note_user_sort(self, section, _order) -> None:
        self._sorted_by_user = section >= 0
