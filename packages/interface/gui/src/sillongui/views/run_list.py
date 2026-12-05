"""The run list: a query bar over a sortable table of runs.

Plain words filter here, on the text of any column. Query terms go to the
engine: the list emits `query_requested(token, criteria)`, its owner runs
`project.find_runs` off the GUI thread and answers with `show_matches(token,
names)`. The token drops answers to queries the user has since retyped.
"""

from PySide6.QtCore import (
    QItemSelection,
    QItemSelectionModel,
    QSize,
    QSortFilterProxyModel,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtWidgets import QHeaderView, QTreeView, QVBoxLayout, QWidget

from sillongui.models.run_model import COLUMNS, SORT_ROLE, UUID_ROLE, build_run_model
from sillongui.views.query_bar import QueryBar

__all__ = ["RunList"]

NAME_WIDTH = (120, 340)  # the Name column's first width: at least, at most


class _RunFilter(QSortFilterProxyModel):
    """Keeps the runs a query matched (by name), whose text has every word."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.names = None  # None: no query, every run
        self.words = []

    def set_filter(self, names, words) -> None:
        self.beginFilterChange()
        self.names = names
        self.words = [word.lower() for word in words]
        self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def filterAcceptsRow(self, row, parent):
        model = self.sourceModel()
        if self.names is not None and model.index(row, 0, parent).data() not in self.names:
            return False
        if self.words:
            text = " ".join(
                str(model.index(row, column, parent).data() or "")
                for column in range(model.columnCount())
            ).lower()
            return all(word in text for word in self.words)
        return True


class RunList(QWidget):
    """The project's runs, newest first. Emits `selection_changed` on any change."""

    selection_changed = Signal()
    query_requested = Signal(int, dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.query_bar = QueryBar()
        self.query_bar.changed.connect(self._on_query)
        self.query_bar.dismissed.connect(lambda: self.view.setFocus(Qt.OtherFocusReason))
        self.search = self.query_bar.edit
        self._query = None  # the query on display, or being answered
        self._token = 0
        self._runs = []
        self.relative_dates = False

        # A card: the window's background shows around it.
        self.setObjectName("card")
        self.setAttribute(Qt.WA_StyledBackground)

        self.proxy = _RunFilter(self)
        self.proxy.setSortRole(SORT_ROLE)

        self.view = QTreeView()
        self.view.setModel(self.proxy)
        self.view.setRootIsDecorated(False)
        self.view.setSortingEnabled(True)
        self.view.setUniformRowHeights(True)
        self.view.setSelectionMode(QTreeView.ExtendedSelection)
        self.view.setSelectionBehavior(QTreeView.SelectRows)
        self.view.setTextElideMode(Qt.ElideMiddle)  # run names differ at their ends
        self.view.setIconSize(QSize(8, 8))  # the status dots
        self.view.header().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        selection = self.view.selectionModel()
        selection.selectionChanged.connect(lambda *_: self.selection_changed.emit())

        self._sorted_by_user = False
        self.view.header().sortIndicatorChanged.connect(self._note_user_sort)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 6)
        layout.setSpacing(8)
        layout.addWidget(self.query_bar)
        layout.addWidget(self.view)

    def set_runs(self, runs: list) -> None:
        """Shows `runs` (engine order, oldest first), keeping the selection and sort."""
        self._runs = runs
        keep = self.selected_uuids()
        old = self.proxy.sourceModel()
        # Newest first, in the engine's order: it sorts by the timezone-correct
        # key, which the naive local `Date` column cannot reproduce.
        model = build_run_model(list(reversed(runs)), self, self.relative_dates)
        self.proxy.setSourceModel(model)
        if old is None:
            self._size_columns()
        else:
            old.deleteLater()
        if not self._sorted_by_user:
            self.view.header().setSortIndicator(-1, Qt.AscendingOrder)
        self.select(keep)
        self.selection_changed.emit()  # a model reset drops the selection silently
        if self._query is not None and self._query.is_query:
            self._on_query(self._query)  # new runs may match: ask again
        else:
            self._report()

    def set_relative_dates(self, relative: bool) -> None:
        """Dates as `3 h ago` or as stamps; the runs are redrawn, nothing reread."""
        if relative != self.relative_dates:
            self.relative_dates = relative
            if self.proxy.sourceModel() is not None:
                self.set_runs(self._runs)

    def refit_columns(self) -> None:
        """Columns sized again, after the text size changed."""
        if self.proxy.sourceModel() is not None:
            self._size_columns()

    def sort_state(self) -> tuple[int, int]:
        """The column the user sorted by (-1: engine order) and its order."""
        header = self.view.header()
        if not self._sorted_by_user:
            return -1, 0
        return header.sortIndicatorSection(), int(header.sortIndicatorOrder() == Qt.DescendingOrder)

    def restore_sort(self, column: int, descending: int) -> None:
        if 0 <= column < len(COLUMNS):
            self.view.sortByColumn(column, Qt.DescendingOrder if descending else Qt.AscendingOrder)

    def selected_uuids(self, chronological=False) -> list:
        """The uuids of the selected runs: top to bottom, or oldest first."""
        rows = self.view.selectionModel().selectedRows(0)
        if chronological:
            # Source rows are newest first, whatever column the view is sorted by.
            rows = sorted(rows, key=lambda i: -self.proxy.mapToSource(i).row())
        else:
            rows = sorted(rows, key=lambda i: i.row())
        return [index.data(UUID_ROLE) for index in rows]

    def name_of(self, uuid) -> str:
        model = self.proxy.sourceModel()
        for row in range(model.rowCount() if model is not None else 0):
            index = model.index(row, 0)
            if index.data(UUID_ROLE) == uuid:
                return index.data()
        return str(uuid)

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

    def show_matches(self, token: int, names) -> None:
        """The engine's answer to query `token`: the names of the runs it matched."""
        if token != self._token:
            return  # retyped since
        self._apply(set(names), self._query.words)

    def show_query_error(self, token: int, message: str) -> None:
        if token == self._token:
            self.query_bar.show_error(message)

    def _on_query(self, query) -> None:
        self._query = query
        self._token += 1
        if query is None:
            self._apply(None, [])
        elif query.is_query:
            self.query_bar.show_busy()
            self.query_requested.emit(self._token, query.criteria)
        else:
            self._apply(None, query.words)

    def _apply(self, names, words) -> None:
        self.proxy.set_filter(names, words)
        self.selection_changed.emit()  # a filtered-out run is no longer selected
        self._report()

    def _report(self) -> None:
        model = self.proxy.sourceModel()
        total = model.rowCount() if model is not None else 0
        self.query_bar.show_result(self.proxy.rowCount(), total, self._query)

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
