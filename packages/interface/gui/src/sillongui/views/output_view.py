"""The Output tab: the last diff as a table, and a log of every command."""

import time

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QBrush,
    QFontDatabase,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QHeaderView,
    QPlainTextEdit,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from sillongui import theme
from sillongui.models.run_model import format_runtime
from sillongui.project import MAX_LOAD_BYTES
from sillongui.views.details_view import format_value

__all__ = ["OutputView", "DiffView"]

_LIMIT_MB = MAX_LOAD_BYTES // (1024 * 1024)


def _pct(delta) -> str:
    return "" if delta is None else f"{delta:+.2f}%"


def _summary(side: dict) -> str:
    """One side of a result comparison, as `silloncore.diff` described it."""
    kind = side.get("kind")
    if kind == "scalar":
        return format_value(side.get("value"))
    if kind == "array":
        text = f"{side.get('dtype')} {tuple(side.get('shape') or ())}"
        stats = side.get("stats")
        if stats:
            text += f"  mean {stats['mean']:.6g}"
        return text
    if kind in ("sequence", "mapping"):
        return f"{kind} of {side.get('length')}"
    return ""


def _change_color(change: str):
    """How a Change cell reads at a glance, in the CLI's colours."""
    if change.startswith("not compared"):
        return theme.color("ember")
    if change == "only in target":
        return theme.color("good")
    if change == "only in baseline":
        return theme.color("bad")
    if change in ("same", "cosmetic"):
        return theme.color("dim")
    return theme.color("foam")  # changed, and the % deltas


class _DiffHighlighter(QSyntaxHighlighter):
    """Unified-diff colouring: additions green, removals red, hunks foam."""

    def __init__(self, document):
        super().__init__(document)
        self.formats = {}
        for prefix, name in (("+", "good"), ("-", "bad"), ("@", "foam")):
            fmt = QTextCharFormat()
            fmt.setForeground(theme.color(name))
            self.formats[prefix] = fmt
        self.header = QTextCharFormat()
        self.header.setForeground(theme.color("dim"))
        self.header.setFontWeight(700)

    def highlightBlock(self, text):
        if text.startswith(("+++", "---")):
            self.setFormat(0, len(text), self.header)
        elif text[:1] in self.formats:
            self.setFormat(0, len(text), self.formats[text[:1]])


_RESULT_CHANGE = {
    "same": "same",
    "added": "only in target",
    "removed": "only in baseline",
}


_CODE_CHANGE = {
    "changed": "logic changed",
    "constants": "constants differ",
    "cosmetic": "cosmetic",
    "added": "only in target",
    "removed": "only in baseline",
    "same": "same",
}


def _code_change(info: dict) -> str:
    change = _CODE_CHANGE.get(info["status"], info["status"])
    if info.get("missing"):
        change += " (source not recorded)"
    return change


def _result_change(entry: dict) -> str:
    status = entry["status"]
    if status in _RESULT_CHANGE:
        return _RESULT_CHANGE[status]
    if status == "unknown":
        return f"not compared (over {_LIMIT_MB} MB)"
    reason = entry.get("reason")
    delta = _pct(entry.get("delta_pct"))
    return " ".join(part for part in ("changed", reason and f"({reason})", delta) if part)


