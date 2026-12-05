"""The run list, as a Qt item model."""

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QStandardItem, QStandardItemModel

from sillongui import theme

__all__ = [
    "COLUMNS", "UUID_ROLE", "SORT_ROLE", "build_run_model", "format_date", "format_runtime",
]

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


def format_date(stamp, relative: bool = False, now: datetime | None = None) -> str:
    """`2026-10-01-15:11:17` as `2026-10-01  15:11`: the seconds are noise in a list.

    `relative` says how long ago instead (`just now`, `5 min ago`, `3 h ago`,
    `yesterday`, `4 days ago`), for the last week; older runs keep their date.
    """
    text = str(stamp or "")
    if len(text) < 16 or text[10] != "-":
        return text
    if relative:
        try:
            when = datetime.strptime(text[:19], "%Y-%m-%d-%H:%M:%S")
        except ValueError:
            when = None
        if when is not None:
            ago = _ago(when, now or datetime.now())
            if ago:
                return ago
    return f"{text[:10]}  {text[11:16]}"


def _ago(when: datetime, now: datetime) -> str:
    seconds = (now - when).total_seconds()
    if seconds < 0:
        return ""  # a clock elsewhere is ahead: the date says it best
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400 and when.date() == now.date():
        return f"{int(seconds // 3600)} h ago"
    days = (now.date() - when.date()).days
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"{days} days ago"
    return ""


def _style_row(row, status) -> None:
    """Calm by default: the eye goes to the name and to what failed.

    The status is a dot in its colour; its text stays quiet unless the run
    went wrong. Dates, runtimes and counts are secondary, so dim.
    """
    color = theme.status_color(status)
    row[1].setIcon(theme.dot(color))
    row[1].setText(str(status or "").capitalize())
    failed = str(status) in theme.FAILED_STATUSES
    row[1].setForeground(QBrush(color if failed else theme.color("dim")))
    for item in row[2:]:  # Date, Runtime, Params, Assets
        item.setForeground(QBrush(theme.color("dim")))
    for item in row[4:]:
        item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    row[2].setToolTip(str(row[2].data(SORT_ROLE)))


def build_run_model(runs: list[dict], parent=None, relative_dates=False) -> QStandardItemModel:
    """One row per run card, in the order given."""
    now = datetime.now()
    formats = {
        "runtime": format_runtime,
        "timestamp": lambda stamp: format_date(stamp, relative_dates, now),
    }
    model = QStandardItemModel(0, len(COLUMNS), parent)
    model.setHorizontalHeaderLabels([header for header, _ in COLUMNS])
    for column in (4, 5):  # counts: right-aligned, headers with them
        model.setHeaderData(
            column, Qt.Horizontal, Qt.AlignRight | Qt.AlignVCenter, Qt.TextAlignmentRole
        )
    for run in runs:
        row = [
            _item(run.get(key, ""), formats[key](run.get(key)) if key in formats else None)
            for _, key in COLUMNS
        ]
        row[0].setData(run["uuid"], UUID_ROLE)
        row[0].setToolTip(run["uuid"])
        _style_row(row, run.get("status"))
        model.appendRow(row)
    return model
