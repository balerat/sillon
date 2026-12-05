"""The main window: run list on the left, run details on the right.

It owns no data logic: it routes the selection to the tabs, runs the toolbar's
commands through `project.py` off the GUI thread, and sends every failure to
one place (`_fail`).
"""

import logging
from dataclasses import replace
from html import escape
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSplitter,
    QStyle,
    QStyleOption,
    QTabWidget,
    QWidget,
)
from silloncommon import __version__ as SILLON_VERSION

from sillongui import preferences, theme
from sillongui.project import (
    ProjectHandle,
    delete_runs,
    diff_runs,
    export_runs,
    find_runs,
    load_run_details,
    load_runs,
    load_vocabulary,
    rename_run,
)
from sillongui.views.data_tab import DataTab, prewarm
from sillongui.views.details_view import ValueTable
from sillongui.views.errors import show_error
from sillongui.views.export_dialog import ExportDialog
from sillongui.views.figure_view import FigureView
from sillongui.views.output_view import OutputView
from sillongui.views.run_list import RunList
from sillongui.views.settings_dialog import SettingsDialog
from sillongui.views.source_view import SourceView
from sillongui.views.title_bar import IS_MAC, TitleToolBar
from sillongui.views.vibrancy import attach as attach_blur
from sillongui.views.widgets import ElidedLabel
from sillongui.workers.task import TaskRunner

__all__ = ["MainWindow"]

