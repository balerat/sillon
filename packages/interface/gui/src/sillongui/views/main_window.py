"""The main window: run list on the left, run details on the right."""

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QSortFilterProxyModel, Qt
from PySide6.QtGui import QAction, QKeySequence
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

from sillongui import theme
from sillongui.models.run_model import SORT_ROLE, UUID_ROLE, build_run_model
from sillongui.project import (
    ProjectHandle,
    diff_runs,
    export_runs,
    load_run_details,
    load_runs,
)
from sillongui.views.data_view import DataView
from sillongui.views.details_view import SourceView, ValueTable
from sillongui.views.errors import show_error
from sillongui.views.export_dialog import ExportDialog
from sillongui.views.output_view import OutputView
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
        self.proxy.setSortRole(SORT_ROLE)
        self.search.textChanged.connect(self.proxy.setFilterFixedString)

        self.run_view = QTreeView()
        self.run_view.setModel(self.proxy)
        self.run_view.setRootIsDecorated(False)
        self.run_view.setSortingEnabled(True)
        self.run_view.setUniformRowHeights(True)
        self.run_view.setAlternatingRowColors(True)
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
        self.output_view = OutputView()
        built = {
            "Params": self.params_view,
            "Results": self.results_view,
            "Source": self.source_view,
            "Data": self.data_view,
            "Output": self.output_view,
        }
        self.tabs = QTabWidget()
        for name in TABS:
            self.tabs.addTab(built.get(name) or QWidget(), name)
        self._details_uuid = None  # the run the Params/Results/Source tabs are for

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([560, 900])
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

        # -- Toolbar: the CLI commands, on the selection -- #
        toolbar = self.addToolBar("Commands")
        toolbar.setMovable(False)
        wordmark = QLabel(
            f"<span style='color:{theme.c('foam')}; font-weight:bold; font-size:15px'>sillon</span>"
            f"<span style='color:{theme.DIM}'>&nbsp;&nbsp;/&nbsp;&nbsp;</span>"
            f"<span style='color:{theme.c('spray')}'>{project.name or project.root.name}</span>",
            objectName="wordmark",
        )
        toolbar.addWidget(wordmark)
        self.diff_action = QAction("Diff", self, toolTip="Compare two selected runs (sillon diff)")
        self.diff_action.triggered.connect(self.diff_selected)
        self.export_action = QAction("Export…", self, toolTip="Bundle the selected runs (sillon export)")
        self.export_action.triggered.connect(self.export_selected)
        self.refresh_action = QAction("Refresh", self, toolTip="Reload the run list (F5)")
        self.refresh_action.setShortcut(QKeySequence.Refresh)
        self.refresh_action.triggered.connect(self.reload_runs)
        for action in (self.diff_action, self.export_action, self.refresh_action):
            toolbar.addAction(action)

        self._sorted_by_user = False
        self.run_view.header().sortIndicatorChanged.connect(self._note_user_sort)
        self._update_actions()
        self.reload_runs()

    # -- Commands -- #

    def reload_runs(self) -> None:
        """Reads the run list off the GUI thread; the selection survives it."""
        self._tasks.append(
            run_in_pool(
                load_runs,
                self.project,
                on_finished=lambda runs, keep=self.selected_uuids(): self._show_runs(runs, keep),
                on_failed=lambda details: self._fail("Could not load the runs.", details),
            )
        )

    def diff_selected(self) -> None:
        """`sillon diff` on the two selected runs, the older one as baseline."""
        uuids = self.selected_uuids(chronological=True)
        if len(uuids) != 2:
            return
        baseline, target = uuids
        self._tasks.append(
            run_in_pool(
                diff_runs,
                self.project,
                baseline,
                target,
                on_finished=self._show_diff,
                on_failed=lambda details: self._fail("Diff failed.", details),
            )
        )

    def export_selected(self, *_, destination=None) -> None:
        """`sillon export` of the selected runs, into a folder the user picks.

        `destination` (`(folder, with_data)`) skips the dialog; tests use it.
        """
        uuids = self.selected_uuids(chronological=True)
        if not uuids:
            return
        destination = destination or ExportDialog.ask(len(uuids), self)
        if destination is None:
            return
        folder, with_data = destination
        self.output_view.log(f"export: writing {len(uuids)} run(s) into {folder}…")
        self._tasks.append(
            run_in_pool(
                export_runs,
                self.project,
                uuids,
                folder,
                with_data,
                on_finished=self._show_export,
                on_failed=lambda details: self._fail("Export failed.", details),
            )
        )

    def selected_uuids(self, chronological=False) -> list:
        """The uuids of the selected runs: top to bottom, or oldest first."""
        rows = self.run_view.selectionModel().selectedRows(0)
        if chronological:
            # Source rows are newest first, whatever column the view is sorted by.
            rows = sorted(rows, key=lambda i: -self.proxy.mapToSource(i).row())
        else:
            rows = sorted(rows, key=lambda i: i.row())
        return [index.data(UUID_ROLE) for index in rows]

    def closeEvent(self, event):
        self.data_view.close_file()
        super().closeEvent(event)

    def _on_selection_changed(self, *_):
        self._update_actions()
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
            self._fail("Could not load this run.", details)

    def _fill_details(self, details) -> None:
        self.params_view.set_rows(details["parameters"])
        self.results_view.set_rows(details["results"])
        self.source_view.set_source(details["source"])

    def _forget_finished_tasks(self) -> None:
        self._tasks = [task for task in self._tasks if not task.done]

    def _show_runs(self, runs: list, keep=()) -> None:
        self._forget_finished_tasks()
        first_load = self.proxy.sourceModel() is None
        old = self.proxy.sourceModel()
        # Newest first, in the engine's order: it sorts by the timezone-correct
        # key, which the naive local `Date` column cannot reproduce.
        self.proxy.setSourceModel(build_run_model(list(reversed(runs)), self))
        if old is not None:
            old.deleteLater()
        if not self._sorted_by_user:
            self.run_view.header().setSortIndicator(-1, Qt.AscendingOrder)
        self._select(keep)
        self._on_selection_changed()  # a reset drops the selection without signalling
        if first_load:
            for column in range(self.proxy.columnCount()):
                self.run_view.resizeColumnToContents(column)
        self.statusBar().showMessage(f"{len(runs)} runs", 5000)

    def _select(self, uuids) -> None:
        wanted = set(uuids)
        selection = QItemSelection()
        for row in range(self.proxy.rowCount()):
            index = self.proxy.index(row, 0)
            if index.data(UUID_ROLE) in wanted:
                selection.select(index, index)
        self.run_view.selectionModel().select(
            selection, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows
        )

    def _note_user_sort(self, section, _order) -> None:
        self._sorted_by_user = section >= 0

    def _update_actions(self) -> None:
        count = len(self.run_view.selectionModel().selectedRows(0))
        self.diff_action.setEnabled(count == 2)
        self.export_action.setEnabled(count >= 1)

    def _show_diff(self, diff: dict) -> None:
        self._forget_finished_tasks()
        baseline, target = (run["name"] for run in diff["runs"])
        results = diff["results"].values()
        changed = sum(entry["status"] == "changed" for entry in results)
        unread = sum(entry["status"] == "unknown" for entry in results)
        self.output_view.log(
            f"diff {baseline} → {target}: {len(diff['parameters']['changed'])} parameter(s) "
            f"and {changed} result(s) changed"
            + (f", {unread} not compared (too large to read)" if unread else "")
        )
        self.output_view.show_diff(diff)
        self.tabs.setCurrentWidget(self.output_view)

    def _show_export(self, result: dict) -> None:
        self._forget_finished_tasks()
        size_mb = result["bytes"] / (1024 * 1024)
        kind = "with data" if result["with_data"] else "index only"
        self.output_view.log(
            f"export: wrote {result['path']} ({len(result['runs'])} run(s), {kind}, {size_mb:.1f} MB)"
        )
        for missing in result["skipped_data"]:
            self.output_view.log(
                f"export: ⚠ no {missing['group']} data on disk for run {missing['uuid']}; "
                "it is in the bundle without it"
            )
        self.tabs.setCurrentWidget(self.output_view)

    def _fail(self, message: str, details: str) -> None:
        """Every failure: logged where it was caught, then shown and kept in Output."""
        self._forget_finished_tasks()
        self.output_view.log(f"✖ {message} {details.strip().splitlines()[-1]}")
        show_error(self, message, details)
