"""The sillon look, in Qt: the CLI's palette applied to the GUI.

Colours come from `silloncore.display`, the one home of the palette the CLI,
sillonlab and the website share: abyss/hull fill the background, wake blue
carries structure, foam cyan is the highlight, ember the single warm accent.
"""

import html

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication
from silloncore.display import c

__all__ = [
    "apply", "c", "color", "window_color", "dot", "icon", "status_color", "style_plots",
    "stylesheet", "wordmark", "DIM", "GOOD", "BAD", "FAILED_STATUSES", "STYLESHEET",
    "ZOOMS", "DENSITIES",
]

# Status colours, as the CLI paints its status pills (`display._STATUS_STYLE`).
GOOD = "#6FCF8E"
BAD = "#E06C75"

# `slate` is 3.5:1 on `hull`: fine for borders and large text, too faint for
# small text. This is slate moved 30% toward spray, and clears 4.5:1 on every
# background the theme uses.
DIM = "#7B96AC"

FAILED_STATUSES = {"FAILED", "FAILURE", "KILLED", "CRASHED"}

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


_ICONS = []  # the one icon font in use, loaded on first need


def _icon_font():
    """qtawesome's Material Design font alone: `qtawesome.icon` loads all
    twelve bundled fonts on first use, a noticeable part of start-up."""
    if not _ICONS:
        import qtawesome

        try:
            from qtawesome.iconic_font import IconicFont

            spec = next(font for font in qtawesome._BUNDLED_FONTS if font[0] == "mdi6")
            _ICONS.append(IconicFont(spec))
        except Exception:  # a qtawesome without these internals: the slower, public way
            _ICONS.append(qtawesome)
    return _ICONS[0]


def icon(name: str, color_name: str = "spray"):
    """A Material Design (`mdi6.`) icon, in the palette."""
    return _icon_font().icon(name, color=color(color_name).name(), color_disabled=c("slate"))


def wordmark(project_label: str) -> str:
    """`sillon / project`, as rich text for the toolbar."""
    return (
        f"<span style='color:{c('foam')}; font-weight:bold; font-size:15px'>sillon</span>"
        f"<span style='color:{DIM}'>&nbsp;&nbsp;/&nbsp;&nbsp;</span>"
        f"<span style='color:{c('spray')}'>{html.escape(project_label)}</span>"
    )


def status_color(status) -> QColor:
    return QColor(_STATUS.get(str(status), DIM))


_DOTS = {}


def dot(color_value: QColor, size: int = 8):
    """A small filled circle, for a status column: colour without shouting."""
    from PySide6.QtGui import QIcon, QPainter, QPixmap

    key = (color_value.name(), size)
    if key not in _DOTS:
        ratio = 2  # drawn at twice the size, sharp on a Retina screen
        pixmap = QPixmap(size * ratio, size * ratio)
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color_value)
        painter.drawEllipse(0, 0, size, size)
        painter.end()
        dot_icon = QIcon(pixmap)
        dot_icon.addPixmap(pixmap, QIcon.Selected)  # not tinted on a selected row
        _DOTS[key] = dot_icon
    return _DOTS[key]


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


def _rgba(name: str, alpha: float) -> str:
    color_ = color(name)
    return f"rgba({color_.red()}, {color_.green()}, {color_.blue()}, {round(alpha * 255)})"


# Surfaces, not lines: the window is `abyss`, panels are rounded `hull` cards
# set apart by a gap, and what sits on a card (rows, inputs, tabs) lifts to
# `hull_2` on hover or when chosen. Borders are kept for focus only.
RADIUS = 10
SELECTED = _rgba("wake", 0.55)
HOVER = _rgba("hull_2", 0.9)

ZOOMS = (80, 90, 100, 110, 125, 140)  # text size steps, in percent
DENSITIES = {  # (row padding, header padding, side list padding)
    "comfortable": ("5px 6px", "6px 8px", "6px 8px"),
    "compact": ("2px 6px", "4px 8px", "3px 8px"),
}


