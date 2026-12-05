"""The sillon look, in Qt: the CLI's palette applied to the GUI.

Colours come from `silloncore.display`, the one home of the palette the CLI,
sillonlab and the website share: abyss/hull fill the background, wake blue
carries structure, foam cyan is the highlight, ember the single warm accent.
"""

import html

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication
from silloncore.display import c

__all__ = [
    "apply", "c", "color", "icon", "status_color", "style_plots", "wordmark",
    "DIM", "GOOD", "BAD", "STYLESHEET",
]

# Status colours, as the CLI paints its status pills (`display._STATUS_STYLE`).
GOOD = "#6FCF8E"
BAD = "#E06C75"

# `slate` is 3.5:1 on `hull`: fine for borders and large text, too faint for
# small text. This is slate moved 30% toward spray, and clears 4.5:1 on every
# background the theme uses.
DIM = "#7B96AC"

_STATUS = {
    "SUCCESS": GOOD,
    "FAILED": BAD,
    "FAILURE": BAD,
    "KILLED": BAD,
    "CRASHED": BAD,
    "RUNNING": c("ember"),
}


def color(name: str) -> QColor:
    """A palette colour by its CLI name, or `dim`, `good`, `bad`."""
    extra = {"dim": DIM, "good": GOOD, "bad": BAD}
    return QColor(extra.get(name) or c(name))


def icon(name: str, color_name: str = "spray"):
    """A Material Design icon (via qtawesome, which silx already needs), in the palette."""
    import qtawesome

    return qtawesome.icon(name, color=color(color_name).name(), color_disabled=c("slate"))


def wordmark(project_label: str) -> str:
    """`sillon / project`, as rich text for the toolbar."""
    return (
        f"<span style='color:{c('foam')}; font-weight:bold; font-size:15px'>sillon</span>"
        f"<span style='color:{DIM}'>&nbsp;&nbsp;/&nbsp;&nbsp;</span>"
        f"<span style='color:{c('spray')}'>{html.escape(project_label)}</span>"
    )


def status_color(status) -> QColor:
    return QColor(_STATUS.get(str(status), DIM))


def _palette() -> QPalette:
    p = QPalette()
    roles = {
        QPalette.Window: c("abyss"),
        QPalette.WindowText: c("spray"),
        QPalette.Base: c("hull"),
        QPalette.AlternateBase: c("hull_2"),
        QPalette.Text: c("spray"),
        QPalette.Button: c("hull_2"),
        QPalette.ButtonText: c("spray"),
        QPalette.Highlight: c("wake"),
        QPalette.HighlightedText: "#FFFFFF",  # spray on wake is only 3.8:1
        QPalette.ToolTipBase: c("hull_2"),
        QPalette.ToolTipText: c("spray"),
        QPalette.PlaceholderText: DIM,
        QPalette.Link: c("foam"),
        QPalette.BrightText: c("ember"),
        QPalette.Light: c("hull_2"),
        QPalette.Midlight: c("hull_2"),
        QPalette.Mid: c("slate"),
        QPalette.Dark: c("abyss"),
        QPalette.Shadow: "#000000",
    }
    for role, value in roles.items():
        p.setColor(role, QColor(value))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        p.setColor(QPalette.Disabled, role, QColor(c("slate")))
    return p


