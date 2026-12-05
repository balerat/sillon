"""The Source tab: every file of a run's code, with line numbers and colours."""

import bisect

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import (
    QFont,
    QFontDatabase,
    QFontMetrics,
    QPainter,
    QSyntaxHighlighter,
    QTextCharFormat,
)
from PySide6.QtWidgets import (
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from sillongui import theme

__all__ = ["SourceView", "CodeView", "PythonHighlighter"]


def _format(color_name, bold=False, italic=False) -> QTextCharFormat:
    fmt = QTextCharFormat()
    fmt.setForeground(theme.color(color_name))
    if bold:
        fmt.setFontWeight(QFont.Bold)
    fmt.setFontItalic(italic)
    return fmt


def _token_formats():
    """Pygments token types in the sillon palette. Checked most specific first."""
    from pygments.token import Comment, Keyword, Name, Number, Operator, String

    return [
        (Comment, _format("dim", italic=True)),
        (String.Doc, _format("dim", italic=True)),
        (String, _format("ember")),
        (Number, _format("good")),
        (Keyword, _format("foam", bold=True)),
        (Operator.Word, _format("foam", bold=True)),  # and, or, not, in, is
        (Name.Decorator, _format("ember_soft")),
        (Name.Builtin, _format("foam")),
        (Name.Function, _format("ember_soft", bold=True)),
        (Name.Class, _format("ember_soft", bold=True)),
    ]


class PythonHighlighter(QSyntaxHighlighter):
    """Colours Python source with pygments, lexing the whole file at once.

    Line-by-line lexing gets multi-line strings and docstrings wrong, so the
    whole text is lexed first (`prepare`) and each block then paints its slice.
    """

    def __init__(self, document):
        super().__init__(document)
        self._formats = _token_formats()
        self._starts, self._spans = [], []  # sorted span starts; (start, length, format)

    def prepare(self, text: str) -> None:
        """Lexes `text`. Call before the document is given it: Qt re-highlights on
        the change, ahead of any handler of ours."""
        from pygments.lexers import PythonLexer

        self._starts, self._spans = [], []
        position = 0
        for token, value in PythonLexer(stripnl=False, ensurenl=False).get_tokens(text):
            fmt = self._format_for(token)
            if fmt is not None and value:
                self._starts.append(position)
                self._spans.append((position, len(value), fmt))
            position += len(value)

    def _format_for(self, token):
        for kind, fmt in self._formats:
            if token in kind:
                return fmt
        return None

    def highlightBlock(self, text):
        begin = self.currentBlock().position()
        end = begin + len(text)
        # The span that may straddle the block start, then those inside it.
        index = max(bisect.bisect_right(self._starts, begin) - 1, 0)
        while index < len(self._spans):
            start, length, fmt = self._spans[index]
            if start >= end:
                break
            lo, hi = max(start, begin), min(start + length, end)
            if hi > lo:
                self.setFormat(lo - begin, hi - lo, fmt)
            index += 1


class _Gutter(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, event):
        self.editor.paint_gutter(event)


class CodeView(QPlainTextEdit):
    """Read-only code with a line-number gutter, in a fixed-width font."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        font.setPointSizeF(max(font.pointSizeF(), 12))  # macOS gives 11 pt: small for reading
        self.setFont(font)
        self.setObjectName("code")
        self.highlighter = PythonHighlighter(self.document())
        self._gutter = _Gutter(self)
        self.blockCountChanged.connect(self._fit_gutter)
        self.updateRequest.connect(self._scroll_gutter)
        self._fit_gutter()

    def set_code(self, text: str) -> None:
        # One character per line break, as the document counts them, so the
        # lexer's offsets and the document's agree.
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if text or self.highlighter._spans:  # nothing to lex in an empty view
            self.highlighter.prepare(text)
        self.setPlainText(text)

    def gutter_width(self) -> int:
        digits = max(3, len(str(self.blockCount())))
        return 16 + QFontMetrics(self.document().defaultFont()).horizontalAdvance("9") * digits

    def _fit_gutter(self, *_):
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _scroll_gutter(self, rect, dy):
        if dy:
            self._gutter.scroll(0, dy)
        else:
            self._gutter.update(0, rect.y(), self._gutter.width(), rect.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        area = self.contentsRect()
        self._gutter.setGeometry(QRect(area.left(), area.top(), self.gutter_width(), area.height()))

    def paint_gutter(self, event):
        painter = QPainter(self._gutter)
        painter.fillRect(event.rect(), theme.window_color())
        painter.setPen(theme.color("dim"))
        # The code's own font and line boxes, or the numbers drift off their lines.
        painter.setFont(self.document().defaultFont())
        block = self.firstVisibleBlock()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        while block.isValid() and top <= event.rect().bottom():
            height = round(self.blockBoundingRect(block).height())
            if block.isVisible():
                painter.drawText(0, top, self._gutter.width() - 8, height,
                                 Qt.AlignRight | Qt.AlignVCenter, str(block.blockNumber() + 1))
            top += height
            block = block.next()


class SourceView(QWidget):
    """A run's files on the left (entry script first), the selected one on the right."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.files = QListWidget()
        self.files.setObjectName("fileList")
        self.files.currentRowChanged.connect(self._show_file)
        self.code = CodeView()
        self._sources = []

        splitter = QSplitter(Qt.Horizontal, objectName="inner")
        splitter.addWidget(self.files)
        splitter.addWidget(self.code)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([180, 700])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)
        self.set_sources([])

    def set_sources(self, sources) -> None:
        """`sources`: `SourceFile`s, entry script first. Shows the entry script."""
        self._sources = list(sources)
        self.files.blockSignals(True)
        self.files.clear()
        for source in self._sources:
            item = QListWidgetItem(source.name)
            item.setToolTip(source.name + ("  — entry script" if source.entry else ""))
            if source.entry:
                item.setIcon(theme.icon("mdi6.play-circle-outline", "foam"))
            else:
                item.setIcon(theme.icon("mdi6.language-python", "dim"))
            if source.text is None:
                item.setForeground(theme.color("dim"))
            self.files.addItem(item)
        self.files.blockSignals(False)
        # One file needs no list to choose from.
        self.files.setVisible(len(self._sources) > 1)
        self.files.setCurrentRow(0 if self._sources else -1)
        self._show_file(self.files.currentRow())

    def _show_file(self, row) -> None:
        if not 0 <= row < len(self._sources):
            self.code.set_code("")
            self.code.setPlaceholderText("No source was recorded for this run.")
            return
        source = self._sources[row]
        self.code.set_code(source.text or "")
        self.code.setPlaceholderText(
            "" if source.text is not None
            else f"{source.name} is in this run's code version, but its text is not in the "
                 "project's source store."
        )
