"""The main window: run list on the left, run details on the right.

It owns no data logic: it routes the selection to the tabs, runs the toolbar's
commands through `project.py` off the GUI thread, and sends every failure to
one place (`_fail`).
"""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QLabel, QMainWindow, QSplitter, QTabWidget, QWidget

from sillongui import theme
from sillongui.project import ProjectHandle, diff_runs, export_runs, load_run_details, load_runs
from sillongui.views.data_view import DataView
from sillongui.views.details_view import ValueTable
from sillongui.views.errors import show_error
from sillongui.views.export_dialog import ExportDialog
from sillongui.views.figure_view import FigureView
from sillongui.views.output_view import OutputView
from sillongui.views.run_list import RunList
from sillongui.views.source_view import SourceView
from sillongui.views.widgets import ElidedLabel
from sillongui.workers.task import TaskRunner

__all__ = ["MainWindow"]

# Tabs not built yet: present, so the layout does not shift when they land.
PLANNED = {"Lineage": "Milestone 6"}
TABS = ["Params", "Results", "Source", "Lineage", "Data", "Figures", "Output"]

SELECT_ONE = "Select a run to see its {what}."
SEVERAL = "{count} runs selected — select one to see its {what}."


class MainWindow(QMainWindow):
    def __init__(self, project: ProjectHandle):
        super().__init__()
        self.project = project
        self._tasks = TaskRunner(self)
        self._details_uuid = None  # the run the Params/Results/Source/Figures tabs show
        label = project.name or project.root.name
        self.setWindowTitle(f"sillon — {label}")
        self.setWindowIcon(theme.icon("mdi6.waves", "foam"))
        self.resize(1400, 820)

        self.run_list = RunList()
        self.run_list.selection_changed.connect(self._on_selection_changed)

        self.params_view = ValueTable(SELECT_ONE.format(what="parameters"))
        self.results_view = ValueTable(SELECT_ONE.format(what="results"))
        self.source_view = SourceView()
        self.figure_view = FigureView(SELECT_ONE.format(what="figures"))
        self.figure_view.used_clicked.connect(self.reveal)
        self.figure_view.failed.connect(self._fail)
        self.data_view = DataView(project)
        self.data_view.failed.connect(self._fail)
        self.output_view = OutputView()
        built = {
            "Params": self.params_view,
            "Results": self.results_view,
            "Source": self.source_view,
            "Data": self.data_view,
            "Figures": self.figure_view,
            "Output": self.output_view,
        }
        self.tabs = QTabWidget(documentMode=True)
        for name in TABS:
            index = self.tabs.addTab(built.get(name) or QWidget(), name)
            if name in PLANNED:
                self.tabs.setTabEnabled(index, False)
                self.tabs.setTabToolTip(index, f"Not built yet ({PLANNED[name]}).")

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.run_list)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([660, 740])
        self.setCentralWidget(splitter)

        self._build_toolbar(label)
        self._build_status_bar()
        self._on_selection_changed()
        self.reload_runs()

    # -- Building -- #

    def _build_toolbar(self, label: str) -> None:
        toolbar = self.addToolBar("Commands")
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(18, 18))
        toolbar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        toolbar.addWidget(QLabel(theme.wordmark(label), objectName="wordmark"))

        def action(text, icon, tip, slot):
            act = QAction(theme.icon(icon), text, self, toolTip=tip)
            act.triggered.connect(slot)
            toolbar.addAction(act)
            return act

        self.diff_action = action(
            "Diff", "mdi6.vector-difference", "Compare two selected runs (sillon diff)",
            self.diff_selected,
        )
        self.export_action = action(
            "Export…", "mdi6.package-variant-closed", "Bundle the selected runs (sillon export)",
            self.export_selected,
        )
        self.refresh_action = action(
            "Refresh", "mdi6.refresh", "Reload the run list (F5)", self.reload_runs
        )
        self.refresh_action.setShortcut(QKeySequence.Refresh)
        for act in (self.diff_action, self.export_action, self.refresh_action):
            toolbar.widgetForAction(act).setCursor(Qt.PointingHandCursor)
            toolbar.widgetForAction(act).setObjectName("command")

    def _build_status_bar(self) -> None:
        # Which project, which database, which id: wrong-database resolution
        # has happened before, and these keep it visible.
        bar = self.statusBar()
        self.run_count = QLabel()
        bar.addWidget(self.run_count)
        for text, tip in (
            (str(self.project.root), "Project root"),
            (f"DB {self.project.db_path}", "Database, opened read-only"),
            (f"id {self.project.project_id or '(none)'}", "project_id, from .sillon/config.toml"),
        ):
            label = ElidedLabel(text)
            label.setToolTip(f"{tip}\n{text}")
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            bar.addPermanentWidget(label, 1)

    # -- Commands -- #

    def reload_runs(self) -> None:
        """Reads the run list off the GUI thread; the selection survives it."""
        self._tasks.run(
            load_runs,
            self.project,
            on_finished=self._show_runs,
            on_failed=lambda details: self._fail("Could not load the runs.", details),
        )

    def diff_selected(self) -> None:
        """`sillon diff` on the two selected runs, the older one as baseline."""
        uuids = self.run_list.selected_uuids(chronological=True)
        if len(uuids) != 2:
            return
        self._tasks.run(
            diff_runs,
            self.project,
            *uuids,
            on_finished=self._show_diff,
            on_failed=lambda details: self._fail("Diff failed.", details),
        )

    def export_selected(self, *_, destination=None) -> None:
        """`sillon export` of the selected runs, into a folder the user picks.

        `destination` (`(folder, with_data)`) skips the dialog; tests use it.
        """
        uuids = self.run_list.selected_uuids(chronological=True)
        if not uuids:
            return
        destination = destination or ExportDialog.ask(len(uuids), self)
        if destination is None:
            return
        folder, with_data = destination
        self.output_view.log(f"export: writing {len(uuids)} run(s) into {folder}…")
        self._tasks.run(
            export_runs,
            self.project,
            uuids,
            folder,
            with_data,
            on_finished=self._show_export,
            on_failed=lambda details: self._fail("Export failed.", details),
        )

    def reveal(self, name: str) -> None:
        """Shows the parameter or result `name` of the run on display."""
        for view in (self.params_view, self.results_view):
            for row in range(view.rowCount()):
                if view.item(row, 0).text() == name:
                    self.tabs.setCurrentWidget(view)
                    view.selectRow(row)
                    view.scrollToItem(view.item(row, 0))
                    return

    def closeEvent(self, event):
        self.data_view.close_file()
        super().closeEvent(event)

    # -- Selection -- #

    def _on_selection_changed(self) -> None:
        uuids = self.run_list.selected_uuids()
        self.diff_action.setEnabled(len(uuids) == 2)
        self.export_action.setEnabled(len(uuids) >= 1)
        uuid = uuids[0] if len(uuids) == 1 else None
        self._show_details(uuid, len(uuids))
        self.data_view.show_run(uuid)

    def _show_details(self, uuid, count) -> None:
        """Fills the Params, Results, Source and Figures tabs for one run (None: empties them)."""
        template = SEVERAL if count > 1 else SELECT_ONE
        self.params_view.set_empty_text(template.format(count=count, what="parameters"))
        self.results_view.set_empty_text(template.format(count=count, what="results"))
        self.figure_view.set_empty_text(template.format(count=count, what="figures"))
        if uuid == self._details_uuid:
            return
        self._details_uuid = uuid
        self._fill_details({"parameters": [], "results": [], "sources": [], "figures": []})
        if uuid is None:
            return
        self._tasks.run(
            load_run_details,
            self.project,
            uuid,
            on_finished=lambda details, uuid=uuid: self._details_loaded(uuid, details),
            on_failed=lambda details, uuid=uuid: self._details_failed(uuid, details),
        )

    def _details_loaded(self, uuid, details) -> None:
        if uuid != self._details_uuid:
            return  # the selection moved on while this was loading
        self.params_view.set_empty_text("This run logged no parameters.")
        self.results_view.set_empty_text("This run logged no results.")
        self.figure_view.set_empty_text("This run logged no figures.")
        self._fill_details(details)

    def _details_failed(self, uuid, details) -> None:
        if uuid == self._details_uuid:
            self._fail("Could not load this run.", details)

    def _fill_details(self, details) -> None:
        self.params_view.set_rows(details["parameters"])
        self.results_view.set_rows(details["results"])
        self.source_view.set_sources(details["sources"])
        known = [name for name, _ in details["parameters"] + details["results"]]
        self.figure_view.set_figures(details["figures"], known)

    # -- Results -- #

    def _show_runs(self, runs: list) -> None:
        self.run_list.set_runs(runs)
        self.run_count.setText(f"{len(runs)} runs")

    def _show_diff(self, diff: dict) -> None:
        baseline, target = (run["name"] for run in diff["runs"])
        results = diff["results"].values()
        changed = sum(entry["status"] == "changed" for entry in results)
        unread = sum(entry["status"] == "unknown" for entry in results)
        params = len(diff["parameters"]["changed"])
        self.output_view.log(
            f"diff {baseline} → {target}: {params} parameter(s) and {changed} result(s) changed"
            + (f", {unread} not compared (too large to read)" if unread else "")
        )
        self.output_view.show_diff(diff)
        self.tabs.setCurrentWidget(self.output_view)

    def _show_export(self, result: dict) -> None:
        size_mb = result["bytes"] / (1024 * 1024)
        kind = "with data" if result["with_data"] else "index only"
        runs = len(result["runs"])
        self.output_view.log(
            f"export: wrote {result['path']} ({runs} run(s), {kind}, {size_mb:.1f} MB)"
        )
        for missing in result["skipped_data"]:
            self.output_view.log(
                f"export: ⚠ no {missing['group']} data on disk for run {missing['uuid']}; "
                "it is in the bundle without it"
            )
        self.tabs.setCurrentWidget(self.output_view)

    def _fail(self, message: str, details: str) -> None:
        """Every failure: logged where it was caught, then shown and kept in Output."""
        self.output_view.log(f"✖ {message} {details.strip().splitlines()[-1]}")
        show_error(self, message, details)