def stylesheet(
    zoom: int = 100,
    density: str = "comfortable",
    opacity: float = 1.0,
    base_px: int = 13,
    code_pt: float = 12,
) -> str:
    """The application's style sheet for a text size, a row density and a
    window opacity (below 1 on a translucent window, where the system's blur
    shows through the window's background and the run list's card).

    Sizes are written for macOS's 13 px system font and follow the system's
    own (`base_px`: 12 px on Windows, often 13-15 px on Linux), so small print
    stays smaller than body text everywhere. `code_pt` is the code's size at
    100 %.
    """
    row, header, side = DENSITIES.get(density, DENSITIES["comfortable"])

    def px(size):
        return f"{round(size * base_px / 13 * zoom / 100)}px"

    code_pt = round(code_pt * zoom / 100, 1)
    if opacity < 1:
        # Glass: one tint over the blur for the whole window, and the cards a
        # faint lift on it, so the blur shows evenly through everything. What
        # sits on a card draws no background of its own.
        window = _rgba("abyss", opacity)
        card = _rgba("spray", 0.05)
        panel = "rgba(0, 0, 0, 0)"
        field = _rgba("hull_2", 0.7)
    else:
        window, card, panel, field = c("abyss"), c("hull"), c("hull"), c("hull_2")
    return f"""
* {{ outline: none; }}
QMainWindow {{ background: {window}; }}
/* Painted once, by the window: a second layer here would darken the content
   against the toolbar and status bar on a see-through window. */
QMainWindow > QWidget#central {{ background: transparent; }}
QWidget#card {{ background: {card}; border-radius: {RADIUS}px; }}

/* -- Toolbar: flat buttons that light up on hover -- */
QToolBar {{ background: transparent; border: none; padding: 6px 10px; spacing: 2px; }}
QToolButton#command {{
    color: {c('spray')};
    background: transparent;
    border: none;
    border-radius: 7px;
    padding: 6px 12px 6px 9px;
}}
QToolButton#command:hover {{ background: {c('hull_2')}; }}
QToolButton#command:pressed {{ background: {c('wake')}; color: #FFFFFF; }}
QToolButton#command:disabled {{ color: {c('slate')}; }}
QLabel#wordmark {{ padding: 0 18px 0 4px; }}

/* -- Inputs -- */
QLineEdit {{
    background: {field};
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 6px 8px;
    selection-background-color: {c('wake')};
}}
QLineEdit:hover {{ border-color: {_rgba('slate', 0.5)}; }}
QLineEdit:focus {{ border-color: {c('foam')}; }}

/* -- Tables and trees: quiet headers, tall rows, hover instead of stripes -- */
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{
    background: transparent;
    color: {DIM};
    font-size: {px(11)};
    font-weight: 600;
    border: none;
    border-bottom: 1px solid {c('hull_2')};
    padding: {header};
}}
QHeaderView::section:hover {{ color: {c('spray')}; }}
QHeaderView::section:vertical {{ border-bottom: none; padding: 2px 6px; font-weight: normal; }}
QTableCornerButton::section {{ background: transparent; border: none; }}

QTreeView, QTableView, QListView {{
    background: {panel};
    border: none;
    selection-background-color: {SELECTED};
    selection-color: #FFFFFF;
}}
QTreeView::item, QTableView::item {{ padding: {row}; border: none; }}
QTreeView::item:hover, QTableView::item:hover {{ background: {HOVER}; }}
QTreeView::item:selected, QTableView::item:selected {{ background: {SELECTED}; color: #FFFFFF; }}
QTreeView::branch {{ background: transparent; }}
QTreeView::branch:selected {{ background: {SELECTED}; }}
QPlainTextEdit {{ background: {panel}; border: none; padding: 8px; font-size: {code_pt}pt; }}

/* -- Tabs: pills above the card they open -- */
QTabWidget::pane {{ background: {card}; border: none; border-radius: {RADIUS}px; top: 6px; }}
QTabWidget::tab-bar {{ left: 2px; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{
    background: transparent;
    color: {DIM};
    padding: 6px 14px;
    margin-right: 2px;
    border: none;
    border-radius: 7px;
}}
QTabBar::tab:hover {{ color: {c('spray')}; background: {_rgba('hull_2', 0.6)}; }}
QTabBar::tab:selected {{ color: #FFFFFF; background: {c('hull_2')}; }}
QTabBar::tab:disabled {{ color: {_rgba('slate', 0.7)}; background: transparent; }}

/* -- Side lists (a run's files and figures) -- */
QListWidget#fileList {{
    background: transparent;
    border: none;
    padding: 6px;
}}
QListWidget#fileList::item {{ padding: {side}; border-radius: 6px; color: {DIM}; }}
QListWidget#fileList::item:hover {{ background: {HOVER}; color: {c('spray')}; }}
QListWidget#fileList::item:selected {{ background: {c('hull_2')}; color: #FFFFFF; }}
QLabel#caption {{ color: {c('spray')}; font-size: {px(13)}; }}
QLabel#used {{ color: {DIM}; }}
QStackedWidget#figureStage {{ background: {panel}; }}
QWidget#figureFooter {{ background: transparent; border-top: 1px solid {c('hull_2')}; }}
QPlainTextEdit#code {{ background: {panel}; border: none; padding: 0; }}

/* -- Status bar: small print -- */
QStatusBar {{ background: transparent; color: {DIM}; border: none; font-size: {px(11)}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {DIM}; padding: 0 6px; font-size: {px(11)}; }}

/* -- Splitters are gaps between cards -- */
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:horizontal {{ width: 8px; }}
QSplitter::handle:vertical {{ height: 8px; }}
QSplitter#inner::handle {{ background: {c('hull_2')}; }}
QSplitter#inner::handle:horizontal {{ width: 1px; }}
QSplitter#inner::handle:vertical {{ height: 1px; }}

/* -- Thin scroll bars on a clear track -- */
QScrollBar:vertical, QScrollBar:horizontal {{ background: transparent; border: none; }}
QScrollBar:vertical {{ width: 9px; }}
QScrollBar:horizontal {{ height: 9px; }}
QScrollBar::handle {{ background: {_rgba('slate', 0.45)}; border-radius: 3px; margin: 2px; }}
QScrollBar::handle:hover {{ background: {c('slate')}; }}
QScrollBar::handle:vertical {{ min-height: 28px; }}
QScrollBar::handle:horizontal {{ min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

QPushButton {{
    background: {c('hull_2')};
    color: {c('spray')};
    border: none;
    border-radius: 7px;
    padding: 6px 14px;
}}
QPushButton:hover {{ background: {c('wake')}; color: #FFFFFF; }}
QPushButton:pressed {{ background: {_rgba('wake', 0.7)}; }}
QPushButton:default {{ background: {c('wake')}; color: #FFFFFF; }}
QPushButton:disabled {{ color: {c('slate')}; background: {_rgba('hull_2', 0.5)}; }}

QCheckBox {{ spacing: 8px; }}

QComboBox {{
    background: {c('hull_2')};
    color: {c('spray')};
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 5px 10px;
}}
QComboBox:hover {{ border-color: {_rgba('slate', 0.5)}; }}
QComboBox QAbstractItemView, QListView#completerPopup {{
    background: {c('hull_2')};
    border: 1px solid {_rgba('slate', 0.4)};
    border-radius: 6px;
    selection-background-color: {c('wake')};
    padding: 4px;
}}

QSlider::groove:horizontal {{ height: 4px; background: {c('hull_2')}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {c('wake')}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {c('spray')};
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}}
QSlider::handle:horizontal:hover {{ background: #FFFFFF; }}
QSlider::sub-page:horizontal:disabled {{ background: {c('slate')}; }}
QSlider::handle:horizontal:disabled {{ background: {c('slate')}; }}

QMenuBar {{ background: {window}; color: {c('spray')}; }}
QMenuBar::item:selected {{ background: {c('hull_2')}; border-radius: 4px; }}
QMenu {{
    background: {c('hull_2')};
    color: {c('spray')};
    border: 1px solid {_rgba('slate', 0.4)};
    border-radius: 8px;
    padding: 4px;
}}
QMenu::item {{ padding: 6px 24px 6px 10px; border-radius: 5px; }}
QMenu::item:selected {{ background: {c('wake')}; color: #FFFFFF; }}
QMenu::item:disabled {{ color: {c('slate')}; }}
QMenu::separator {{ height: 1px; background: {_rgba('slate', 0.3)}; margin: 4px 6px; }}

QToolTip {{
    background: {c('hull_2')};
    color: {c('spray')};
    border: 1px solid {_rgba('slate', 0.4)};
    border-radius: 6px;
    padding: 6px 8px;
}}

QLabel#queryStatus {{ padding: 0 4px; font-size: {px(11)}; }}
QLabel#emptyState {{ color: {DIM}; font-size: {px(14)}; }}
QLabel#dataNotice {{
    color: {c('ember')};
    background: {_rgba('ember', 0.12)};
    border-radius: 6px;
    padding: 6px 10px;
    margin: 6px;
}}
QLabel#settingsSection {{ color: {DIM}; font-size: {px(11)}; font-weight: 600; padding-top: 6px; }}
QLabel#settingsHint {{ color: {DIM}; font-size: {px(11)}; }}
"""


