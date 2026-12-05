from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox
from sillongui_fixtures import open_window, private_settings, project_dir, runs, select_runs  # noqa: F401  (fixtures)

import sillongui.views.main_window as main_window


def _names(window):
    proxy = window.run_list.proxy
    return {proxy.index(row, 0).data() for row in range(proxy.rowCount())}


def test_rename_goes_through_sillon_rename_and_reloads(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0])
    assert window.rename_action.isEnabled()

    window.rename_selected(new_name="  renamed_run ")
    qtbot.waitUntil(lambda: "renamed_run" in _names(window), timeout=5000)
    assert "first_run" not in _names(window)
    assert window.run_list.selected_uuids() == [runs[0][0]]  # still selected, by uuid
    assert "rename: first_run → renamed_run" in window.output_view.log_view.toPlainText()


def test_a_taken_name_is_refused_and_said(qtbot, project_dir, runs, monkeypatch):
    warned = []
    monkeypatch.setattr(main_window.QMessageBox, "warning", lambda *a: warned.append(a[2]))
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0])

    window.rename_selected(new_name="second_run")
    qtbot.waitUntil(lambda: bool(warned), timeout=5000)
    assert "already taken" in warned[0]
    assert {"first_run", "second_run"} <= _names(window)


def test_delete_removes_the_runs_and_their_data(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    glob_dir = project_dir / ".sillon" / "glob" / runs[0][0]
    assert glob_dir.exists()
    select_runs(window, runs[0][0], runs[1][0])
    assert window.delete_action.isEnabled() and not window.rename_action.isEnabled()

    window.delete_selected(confirmed=True)
    qtbot.waitUntil(lambda: window.run_list.proxy.rowCount() == 1, timeout=5000)
    assert _names(window) == {"third_run"}
    assert not glob_dir.exists()
    assert "2 run(s) deleted" in window.output_view.log_view.toPlainText()


def test_delete_asks_first_and_cancel_changes_nothing(qtbot, project_dir, runs, monkeypatch):
    asked = []

    def cancel(box):
        asked.append(box.text())
        return QMessageBox.Cancel

    monkeypatch.setattr(main_window.QMessageBox, "exec", cancel)
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0])

    window.delete_selected()
    assert asked == ["Delete first_run permanently?"]
    qtbot.wait(200)
    assert window.run_list.proxy.rowCount() == 3


def test_rename_and_delete_are_on_the_run_lists_right_click(qtbot, project_dir):
    window = open_window(qtbot, project_dir)
    view = window.run_list.view
    assert view.contextMenuPolicy() == Qt.ActionsContextMenu
    assert window.rename_action in view.actions() and window.delete_action in view.actions()
    assert window.delete_action.shortcutContext() == Qt.WidgetWithChildrenShortcut