STYLESHEET = f"""
QToolBar {{
    background: {c('abyss')};
    border: none;
    border-bottom: 1px solid {c('wake')};
    padding: 4px 8px;
    spacing: 4px;
}}
QToolButton#command {{
    color: {c('spray')};
    background: {c('hull')};
    border: 1px solid {c('hull_2')};
    border-radius: 6px;
    padding: 5px 12px 5px 8px;
    margin: 0 2px;
}}
QToolButton#command:hover {{ background: {c('hull_2')}; border-color: {c('wake')}; }}
QToolButton#command:pressed {{ background: {c('wake')}; color: #FFFFFF; }}
QToolButton#command:disabled {{
    color: {c('slate')}; background: transparent; border-color: {c('hull')};
}}
QLabel#wordmark {{ padding: 0 14px 0 2px; }}

QLineEdit {{
    background: {c('hull')};
    border: 1px solid {c('hull_2')};
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: {c('wake')};
}}
QLineEdit:focus {{ border-color: {c('foam')}; }}

QHeaderView::section {{
    background: {c('foam')};
    color: {c('abyss')};
    font-weight: bold;
    border: none;
    border-right: 1px solid {c('hull')};
    padding: 4px 8px;
}}
QHeaderView {{ background: {c('foam')}; }}
/* Row numbers are an index, not a heading: quiet, unlike the CLI's header. */
QHeaderView::section:vertical {{
    background: {c('hull_2')};
    color: {DIM};
    font-weight: normal;
    border: none;
    border-bottom: 1px solid {c('hull')};
    padding: 2px 6px;
}}
QHeaderView:vertical {{ background: {c('hull_2')}; }}
QTableCornerButton::section {{ background: {c('hull_2')}; border: none; }}

QTreeView, QTableView, QPlainTextEdit {{
    background: {c('hull')};
    alternate-background-color: {c('hull_2')};
    border: 1px solid {c('hull_2')};
    gridline-color: {c('hull_2')};
    selection-background-color: {c('wake')};
    selection-color: #FFFFFF;
}}
QTreeView::item, QTableView::item {{ padding: 2px 4px; }}
QPlainTextEdit {{ padding: 6px; }}

QTabWidget::pane {{ border: none; border-top: 1px solid {c('wake')}; top: -1px; }}
QTabBar::tab {{
    background: transparent;
    color: {DIM};
    padding: 7px 16px;
    border: none;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:hover {{ color: {c('spray')}; }}
QTabBar::tab:selected {{ color: {c('spray')}; border-bottom-color: {c('foam')}; }}
QTabBar::tab:disabled {{ color: {c('slate')}; }}
QTabWidget::tab-bar {{ left: 4px; }}

QListWidget#fileList {{
    background: {c('abyss')};
    border: none;
    border-right: 1px solid {c('hull_2')};
    padding: 4px 0;
}}
QListWidget#fileList::item {{ padding: 5px 8px; }}
QListWidget#fileList::item:selected {{
    background: {c('hull_2')};
    color: {c('spray')};
    border-left: 2px solid {c('foam')};
}}
QLabel#caption {{ color: {c('spray')}; font-size: 13px; }}
QLabel#used {{ color: {DIM}; }}
QWidget#figureFooter {{ background: {c('hull')}; border-top: 1px solid {c('hull_2')}; }}
QPlainTextEdit#code {{ background: {c('hull')}; border: none; padding: 0; }}

QStatusBar {{
    background: {c('abyss')};
    color: {DIM};
    border-top: 1px solid {c('hull_2')};
}}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {DIM}; padding: 0 8px; }}

QSplitter::handle {{ background: {c('hull_2')}; }}
QSplitter::handle:horizontal {{ width: 2px; }}
QSplitter::handle:vertical {{ height: 2px; }}

QScrollBar:vertical, QScrollBar:horizontal {{ background: {c('hull')}; border: none; }}
QScrollBar:vertical {{ width: 10px; }}
QScrollBar:horizontal {{ height: 10px; }}
QScrollBar::handle {{ background: {c('slate')}; border-radius: 4px; margin: 2px; }}
QScrollBar::handle:hover {{ background: {DIM}; }}
QScrollBar::handle:vertical {{ min-height: 24px; }}
QScrollBar::handle:horizontal {{ min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

QPushButton {{
    background: {c('hull_2')};
    border: 1px solid {c('wake')};
    border-radius: 4px;
    padding: 5px 14px;
}}
QPushButton:hover {{ background: {c('wake')}; color: #FFFFFF; }}
QPushButton:default {{ border-color: {c('foam')}; }}

QToolTip {{
    background: {c('hull_2')};
    color: {c('spray')};
    border: 1px solid {c('wake')};
    padding: 4px;
}}

QLabel#emptyState {{ color: {DIM}; font-size: 14px; }}
QLabel#dataNotice {{
    color: {c('abyss')}; background: {c('ember')}; padding: 4px 8px; font-weight: bold;
}}
"""


def apply(app: QApplication) -> None:
    """Themes the whole application. Call once, before any window is built."""
    from silx import config as silx_config

    app.setStyle("Fusion")  # the native macOS style ignores most of a palette
    app.setPalette(_palette())
    app.setStyleSheet(STYLESHEET)
    # Curves in the palette's order of emphasis; images in a perceptual map
    # that reads on a dark background (silx defaults to gray).
    silx_config.DEFAULT_PLOT_CURVE_COLORS = [
        c("foam"), c("ember"), GOOD, c("spray"), BAD, "#E5C07B", DIM,
    ]
    silx_config.DEFAULT_COLORMAP_NAME = "viridis"


def style_plots(widget) -> None:
    """Gives every silx plot under `widget` the dark background.

    silx plots paint their own white canvas whatever the palette says, and the
    data viewer creates them lazily, so call this again when a view appears.
    """
    from silx.gui.plot import PlotWidget

    for plot in widget.findChildren(PlotWidget):
        plot.setBackgroundColor(color("abyss"))
        plot.setDataBackgroundColor(color("hull"))
        plot.setForegroundColor(color("spray"))
        plot.setGridColor(color("slate"))
