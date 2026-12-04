"""The run list, as a Qt item model."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QFont, QStandardItem, QStandardItemModel

from sillongui import theme

__all__ = ["COLUMNS", "UUID_ROLE", "SORT_ROLE", "build_run_model", "format_runtime"]

# (header, key in a `get_project_context` run card)
COLUMNS = [
    ("Name", "name"),
    ("Status", "status"),
    ("Date", "timestamp"),
    ("Runtime", "runtime"),
    ("Params", "param_count"),
    ("Assets", "asset_count"),
]

# The run's uuid, stored on its Name item: names are unique today, but the
# uuid is what every engine function accepts unambiguously.
UUID_ROLE = Qt.UserRole + 1

# What a column sorts by: the raw value, while DisplayRole holds what reads well.
SORT_ROLE = Qt.UserRole + 2


def format_runtime(runtime) -> str:
    """Seconds as `48 ms`, `32.5 s`, `4 min 12 s`, `2 h 05 min`; anything else as stored."""
    try:
        seconds = float(runtime)
    except (TypeError, ValueError):
        return str(runtime)
    if seconds < 1:
        return f"{seconds * 1000:.0f} ms"
    if seconds < 60:
        return f"{seconds:.1f} s"
    if seconds < 3600:
        return f"{int(seconds // 60)} min {int(seconds % 60)} s"
    return f"{int(seconds // 3600)} h {int(seconds % 3600 // 60):02d} min"


def _sort_key(value):
    try:
        return float(value)  # runtimes are stored as text
    except (TypeError, ValueError):
        return str(value)


def _item(value, text=None) -> QStandardItem:
    item = QStandardItem(str(value) if text is None else text)
    item.setData(_sort_key(value), SORT_ROLE)
    item.setEditable(False)
    return item


def _style_row(row, status) -> None:
    """The CLI's run table: bold names, coloured status, dim time, foam counts."""
    bold = QFont()
    bold.setBold(True)
    row[0].setFont(bold)
    row[1].setFont(bold)
    row[1].setForeground(QBrush(theme.status_color(status)))
    for item in row[2:4]:  # Date, Runtime
        item.setForeground(QBrush(theme.color("dim")))
    for item in row[4:]:  # Params, Assets
        item.setForeground(QBrush(theme.color("foam")))
        item.setTextAlignment(Qt.AlignCenter)


def build_run_model(runs: list[dict], parent=None) -> QStandardItemModel:
    """One row per run card, in the order given."""
    model = QStandardItemModel(0, len(COLUMNS), parent)
    model.setHorizontalHeaderLabels([header for header, _ in COLUMNS])
    for run in runs:
        row = [
            _item(run.get(key, ""), format_runtime(run.get(key)) if key == "runtime" else None)
            for _, key in COLUMNS
        ]
        row[0].setData(run["uuid"], UUID_ROLE)
        row[0].setToolTip(run["uuid"])
        _style_row(row, run.get("status"))
        model.appendRow(row)
    return model
