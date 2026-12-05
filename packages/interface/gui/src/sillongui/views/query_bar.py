"""The run list's search box: plain text filters, query terms ask the engine.

`QueryBar` parses as you type (after a short pause, or at once on Enter) and
emits `changed(query)`: a `sillongui.query.Query`, or None for an empty box.
It completes the term under the cursor from the project's own names, and says
on its status line how many runs match, or what it could not read.
"""

from html import escape

from PySide6.QtCore import QEvent, QStringListModel, Qt, QTimer, Signal
from PySide6.QtWidgets import QCompleter, QLabel, QLineEdit, QToolTip, QVBoxLayout, QWidget

from sillongui import theme
from sillongui.query import KEYWORDS, QuerySyntaxError, parse_query

__all__ = ["QueryBar", "HELP"]

PAUSE_MS = 250  # typing pause before a query runs

HELP = """<b>Filter</b>: any word matches text in any column.<br><br>
<b>Query</b> (terms combine with AND):<br>
<code>lr=0.1 &nbsp;lr&gt;0.05 &nbsp;optimizer!=adam &nbsp;optimizer~ad</code> parameters<br>
<code>param.lr&lt;1 &nbsp;meta.sillon.language=python</code><br>
<code>result.score&lt;0.3 &nbsp;analysis.r2&gt;0.9</code> read from the data<br>
<code>tag:baseline &nbsp;status:success &nbsp;author:doph &nbsp;host:gpu1</code><br>
<code>after:2026-09-01 &nbsp;before:2026-10-01</code><br>
<code>has:eigvec &nbsp;has:param.lr &nbsp;has:artifact.plot</code><br><br>
The same engine as <code>sillon query</code> and <code>project.query()</code>."""


class QueryBar(QWidget):
    changed = Signal(object)
    dismissed = Signal()  # Esc in an empty box: the user is done searching

    def __init__(self, parent=None):
        super().__init__(parent)
        self.edit = QLineEdit(
            placeholderText="Filter or query: lr>0.1  tag:baseline  after:2026-09-01"
        )
        self.edit.setClearButtonEnabled(True)
        self.edit.addAction(theme.icon("mdi6.magnify", "dim"), QLineEdit.LeadingPosition)
        help_action = self.edit.addAction(
            theme.icon("mdi6.help-circle-outline", "dim"), QLineEdit.TrailingPosition
        )
        help_action.setToolTip("Query syntax")
        help_action.triggered.connect(self.show_help)

        self.status = QLabel(objectName="queryStatus", wordWrap=True)
        self.status.setTextFormat(Qt.RichText)
        self.status.hide()

        self._pause = QTimer(self, singleShot=True, interval=PAUSE_MS)
        self._pause.timeout.connect(self.submit)
        self.edit.textEdited.connect(self._on_edited)
        self.edit.textChanged.connect(lambda text: text or self.submit())  # the clear button
        self.edit.returnPressed.connect(self.submit)

        # Esc clears the box, a second Esc leaves it.
        self.edit.installEventFilter(self)

        self._words = QStringListModel(self)
        self.completer = QCompleter(self._words, self)
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchStartsWith)
        self.completer.setWidget(self.edit)
        self.completer.popup().setObjectName("completerPopup")  # opaque, as a popup must be
        self.completer.activated.connect(self._complete)
        self.vocabulary = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        layout.addWidget(self.edit)
        layout.addWidget(self.status)

    # -- Public -- #

    def text(self) -> str:
        return self.edit.text()

    def focus(self) -> None:
        """Into the box, its text selected to type over (Find)."""
        self.edit.setFocus(Qt.ShortcutFocusReason)
        self.edit.selectAll()

    def set_text(self, text: str) -> None:
        """Types `text` in and runs it at once (tests, and future saved queries)."""
        self.edit.setText(text)
        self.submit()

    def set_vocabulary(self, vocabulary: dict) -> None:
        """The project's names (`project.load_vocabulary`), offered as completions."""
        self.vocabulary = vocabulary
        words = [f"{keyword}:" for keyword in KEYWORDS]
        words += [f"tag:{tag}" for tag in vocabulary.get("tags", [])]
        words += [f"status:{status.lower()}" for status in vocabulary.get("statuses", [])]
        words += vocabulary.get("parameters", [])
        for section, key in (("param", "parameters"), ("result", "results"),
                             ("analysis", "analyses"), ("meta", "metadata")):
            words += [f"{section}.{name}" for name in vocabulary.get(key, [])]
        words += [f"has:{name}" for name in vocabulary.get("results", [])]
        words += [f"has:artifact.{name}" for name in vocabulary.get("artifacts", [])]
        self._words.setStringList(sorted(set(words), key=str.lower))

    def show_result(self, shown: int, total: int, query) -> None:
        """Says how many runs the current text leaves, or nothing for no text."""
        if query is None:
            self.status.hide()
            return
        terms = " ".join(query.terms + query.words)
        color = theme.color("bad" if shown == 0 else "dim").name()
        self.status.setText(
            f"<span style='color:{color}'>{shown} of {total} runs</span>"
            f" <span style='color:{theme.color('slate').name()}'>· {escape(terms)}</span>"
        )
        self.status.show()

    def show_error(self, message: str) -> None:
        self.status.setText(
            f"<span style='color:{theme.color('bad').name()}'>{escape(message)}</span>"
        )
        self.status.show()

    def show_busy(self) -> None:
        self.status.setText(f"<span style='color:{theme.color('dim').name()}'>Querying…</span>")
        self.status.show()

    def show_help(self) -> None:
        QToolTip.showText(self.edit.mapToGlobal(self.edit.rect().bottomRight()), HELP, self.edit)

    # -- Typing -- #

    def submit(self) -> None:
        self._pause.stop()
        text = self.edit.text().strip()
        if not text:
            self.changed.emit(None)
            return
        try:
            query = parse_query(text)
        except QuerySyntaxError as exc:
            self.show_error(str(exc))
            return
        self.changed.emit(query)

    def eventFilter(self, watched, event):
        if (
            watched is self.edit
            and event.type() == QEvent.KeyPress
            and event.key() == Qt.Key_Escape
            and not self.completer.popup().isVisible()  # there, Esc closes the popup
        ):
            self._escape()
            return True
        return super().eventFilter(watched, event)

    def _escape(self) -> None:
        if self.edit.text():
            self.edit.clear()  # textChanged submits the empty query
        else:
            self.dismissed.emit()

    def _on_edited(self, _text) -> None:
        self._pause.start()
        prefix = self._current_token()
        if len(prefix) >= 1:
            self.completer.setCompletionPrefix(prefix)
            if self.completer.completionCount() and self.completer.currentCompletion() != prefix:
                self.completer.complete()
                return
        self.completer.popup().hide()

    def _current_token(self) -> str:
        before = self.edit.text()[: self.edit.cursorPosition()]
        return before.rsplit(" ", 1)[-1]

    def _complete(self, word: str) -> None:
        text, cursor = self.edit.text(), self.edit.cursorPosition()
        start = text.rfind(" ", 0, cursor) + 1
        # A keyword ends with ':' and waits for its value; a name waits for an operator.
        self.edit.setText(text[:start] + word + text[cursor:])
        self.edit.setCursorPosition(start + len(word))