logger = logging.getLogger(__name__)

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
        self._blur = None
        self._blur_tried = False
        if QGuiApplication.platformName() == "cocoa":
            # Before the native window exists: the blur shows through it.
            self.setAttribute(Qt.WA_TranslucentBackground)

        self.run_list = RunList()
        self.run_list.selection_changed.connect(self._on_selection_changed)
        self.run_list.query_requested.connect(self._run_query)

        self.params_view = ValueTable(SELECT_ONE.format(what="parameters"))
        self.results_view = ValueTable(SELECT_ONE.format(what="results"))
        self.source_view = SourceView()
        self.figure_view = FigureView(SELECT_ONE.format(what="figures"))
        self.figure_view.used_clicked.connect(self.reveal)
        self.figure_view.failed.connect(self._fail)
        self.data_tab = DataTab(project)  # silx is built on the tab's first visit
        self.data_tab.failed.connect(self._fail)
        self.output_view = OutputView()
        built = {
            "Params": self.params_view,
            "Results": self.results_view,
            "Source": self.source_view,
            "Data": self.data_tab,
            "Figures": self.figure_view,
            "Output": self.output_view,
        }
        self.tabs = QTabWidget(documentMode=True)
        self.tabs.tabBar().setDrawBase(False)  # no rule across the window above the pane
        for name in TABS:
            index = self.tabs.addTab(built.get(name) or QWidget(), name)
            if name in PLANNED:
                self.tabs.setTabEnabled(index, False)
                self.tabs.setTabToolTip(index, f"Not built yet ({PLANNED[name]}).")

        self.splitter = splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.run_list)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([660, 740])
        splitter.setChildrenCollapsible(False)
        # The cards float on the window's background, with a margin around them.
        central = QWidget(objectName="central")
        layout = QHBoxLayout(central)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.addWidget(splitter)
        self.setCentralWidget(central)

        self._build_toolbar(label)
        self._build_menus()
        self._build_status_bar()
        self._on_selection_changed()
        self._fit_tabs()
        prefs = preferences.current()
        self.run_list.relative_dates = prefs.relative_dates
        preferences.hub().changed.connect(self._apply_preferences)
        if prefs.restore_layout:
            self.restore_layout()
        self.reload_runs()

    # -- Building -- #

    def _build_toolbar(self, label: str) -> None:
        toolbar = TitleToolBar("Commands", self)
        self.addToolBar(toolbar)
        self.toolbar = toolbar
        toolbar.setIconSize(QSize(18, 18))
        toolbar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        toolbar.addWidget(QLabel(theme.wordmark(label), objectName="wordmark"))

        def action(text, icon, tip, slot, shortcut):
            act = QAction(theme.icon(icon), text, self, shortcut=shortcut)
            act.setToolTip(f"{tip} ({act.shortcut().toString(QKeySequence.NativeText)})")
            act.triggered.connect(slot)
            toolbar.addAction(act)
            return act

        self.diff_action = action(
            "Diff", "mdi6.vector-difference", "Compare the two selected runs (sillon diff)",
            self.diff_selected, QKeySequence("Ctrl+D"),
        )
        self.export_action = action(
            "Export…", "mdi6.package-variant-closed", "Bundle the selected runs (sillon export)",
            self.export_selected, QKeySequence("Ctrl+E"),
        )
        self.rename_action = action(
            "Rename…", "mdi6.pencil-outline", "Rename the selected run (sillon rename)",
            self.rename_selected, QKeySequence("F2"),
        )
        self.delete_action = action(
            "Delete…", "mdi6.trash-can-outline", "Delete the selected runs (sillon delete)",
            self.delete_selected, QKeySequence("Ctrl+Backspace"),
        )
        self.delete_action.setShortcuts([QKeySequence("Ctrl+Backspace"), QKeySequence.Delete])
        self.refresh_action = action(
            "Refresh", "mdi6.refresh", "Reload the run list", self.reload_runs,
            QKeySequence.Refresh,
        )
        # Keys that change runs act on the run list only, never while typing a query.
        view = self.run_list.view
        for act in (self.rename_action, self.delete_action):
            act.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            view.addAction(act)
        separator = QAction(self)
        separator.setSeparator(True)
        view.insertAction(self.rename_action, separator)
        view.insertActions(separator, [self.diff_action, self.export_action])
        view.setContextMenuPolicy(Qt.ActionsContextMenu)  # right-click on a run
        for act in (self.diff_action, self.export_action, self.rename_action,
                    self.delete_action, self.refresh_action):
            toolbar.widgetForAction(act).setCursor(Qt.PointingHandCursor)
            toolbar.widgetForAction(act).setObjectName("command")

    def _build_menus(self) -> None:
        # On macOS this is the screen's menu bar, so the commands and their
        # shortcuts are where a Mac user looks for them.
        bar = self.menuBar()
        file_menu = self._menu(bar, "&File")
        # Windows has no standard key for this; Ctrl+, is the common one.
        settings = file_menu.addAction("Settings…", _key(QKeySequence.Preferences, "Ctrl+,"))
        settings.setMenuRole(QAction.PreferencesRole)  # macOS: the app menu, ⌘,
        settings.triggered.connect(lambda: SettingsDialog.open_for(self))
        file_menu.addSeparator()
        close = file_menu.addAction("Close Window", QKeySequence.Close)
        close.triggered.connect(self.close)

        edit_menu = self._menu(bar, "&Edit")
        find = edit_menu.addAction("Find Runs", QKeySequence.Find)
        find.triggered.connect(self.run_list.query_bar.focus)

        run_menu = self._menu(bar, "&Run")
        for act in (self.diff_action, self.export_action):
            run_menu.addAction(act)
        run_menu.addSeparator()
        run_menu.addAction(self.rename_action)
        run_menu.addAction(self.delete_action)
        run_menu.addSeparator()
        run_menu.addAction(self.refresh_action)

        view_menu = self._menu(bar, "&View")
        for index, name in enumerate(TABS):
            act = view_menu.addAction(name, QKeySequence(f"Ctrl+{index + 1}"))
            act.setEnabled(name not in PLANNED)
            act.triggered.connect(lambda _=False, index=index: self.tabs.setCurrentIndex(index))
        view_menu.addSeparator()
        # ⌃⌘S is the Mac's sidebar key; Ctrl+Meta (the Windows/Super key) is
        # the desktop's own elsewhere, so there it is Ctrl+B, as in editors.
        self.show_runs_action = view_menu.addAction(
            "Show Run List", QKeySequence("Ctrl+Meta+S" if IS_MAC else "Ctrl+B")
        )
        self.show_runs_action.setCheckable(True)
        self.show_runs_action.setChecked(True)
        self.show_runs_action.toggled.connect(self.run_list.setVisible)
        self.show_status_action = view_menu.addAction("Show Status Bar", QKeySequence("Ctrl+/"))
        self.show_status_action.setCheckable(True)
        self.show_status_action.setChecked(True)
        self.show_status_action.toggled.connect(self.statusBar().setVisible)
        view_menu.addSeparator()
        bigger = view_menu.addAction("Bigger Text")
        bigger.setShortcuts([QKeySequence.ZoomIn, QKeySequence("Ctrl+=")])
        bigger.triggered.connect(lambda: self.zoom_by(1))
        smaller = view_menu.addAction("Smaller Text", QKeySequence.ZoomOut)
        smaller.triggered.connect(lambda: self.zoom_by(-1))
        actual = view_menu.addAction("Actual Size", QKeySequence("Ctrl+0"))
        actual.triggered.connect(lambda: preferences.update(zoom=100))
        if not IS_MAC:  # macOS adds its own Enter Full Screen to a View menu
            view_menu.addSeparator()
            full = view_menu.addAction("Full Screen", QKeySequence.FullScreen)
            full.triggered.connect(
                lambda: self.showNormal() if self.isFullScreen() else self.showFullScreen()
            )

        help_menu = self._menu(bar, "&Help")
        about = help_menu.addAction("About sillon")
        about.setMenuRole(QAction.AboutRole)  # macOS moves it to the app menu
        about.triggered.connect(self._about)

    def _menu(self, bar, title: str) -> QMenu:
        # Parented to the window: under PySide6 6.10 a menu that only the menu
        # bar holds is garbage-collected, with its actions, once Python drops it.
        menu = QMenu(title, self)
        bar.addMenu(menu)
        return menu

    def _about(self) -> None:
        label = self.project.name or self.project.root.name
        QMessageBox.about(
            self,
            "About sillon",
            f"{theme.wordmark(label)}"
            f"<p>sillon {SILLON_VERSION}: a browser for sillon projects.</p>"
            f"<p>This window reads {escape(str(self.project.db_path))}<br>"
            "through a read-only connection. Rename and Delete change it<br>"
            "through sillon's own rename and delete commands.</p>",
        )

    def _build_status_bar(self) -> None:
        # Which project, which database, which id: wrong-database resolution
        # has happened before, and these keep it visible. Short forms here,
        # full paths in the tooltips; a database outside its project is shown
        # whole, since that is exactly the case to notice.
        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        self.run_count = QLabel()
        bar.addWidget(self.run_count)
        root, db = self.project.root, self.project.db_path
        try:
            db_text = str(db.relative_to(root))
        except ValueError:
            db_text = str(db)
        for icon_name, text, tip in (
            ("mdi6.folder-outline", _home_short(root), f"Project root\n{root}"),
            ("mdi6.database-outline", db_text, f"Database, browsed read-only\n{db}"),
            ("mdi6.identifier", self.project.project_id or "(none)",
             "project_id, from .sillon/config.toml"),
        ):
            bar.addPermanentWidget(_icon_label(icon_name))
            label = ElidedLabel(text)
            label.setToolTip(tip)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            bar.addPermanentWidget(label, 1)
        read_only = QLabel("read-only")
        read_only.setToolTip(
            "Browsing reads through a read-only connection.\n"
            "Rename and Delete go through sillon's own rename and delete commands."
        )
        bar.addPermanentWidget(_icon_label("mdi6.lock-outline"))
        bar.addPermanentWidget(read_only)

    # -- Commands -- #

    def reload_runs(self) -> None:
        """Reads the run list off the GUI thread; the selection survives it."""
        self._tasks.run(
            load_runs,
            self.project,
            on_finished=self._show_runs,
            on_failed=lambda details: self._fail("Could not load the runs.", details),
        )
        self._tasks.run(
            load_vocabulary,
            self.project,
            on_finished=self.run_list.query_bar.set_vocabulary,
            on_failed=lambda details: self.output_view.log(
                "✖ Could not read the names for query completion. "
                + details.strip().splitlines()[-1]
            ),
        )

    def _run_query(self, token: int, criteria: dict) -> None:
        """A query term in the run list: `sillon query`'s engine, off the GUI thread."""
        self._tasks.run(
            find_runs,
            self.project,
            criteria,
            on_finished=lambda names: self.run_list.show_matches(token, names),
            on_failed=lambda details: self._query_failed(token, details),
        )

    def _query_failed(self, token, details) -> None:
        # Said under the query bar, where the user is typing; kept in Output.
        message = details.strip().splitlines()[-1]
        self.run_list.show_query_error(token, f"Query failed: {message}")
        self.output_view.log(f"✖ Query failed. {message}")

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

    def rename_selected(self, *_, new_name=None) -> None:
        """`sillon rename` on the selected run. `new_name` skips the dialog (tests)."""
        uuids = self.run_list.selected_uuids()
        if len(uuids) != 1:
            return
        uuid, old = uuids[0], self.run_list.name_of(uuids[0])
        if new_name is None:
            new_name, ok = QInputDialog.getText(
                self, "Rename Run", f"New name for {old}:", text=old
            )
            if not ok:
                return
        new_name = new_name.strip()
        if not new_name or new_name == old:
            return
        self._tasks.run(
            rename_run,
            self.project,
            uuid,
            new_name,
            on_finished=self._show_rename,
            on_failed=lambda details: self._fail("Rename failed.", details),
        )

    def delete_selected(self, *_, confirmed=False) -> None:
        """`sillon delete` on the selected runs, once the user confirms it.

        `confirmed` skips the question (tests).
        """
        uuids = self.run_list.selected_uuids(chronological=True)
        if not uuids:
            return
        names = [self.run_list.name_of(uuid) for uuid in uuids]
        if not confirmed and not self._confirm_delete(names):
            return
        self.data_tab.show_run(None)  # the run's data file may be open in the Data tab
        self.output_view.log(f"delete: deleting {len(uuids)} run(s)…")
        self._tasks.run(
            delete_runs,
            self.project,
            uuids,
            on_finished=self._show_delete,
            on_failed=lambda details: self._fail("Delete failed.", details),
        )

    def _confirm_delete(self, names) -> bool:
        shown = names[:12] + ([f"… and {len(names) - 12} more"] if len(names) > 12 else [])
        box = QMessageBox(QMessageBox.Warning, "Delete Runs", "", parent=self)
        box.setText(
            f"Delete {names[0]} permanently?" if len(names) == 1
            else f"Delete these {len(names)} runs permanently?"
        )
        box.setInformativeText(
            ("\n".join(shown) + "\n\n" if len(names) > 1 else "")
            + "Their stored data and database records are removed (sillon delete). "
            "This cannot be undone."
        )
        delete = box.addButton("Delete", QMessageBox.DestructiveRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() is delete

    def reveal(self, name: str) -> None:
        """Shows the parameter or result `name` of the run on display."""
        for view in (self.params_view, self.results_view):
            for row in range(view.rowCount()):
                if view.item(row, 0).text() == name:
                    self.tabs.setCurrentWidget(view)
                    view.selectRow(row)
                    view.scrollToItem(view.item(row, 0))
                    return

    @property
    def data_view(self):
        """The Data tab's silx viewer, built if the tab was never opened."""
        return self.data_tab.ensure()

    def zoom_by(self, steps: int) -> None:
        """Text one size up or down (`theme.ZOOMS`)."""
        zooms = theme.ZOOMS
        index = zooms.index(preferences.current().zoom) + steps
        preferences.update(zoom=zooms[max(0, min(len(zooms) - 1, index))])

    def closeEvent(self, event):
        self.save_layout()
        self.data_tab.close_file()
        super().closeEvent(event)

    def paintEvent(self, event):
        # A translucent window skips its background, so the style sheet's tint
        # (over the blur) is painted here, under the toolbar and status bar too.
        if self.testAttribute(Qt.WA_TranslucentBackground):
            option = QStyleOption()
            option.initFrom(self)
            painter = QPainter(self)
            self.style().drawPrimitive(QStyle.PE_Widget, option, painter, self)
            painter.end()
        super().paintEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._blur_tried:  # once the native window exists
            self._blur_tried = True
            # silx, for the Data tab, once the runs are up rather than before.
            QTimer.singleShot(800, lambda: self.data_tab.view is None and prewarm())
            try:
                self._blur = attach_blur(self)
            except Exception:
                logger.exception("Could not put the blur behind the window")
                self.output_view.log("✖ Could not blur behind the window; it stays opaque.")
            self._apply_preferences(preferences.current())

    # -- Preferences and layout -- #

    def _apply_preferences(self, prefs) -> None:
        """The theme is the app's (`preferences.update`); the rest is this window's."""
        blurred = self._blur is not None and prefs.effective_opacity < 1
        if self._blur is not None:
            self._blur.set_visible(blurred)
        if self._blur is None and prefs.effective_opacity < 1:
            # No blur to show through: keep the window opaque whatever the setting.
            theme.apply(QApplication.instance(), replace(prefs, translucent=False))
        self.run_list.set_relative_dates(prefs.relative_dates)
        self.run_list.refit_columns()
        self._fit_tabs()

    def _fit_tabs(self) -> None:
        # The run list gives way before the tabs hide behind scroll arrows.
        self.tabs.setMinimumWidth(self.tabs.tabBar().sizeHint().width() + 12)

    def save_layout(self) -> None:
        """Size, panes, tab and sort, for the next window (`restore_layout`)."""
        settings = preferences.store()
        settings.beginGroup("window")
        settings.setValue("geometry", self.saveGeometry())
        settings.setValue("splitter", self.splitter.saveState())
        settings.setValue("tab", self.tabs.currentIndex())
        settings.setValue("run_list", self.show_runs_action.isChecked())
        settings.setValue("status_bar", self.show_status_action.isChecked())
        column, descending = self.run_list.sort_state()
        settings.setValue("sort_column", column)
        settings.setValue("sort_descending", descending)
        settings.endGroup()
        settings.sync()

    def restore_layout(self) -> None:
        settings = preferences.store()
        settings.beginGroup("window")
        try:
            if settings.contains("geometry"):
                self.restoreGeometry(settings.value("geometry"))
                self.splitter.restoreState(settings.value("splitter"))
            tab = int(settings.value("tab", 0))
            if 0 <= tab < self.tabs.count() and self.tabs.isTabEnabled(tab):
                self.tabs.setCurrentIndex(tab)
            self.show_runs_action.setChecked(_flag(settings.value("run_list", True)))
            self.show_status_action.setChecked(_flag(settings.value("status_bar", True)))
            self.run_list.restore_sort(
                int(settings.value("sort_column", -1)), int(settings.value("sort_descending", 0))
            )
        except (TypeError, ValueError):
            logger.exception("Ignoring an unreadable saved window layout")
        finally:
            settings.endGroup()

    # -- Selection -- #

    def _on_selection_changed(self) -> None:
        uuids = self.run_list.selected_uuids()
        self.diff_action.setEnabled(len(uuids) == 2)
        self.export_action.setEnabled(len(uuids) >= 1)
        self.rename_action.setEnabled(len(uuids) == 1)
        self.delete_action.setEnabled(len(uuids) >= 1)
        uuid = uuids[0] if len(uuids) == 1 else None
        self._show_details(uuid, len(uuids))
        self.data_tab.show_run(uuid)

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

    def _show_rename(self, result: dict) -> None:
        if result["status"] != "success":
            self.output_view.log(f"✖ rename: {result['message']}")
            QMessageBox.warning(self, "Rename Run", result["message"])
            return
        self.output_view.log(f"rename: {result['old']} → {result['new']}")
        self.reload_runs()

    def _show_delete(self, results: list) -> None:
        freed = 0
        errors = []
        for result in results:
            if result["status"] == "success":
                freed += result["freed_bytes"]
                self.output_view.log(f"delete: deleted {result['deleted']}")
            else:
                errors.append(result["message"])
                self.output_view.log(f"✖ delete: {result['message']}")
        done = len(results) - len(errors)
        self.output_view.log(
            f"delete: {done} run(s) deleted, {freed / (1024 * 1024):.1f} MB freed"
        )
        self.reload_runs()
        if errors:
            QMessageBox.warning(self, "Delete Runs", "\n".join(errors))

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


def _key(standard, fallback: str) -> QKeySequence:
    """A platform's standard key, or `fallback` where it has none."""
    key = QKeySequence(standard)
    return key if not key.isEmpty() else QKeySequence(fallback)


def _flag(value) -> bool:
    return value if isinstance(value, bool) else str(value).lower() in ("true", "1")


def _home_short(path) -> str:
    """`~/rest` for a path under the home folder, in the platform's separators."""
    path, home = Path(path), Path.home()
    try:
        rest = path.relative_to(home)
    except ValueError:
        return str(path)
    return "~" if rest == Path() else str(Path("~") / rest)


def _icon_label(name: str) -> QLabel:
    label = QLabel()
    label.setPixmap(theme.icon(name, "dim").pixmap(13, 13))
    label.setContentsMargins(6, 0, 0, 0)
    return label
