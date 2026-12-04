"""The Params, Results and Source tabs: one run's values, as text."""

import numpy as np
from PySide6.QtGui import QBrush, QFont, QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
)

from sillongui import theme
from sillongui.project import ArraySummary

__all__ = ["ValueTable", "SourceView", "format_value"]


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
    """Name | Value, read-only, in the order the run logged them."""

    def __init__(self, parent=None):
        super().__init__(0, 2, parent)
        self.setHorizontalHeaderLabels(["Name", "Value"])
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.horizontalHeader().setStretchLastSection(True)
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


class SourceView(QPlainTextEdit):
    """The run's main script, read-only, in a fixed-width font."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))

    def set_source(self, source) -> None:
        self.setPlainText(source or "")
        self.setPlaceholderText("" if source else "No source was recorded for this run.")
