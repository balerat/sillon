from datetime import datetime

from PySide6.QtCore import Qt
from sillongui_fixtures import open_window, private_settings, project_dir  # noqa: F401  (fixtures)

from sillongui import preferences, theme
from sillongui.models.run_model import format_date
from sillongui.views.settings_dialog import SettingsDialog


def test_preferences_are_saved_and_read_back():
    assert preferences.current() == preferences.Preferences()
    preferences.update(zoom=125, density="compact", relative_dates=True)

    preferences._current = None  # as at the next launch
    loaded = preferences.current()
    assert (loaded.zoom, loaded.density, loaded.relative_dates) == (125, "compact", True)


def test_odd_values_are_brought_back_in_range():
    prefs = preferences.update(zoom=117, density="spacious", opacity=5)
    assert prefs.zoom in theme.ZOOMS and prefs.zoom == 110
    assert prefs.density == "comfortable"
    assert prefs.opacity == 40


def test_the_window_stays_opaque_without_a_blur(qtbot):
    # Tests run offscreen: no Cocoa, so no blur, whatever the setting says.
    assert preferences.update(translucent=True).effective_opacity == 1.0


def test_the_style_sheet_follows_size_density_and_opacity():
    big = theme.stylesheet(zoom=140, density="compact", opacity=0.6)
    assert "font-size: 15px" in big  # 11 px headers, at 140 %
    assert "padding: 2px 6px" in big  # compact rows
    assert "rgba(10, 24, 40, 153)" in big  # abyss at 60 %
    assert "rgba(" not in theme.stylesheet().split("QWidget#card {{")[0].split("QMainWindow")[1]


def test_relative_dates_read_as_time_ago():
    now = datetime(2026, 12, 5, 15, 0, 0)
    assert format_date("2026-12-05-14:59:30", True, now) == "just now"
    assert format_date("2026-12-05-14:15:00", True, now) == "45 min ago"
    assert format_date("2026-12-05-09:00:00", True, now) == "6 h ago"
    assert format_date("2026-12-04-23:00:00", True, now) == "yesterday"
    assert format_date("2026-12-01-10:00:00", True, now) == "4 days ago"
    assert format_date("2026-11-01-10:00:00", True, now) == "2026-11-01  10:00"
    assert format_date("2026-12-05-14:15:00", False, now) == "2026-12-05  14:15"


def test_zoom_and_dates_reach_an_open_window(qtbot, project_dir):
    window = open_window(qtbot, project_dir)

    window.zoom_by(1)
    assert preferences.current().zoom == 110
    window.zoom_by(-2)
    assert preferences.current().zoom == 90

    preferences.update(relative_dates=True)
    assert window.run_list.relative_dates
    assert window.run_list.proxy.rowCount() == 3  # redrawn, not lost


def test_the_settings_dialog_writes_through_and_follows_changes(qtbot):
    dialog = SettingsDialog.open_for()
    qtbot.addWidget(dialog)

    dialog.density.setCurrentIndex(dialog.density.findData("compact"))
    assert preferences.current().density == "compact"
    dialog.relative_dates.setChecked(True)
    assert preferences.current().relative_dates

    preferences.update(zoom=125)  # from the View menu, say
    assert theme.ZOOMS[dialog.zoom.value()] == 125
    assert dialog.zoom_label.text() == "125 %"

    preferences.reset()
    assert dialog.density.currentData() == "comfortable"
    assert SettingsDialog.open_for() is dialog  # one for the app


def test_the_layout_is_remembered_between_windows(qtbot, project_dir):
    window = open_window(qtbot, project_dir)
    window.tabs.setCurrentWidget(window.figure_view)
    window.show_runs_action.setChecked(False)
    window.run_list.view.sortByColumn(3, Qt.DescendingOrder)
    window.close()

    again = open_window_unchecked(qtbot, project_dir)
    assert again.tabs.currentWidget() is again.figure_view
    assert not again.show_runs_action.isChecked()
    assert again.run_list.sort_state() == (3, 1)

    preferences.update(restore_layout=False)
    fresh = open_window_unchecked(qtbot, project_dir)
    assert fresh.tabs.currentIndex() == 0


def open_window_unchecked(qtbot, project_dir):
    from sillongui.project import open_project
    from sillongui.views.main_window import MainWindow

    window = MainWindow(open_project(project_dir))
    qtbot.addWidget(window)
    return window


def test_escape_clears_the_query_then_leaves_it(qtbot, project_dir):
    window = open_window(qtbot, project_dir)
    window.show()
    qtbot.waitExposed(window)
    bar = window.run_list.query_bar
    bar.focus()
    bar.set_text("failed")
    assert window.run_list.proxy.rowCount() == 1

    qtbot.keyClick(bar.edit, Qt.Key_Escape)
    assert bar.text() == "" and window.run_list.proxy.rowCount() == 3
    with qtbot.waitSignal(bar.dismissed, timeout=1000):  # the list takes the focus
        qtbot.keyClick(bar.edit, Qt.Key_Escape)
