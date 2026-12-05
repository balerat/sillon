"""The Params and Results tabs: one run's values, as a name/value table."""

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QFont
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

from sillongui import theme
from sillongui.project import ArraySummary
from sillongui.views.widgets import paint_placeholder

__all__ = ["ValueTable", "format_value"]


def format_value(value) -> str:
    """How a parameter or result reads in a table cell."""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, np.ndarray):
        return np.array2string(value, separator=", ")
    if isinstance(value, np.generic):
        return str(value.item())
    return str(value)


class ValueTable(QTableWidget):
    """Name | Value, read-only, in the order the run logged them.

    `empty_text` is shown while there are no rows.
    """

    def __init__(self, empty_text="", parent=None):
        super().__init__(0, 2, parent)
        self.empty_text = empty_text
        self.setHorizontalHeaderLabels(["Name", "Value"])
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.horizontalHeader().setStretchLastSection(True)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setWordWrap(False)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)

    def set_rows(self, rows) -> None:
        self.setRowCount(0)
        self.setRowCount(len(rows))
        dim = QBrush(theme.color("dim"))
        bold = QFont()
        bold.setBold(True)
        italic = QFont()
        italic.setItalic(True)
        for row, (name, value) in enumerate(rows):
            text = format_value(value)
            cell = QTableWidgetItem(text)
            cell.setToolTip(text)
            if isinstance(value, ArraySummary):
                cell.setForeground(dim)
                cell.setFont(italic)
                cell.setToolTip(f"{text} — too big for a cell; browse it in the Data tab.")
            elif isinstance(value, Exception):
                cell.setText(f"error: {text}")
                cell.setForeground(QBrush(theme.color("bad")))
            # As the CLI's cards: bold dim labels, spray values.
            name_cell = QTableWidgetItem(str(name))
            name_cell.setFont(bold)
            name_cell.setForeground(dim)
            self.setItem(row, 0, name_cell)
            self.setItem(row, 1, cell)

    def set_empty_text(self, text: str) -> None:
        self.empty_text = text
        self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.rowCount() == 0 and self.empty_text:
            paint_placeholder(self, self.empty_text)
