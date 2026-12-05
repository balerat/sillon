import sys
import warnings

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QKeySequence, QMouseEvent
from sillongui_fixtures import open_window, private_settings, project_dir  # noqa: F401  (fixtures)

from sillongui.views.main_window import TABS


def _menu(window, title):
    for action in window.menuBar().actions():
        if action.text().replace("&", "") == title:
            return action.menu()
    raise LookupError(title)


def test_the_menu_bar_holds_the_commands_and_their_shortcuts(qtbot, project_dir):
    window = open_window(qtbot, project_dir)

    titles = [a.text().replace("&", "") for a in window.menuBar().actions()]
    assert titles == ["File", "Edit", "Run", "View", "Help"]
    run = [a for a in _menu(window, "Run").actions() if not a.isSeparator()]
    assert run == [
        window.diff_action, window.export_action,
        window.rename_action, window.delete_action,
        window.refresh_action,
    ]
    assert window.diff_action.shortcut() == QKeySequence("Ctrl+D")
    assert "sillon diff" in window.diff_action.toolTip()


def test_view_menu_switches_tabs_and_skips_unbuilt_ones(qtbot, project_dir):
    window = open_window(qtbot, project_dir)
    view = {a.text(): a for a in _menu(window, "View").actions() if not a.isSeparator()}

    assert list(view)[: len(TABS)] == TABS
    assert "Show Run List" in view and "Bigger Text" in view
    assert not view["Lineage"].isEnabled()
    assert view["Figures"].shortcut() == QKeySequence(f"Ctrl+{TABS.index('Figures') + 1}")
    view["Figures"].trigger()
    assert window.tabs.currentWidget() is window.figure_view


def _press(widget, point, kind=QEvent.MouseButtonPress):
    return QMouseEvent(
        kind, QPointF(point), QPointF(widget.mapToGlobal(point)),
        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier,
    )


@pytest.mark.skipif(sys.platform != "darwin", reason="the title bar is only merged on macOS")
def test_the_toolbar_joins_the_title_bar_on_macos(qtbot, project_dir):
    window = open_window(qtbot, project_dir)
    window.show()  # lays the toolbar out
    qtbot.waitExposed(window)
    toolbar = window.toolbar
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        assert window.windowFlags() & Qt.ExpandedClientAreaHint

    drag = toolbar._drag
    button = toolbar.widgetForAction(window.refresh_action)
    on_button = button.geometry().center()
    empty = toolbar.rect().bottomRight() - button.rect().center() / 4  # past the buttons
    assert not drag._on_title(toolbar, _press(toolbar, on_button))  # buttons stay buttons
    assert drag._on_title(toolbar, _press(toolbar, empty))

    # A double-click on the empty space zooms, as on a title bar.
    assert drag.eventFilter(toolbar, _press(toolbar, empty, QEvent.MouseButtonDblClick))
    assert window.isMaximized()