class DiffView(QWidget):
    """Name | Baseline | Target | Change, grouped by what was compared."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["", "Baseline", "Target", "Change"])
        self.tree.setUniformRowHeights(True)
        self.tree.setRootIsDecorated(False)
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tree.header().setStretchLastSection(True)
        self.tree.currentItemChanged.connect(self._follow_code_row)
        self._diff_lines = {}  # file name -> first line of its hunks in source_diff

        self.source_diff = QPlainTextEdit(readOnly=True)
        self.source_diff.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.source_diff.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.source_diff.setPlaceholderText(
            "No source diff: the code is the same, or was not recorded."
        )
        self._highlighter = _DiffHighlighter(self.source_diff.document())

        splitter = QSplitter(Qt.Vertical, objectName="inner")
        splitter.addWidget(self.tree)
        splitter.addWidget(self.source_diff)
        splitter.setSizes([300, 250])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)

    def section(self, title) -> QTreeWidgetItem:
        """The top-level row titled `title` (tests and readers find rows by it)."""
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            if item.text(0).startswith(title):
                return item
        raise KeyError(title)

    def show_diff(self, diff: dict) -> None:
        self.tree.clear()
        baseline, target = diff["runs"]
        self.tree.setHeaderLabels(
            ["", f"Baseline: {baseline['name']}", f"Target: {target['name']}", "Change"]
        )

        params = diff["parameters"]
        section = self._section(
            f"Parameters — {len(params['changed'])} changed, "
            f"{len(params['added'])} added, {len(params['removed'])} removed, "
            f"{params['unchanged']} unchanged"
        )
        for key, change in params["changed"].items():
            self._row(section, key, format_value(change["old"]), format_value(change["new"]),
                      _pct(change["delta_pct"]) or "changed")
        for key in params["added"]:
            self._row(section, key, "", "", "only in target")
        for key in params["removed"]:
            self._row(section, key, "", "", "only in baseline")

        results = diff["results"]
        section = self._section(f"Results — {len(results)}")
        for name, entry in results.items():
            self._row(section, name, _summary(entry.get("old") or {}),
                      _summary(entry.get("new") or {}), _result_change(entry))

        code = diff["code"]
        if not code["known"]:
            verdict = "not recorded"
        elif code["same_logic"]:
            verdict = "same logic" + (", constants differ" if code["constants_differ"] else "")
        else:
            verdict = "logic differs"
        section = self._section(f"Code — {verdict}")
        parts, line, self._diff_lines = [], 0, {}
        for name, info in code["files"].items():
            row = self._row(section, name, "", "", _code_change(info))
            row.setData(0, Qt.UserRole, name)
            if info.get("diff"):
                self._diff_lines[name] = line
                parts.append(info["diff"])
                line += info["diff"].count("\n")
                row.setToolTip(0, f"{name}: select to show its change below")

        context = {key: pair for key, pair in diff["context"].items() if pair}
        section = self._section(f"Context — {len(context)} differ")
        for key, (old, new) in context.items():
            shown = format_runtime if key == "runtime" else format_value
            self._row(section, key, shown(old), shown(new), "changed")

        self.tree.expandAll()
        text = "".join(parts) or code.get("source_diff", "")
        self.source_diff.setPlainText(text)
        # No room spent on an empty pane; the Code section already says why.
        self.source_diff.setVisible(bool(text))

    def show_file_change(self, name: str) -> bool:
        """Scrolls the source diff to `name`'s first hunk; False if it has none."""
        line = self._diff_lines.get(name)
        if line is None:
            return False
        block = self.source_diff.document().findBlockByNumber(line)
        self.source_diff.setTextCursor(QTextCursor(block))
        self.source_diff.verticalScrollBar().setValue(line)
        return True

    def _follow_code_row(self, current, _previous) -> None:
        if current is not None and current.data(0, Qt.UserRole):
            self.show_file_change(current.data(0, Qt.UserRole))

    def _section(self, title) -> QTreeWidgetItem:
        item = QTreeWidgetItem([title])
        font = item.font(0)
        font.setBold(True)
        item.setFont(0, font)
        item.setForeground(0, QBrush(theme.color("foam")))
        self.tree.addTopLevelItem(item)
        item.setFirstColumnSpanned(True)  # only takes once the item is in the tree
        return item

    @staticmethod
    def _row(parent, *texts) -> QTreeWidgetItem:
        item = QTreeWidgetItem(parent, list(texts))
        for column, text in enumerate(texts):
            item.setToolTip(column, text)
        item.setForeground(3, QBrush(_change_color(texts[3])))
        return item


class OutputView(QWidget):
    """The last diff above, the command log below."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.diff_view = DiffView()
        self.diff_view.hide()  # until there is a diff to show

        self.log_view = QPlainTextEdit(readOnly=True)
        self.log_view.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.log_view.setPlaceholderText("Command results and errors appear here.")

        splitter = QSplitter(Qt.Vertical, objectName="inner")
        splitter.addWidget(self.diff_view)
        splitter.addWidget(self.log_view)
        splitter.setSizes([500, 120])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)

    def log(self, text: str) -> None:
        self.log_view.appendPlainText(f"{time.strftime('%H:%M:%S')}  {text}")

    def show_diff(self, diff: dict) -> None:
        self.diff_view.show_diff(diff)
        self.diff_view.show()
