"""The main window: run list on the left, run details on the right."""

from PySide6.QtCore import QSortFilterProxyModel, Qt
from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QMainWindow,
    QSplitter,
    QTabWidget,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from sillongui.models.run_model import UUID_ROLE, build_run_model
from sillongui.project import ProjectHandle, load_run_details, load_runs
from sillongui.views.data_view import DataView
from sillongui.views.details_view import SourceView, ValueTable
from sillongui.views.errors import show_error
from sillongui.workers.task import run_in_pool

__all__ = ["MainWindow"]

TABS = ["Params", "Results", "Source", "Lineage", "Data", "Figures", "Output"]


class MainWindow(QMainWindow):
    def __init__(self, project: ProjectHandle):
        super().__init__()
        self.project = project
        self._tasks = []  # keep running tasks referenced until they report
        self.setWindowTitle(f"sillon — {project.name or project.root.name}")
        self.resize(1200, 750)

        # -- Left: searchable run list -- #
        self.search = QLineEdit(placeholderText="Filter runs (name, status, date…)")
        self.search.setClearButtonEnabled(True)

        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)  # match any column
        self.search.textChanged.connect(self.proxy.setFilterFixedString)

        self.run_view = QTreeView()
        self.run_view.setModel(self.proxy)
        self.run_view.setRootIsDecorated(False)
        self.run_view.setSortingEnabled(True)
        self.run_view.setUniformRowHeights(True)
        self.run_view.setSelectionMode(QTreeView.ExtendedSelection)
        self.run_view.setSelectionBehavior(QTreeView.SelectRows)
        self.run_view.selectionModel().selectionChanged.connect(self._on_selection_changed)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self.search)
        left_layout.addWidget(self.run_view)

        # -- Right: per-run tabs, filled in one milestone at a time -- #
        self.params_view = ValueTable()
        self.results_view = ValueTable()
        self.source_view = SourceView()
        self.data_view = DataView(project)
        built = {
            "Params": self.params_view,
            "Results": self.results_view,
            "Source": self.source_view,
            "Data": self.data_view,
        }
        self.tabs = QTabWidget()
        for name in TABS:
            self.tabs.addTab(built.get(name) or QWidget(), name)
        self._details_uuid = None  # the run the Params/Results/Source tabs are for

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([450, 750])
        self.setCentralWidget(splitter)

        # -- Status bar: which project, which database, which id -- #
        # Wrong-database resolution has happened before; these keep it visible.
        bar = self.statusBar()
        for text, tip in (
            (f"Project: {project.root}", "Resolved project root"),
            (f"DB: {project.db_path}", "Database opened (read-only)"),
            (f"project_id: {project.project_id or '(none)'}", "From .sillon/config.toml"),
        ):
            label = QLabel(text)
            label.setToolTip(tip)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            bar.addPermanentWidget(label)

        self.reload_runs()

    def reload_runs(self) -> None:
        """Reads the run list off the GUI thread."""
        self._tasks.append(
            run_in_pool(
                load_runs,
                self.project,
                on_finished=self._show_runs,
                on_failed=self._show_error,
            )
        )

    def selected_uuids(self) -> list:
        """The uuids of the selected runs, top to bottom."""
        rows = sorted(self.run_view.selectionModel().selectedRows(0), key=lambda i: i.row())
        return [index.data(UUID_ROLE) for index in rows]

    def closeEvent(self, event):
        self.data_view.close_file()
        super().closeEvent(event)

    def _on_selection_changed(self, *_):
        uuids = self.selected_uuids()
        uuid = uuids[0] if len(uuids) == 1 else None
        self._show_details(uuid)
        self.data_view.show_run(uuid)

    def _show_details(self, uuid) -> None:
        """Fills the Params, Results and Source tabs for one run (None: empties them)."""
        if uuid == self._details_uuid:
            return
        self._details_uuid = uuid
        self._fill_details({"parameters": [], "results": [], "source": None})
        if uuid is None:
            return
        self._tasks.append(
            run_in_pool(
                load_run_details,
                self.project,
                uuid,
                on_finished=lambda details, uuid=uuid: self._details_loaded(uuid, details),
                on_failed=lambda details, uuid=uuid: self._details_failed(uuid, details),
            )
        )

    def _details_loaded(self, uuid, details) -> None:
        self._forget_finished_tasks()
        if uuid == self._details_uuid:  # else the selection moved on meanwhile
            self._fill_details(details)

    def _details_failed(self, uuid, details) -> None:
        self._forget_finished_tasks()
        if uuid == self._details_uuid:
            show_error(self, "Could not load this run.", details)

    def _fill_details(self, details) -> None:
        self.params_view.set_rows(details["parameters"])
        self.results_view.set_rows(details["results"])
        self.source_view.set_source(details["source"])

    def _forget_finished_tasks(self) -> None:
        self._tasks = [task for task in self._tasks if not task.done]

    def _show_runs(self, runs: list) -> None:
        self._forget_finished_tasks()
        old = self.proxy.sourceModel()
        # Newest first, in the engine's order: it sorts by the timezone-correct
        # key, which the naive local `Date` column cannot reproduce.
        self.proxy.setSourceModel(build_run_model(list(reversed(runs)), self))
        if old is not None:
            old.deleteLater()
        self._on_selection_changed()  # a reset drops the selection without signalling
        self.run_view.header().setSortIndicator(-1, Qt.AscendingOrder)
        for column in range(self.proxy.columnCount()):
            self.run_view.resizeColumnToContents(column)
        self.statusBar().showMessage(f"{len(runs)} runs", 5000)

    def _show_error(self, details: str) -> None:
        self._forget_finished_tasks()
        show_error(self, "Could not load the runs.", details)
