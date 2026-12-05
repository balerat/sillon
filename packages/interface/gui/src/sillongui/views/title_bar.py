"""The window's title bar in the app's colours, on macOS.

macOS draws its title bar in the system's appearance, a grey strip above the
dark app. There, the window's content is extended under the title bar instead
(Qt's `ExpandedClientAreaHint`): the traffic lights and the title sit on the
app's own background, and the toolbar follows directly. QMainWindow keeps its
layout out of that strip by itself (its margins follow the safe area), so the
strip and the toolbar's empty space only need a title bar's behaviour: drag
to move, double-click to zoom. Elsewhere this is a plain, fixed toolbar.
"""

import sys
import warnings

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QToolBar

__all__ = ["TitleToolBar"]

IS_MAC = sys.platform == "darwin"


class TitleToolBar(QToolBar):
    """A fixed toolbar that, on macOS, joins the window's title bar."""

    def __init__(self, title, window):
        super().__init__(title, window)
        self.setMovable(False)
        self.setFloatable(False)
        self.merged = IS_MAC
        if self.merged:
            with warnings.catch_warnings():
                # PySide names this value after the deprecated flag it shares
                # it with (MaximizeUsingFullscreenGeometryHint), and warns.
                warnings.simplefilter("ignore", DeprecationWarning)
                window.setWindowFlag(Qt.ExpandedClientAreaHint, True)
            window.setWindowFlag(Qt.NoTitleBarBackgroundHint, True)
            self._drag = _TitleDrag(window, self)
            window.installEventFilter(self._drag)
            self.installEventFilter(self._drag)


class _TitleDrag(QObject):
    """Moves and zooms the window from the title strip and the toolbar's
    empty space, as the system title bar it replaces would."""

    def __init__(self, window, toolbar):
        super().__init__(toolbar)
        self.window = window
        self.toolbar = toolbar

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind not in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            return False
        if event.button() != Qt.LeftButton or not self._on_title(watched, event):
            return False
        if kind == QEvent.MouseButtonPress:
            self.window.windowHandle().startSystemMove()
        elif self.window.isMaximized():
            self.window.showNormal()
        else:
            self.window.showMaximized()
        return True

    def _on_title(self, watched, event) -> bool:
        point = event.position().toPoint()
        if watched is self.window:
            return point.y() < self.window.contentsMargins().top()  # the strip
        child = self.toolbar.childAt(point)
        return child is None or child.objectName() == "wordmark"
