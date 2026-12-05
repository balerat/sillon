"""Small widgets the views share."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QLabel

__all__ = ["ElidedLabel", "paint_placeholder"]


class ElidedLabel(QLabel):
    """A label that shortens its text in the middle rather than clipping it.

    Paths are told apart by both ends — the project and the file name — so the
    middle is the part to give up. The full text stays in the tooltip.
    """

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setToolTip(text)
        self.setMinimumWidth(60)

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        hint.setWidth(60)
        return hint

    def paintEvent(self, _event):
        painter = QPainter(self)
        rect = self.contentsRect()
        text = self.fontMetrics().elidedText(self.text(), Qt.ElideMiddle, rect.width())
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(rect, Qt.AlignVCenter | Qt.AlignLeft, text)


def paint_placeholder(view, text: str) -> None:
    """Draws `text`, dim and centred, on an empty item view's viewport."""
    from sillongui import theme

    painter = QPainter(view.viewport())
    painter.setPen(theme.color("dim"))
    painter.drawText(view.viewport().rect(), Qt.AlignCenter | Qt.TextWordWrap, text)