STYLESHEET = stylesheet()


_BASE_POINTS = {}
_OPACITY = [1.0]


def window_color() -> QColor:
    """The window's background as painted now: `abyss`, see-through when the blur is on."""
    color_ = color("abyss")
    color_.setAlphaF(_OPACITY[0])
    return color_


def apply(app: QApplication, preferences=None) -> None:
    """Themes the whole application: once before any window is built, then
    again whenever the display preferences change (`sillongui.preferences`)."""
    from silx import config as silx_config

    zoom = getattr(preferences, "zoom", 100)
    density = getattr(preferences, "density", "comfortable")
    opacity = getattr(preferences, "effective_opacity", 1.0)
    _OPACITY[0] = opacity
    if id(app) not in _BASE_POINTS:  # the system's sizes, before any zoom
        from PySide6.QtGui import QFontDatabase, QFontInfo

        fixed = QFontDatabase.systemFont(QFontDatabase.FixedFont).pointSizeF()
        base_pt = app.font().pointSizeF()
        _BASE_POINTS[id(app)] = (
            base_pt,
            QFontInfo(app.font()).pixelSize() or 13,
            max(fixed, base_pt - 1),  # macOS: 11 pt fixed, 13 pt text -> 12 pt code
        )
    base_pt, base_px, code_pt = _BASE_POINTS[id(app)]
    font = app.font()
    font.setPointSizeF(base_pt * zoom / 100)
    app.setFont(font)
    if app.style().name().lower() != "fusion":
        app.setStyle("Fusion")  # the native macOS style ignores most of a palette
    # Dark whatever the system says: on macOS this darkens the title bar and
    # the native dialogs (the file picker) to match the app.
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    app.setPalette(_palette())
    app.setStyleSheet(stylesheet(zoom, density, opacity, base_px, code_pt))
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
