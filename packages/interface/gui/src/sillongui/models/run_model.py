"""The run list, as a Qt item model."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItem, QStandardItemModel

__all__ = ["COLUMNS", "UUID_ROLE", "build_run_model"]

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


def _item(value) -> QStandardItem:
    item = QStandardItem()
    # DisplayRole with the raw value, so counts sort as numbers, not text.
    item.setData(value if isinstance(value, (int, float)) else str(value), Qt.DisplayRole)
    item.setEditable(False)
    return item


def build_run_model(runs: list[dict], parent=None) -> QStandardItemModel:
    """One row per run card, in the order given."""
    model = QStandardItemModel(0, len(COLUMNS), parent)
    model.setHorizontalHeaderLabels([header for header, _ in COLUMNS])
    for run in runs:
        row = [_item(run.get(key, "")) for _, key in COLUMNS]
        row[0].setData(run["uuid"], UUID_ROLE)
        row[0].setToolTip(run["uuid"])
        model.appendRow(row)
    return model
