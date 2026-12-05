"""The Figures tab: each figure a run logged, with what it was made from."""

from html import escape
from pathlib import Path
from urllib.parse import quote, unquote

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QImage, QImageReader, QPixmap
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sillongui import theme
from sillongui.project import MAX_LOAD_BYTES
from sillongui.workers.task import TaskRunner

__all__ = ["FigureView", "read_image"]

MAX_SIDE = 4096  # pixels: a figure is decoded no larger than this, either way


def _raster_formats() -> set:
    # Not SVG (it has its own widget), and not PDF: some platforms' image
    # plugins rasterise its first page, others cannot; a PDF viewer does it right.
    supported = {bytes(f).decode().lower() for f in QImageReader.supportedImageFormats()}
    return supported - {"svg", "pdf"}


def read_image(path) -> QImage:
    """Decodes a raster figure, no larger than `MAX_SIDE`.

    Safe off the GUI thread (a QImage is; a QPixmap is not). Refuses files
    over the load limit rather than decoding them to find out.
    """
    path = Path(path)
    size = path.stat().st_size
    if size > MAX_LOAD_BYTES:
        raise ValueError(
            f"{path.name} is {size / 1e6:.0f} MB, over the "
            f"{MAX_LOAD_BYTES / 1e6:.0f} MB display limit."
        )
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    full = reader.size()
    if full.isValid() and max(full.width(), full.height()) > MAX_SIDE:
        reader.setScaledSize(full.scaled(MAX_SIDE, MAX_SIDE, Qt.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        raise ValueError(f"Could not decode {path.name}: {reader.errorString()}")
    return image


class _FittedImage(QLabel):
    """An image shrunk to fit its space, never blown up past its own size."""

    def __init__(self):
        super().__init__(alignment=Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self._pixmap = QPixmap()

    def set_image(self, image: QImage) -> None:
        self._pixmap = QPixmap.fromImage(image)
        self._fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        if self._pixmap.isNull():
            self.clear()
            return
        size = self._pixmap.size()
        if size.width() > self.width() or size.height() > self.height():
            size = size.scaled(self.size(), Qt.KeepAspectRatio)
        self.setPixmap(
            self._pixmap.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )


class FigureView(QWidget):
    """A run's figures on the left, the selected one on the right.

    Below it: its caption, and the parameters and results it was built from.
    Emits `used_clicked(name)` when one of those is clicked, and
    `failed(message, traceback)` when a figure cannot be decoded.
    """

    used_clicked = Signal(str)
    failed = Signal(str, str)

    MESSAGE, IMAGE, SVG = range(3)

    def __init__(self, empty_text="", parent=None):
        super().__init__(parent)
        self._tasks = TaskRunner(self)
        self._figures = []
        self._known = set()
        self._shown = None  # the figure on display, or being decoded
        self._empty_text = empty_text

        self.files = QListWidget(objectName="fileList")
        self.files.currentRowChanged.connect(self._show_figure)

        self.message = QLabel(alignment=Qt.AlignCenter, objectName="emptyState", wordWrap=True)
        self.image = _FittedImage()
        self.svg = QSvgWidget()
        self.stack = QStackedWidget(objectName="figureStage")
        self.stack.setAttribute(Qt.WA_StyledBackground)  # the card's colour, not the window's
        for page in (self.message, self.image, self.svg):
            self.stack.addWidget(page)

        self.caption = QLabel(objectName="caption", wordWrap=True)
        self.caption.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.used = QLabel(objectName="used", wordWrap=True)
        self.used.setTextFormat(Qt.RichText)
        self.used.linkActivated.connect(lambda href: self.used_clicked.emit(unquote(href)))
        self.open_button = QPushButton(theme.icon("mdi6.open-in-new"), "Open in default app")
        self.open_button.setCursor(Qt.PointingHandCursor)
        self.open_button.clicked.connect(self.open_current)

        self.footer = QWidget(objectName="figureFooter")
        self.footer.setAttribute(Qt.WA_StyledBackground)
        text = QVBoxLayout()
        text.addWidget(self.caption)
        text.addWidget(self.used)
        footer = QHBoxLayout(self.footer)
        footer.setContentsMargins(12, 8, 12, 8)
        footer.addLayout(text, 1)
        footer.addWidget(self.open_button, 0, Qt.AlignTop)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        right_layout.addWidget(self.stack, 1)
        right_layout.addWidget(self.footer)

        splitter = QSplitter(Qt.Horizontal, objectName="inner")
        splitter.addWidget(self.files)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([180, 700])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)
        self.set_figures([])

    # -- Public -- #

    def set_figures(self, figures, known_names=()) -> None:
        """`figures`: `FigureFile`s. `known_names`: the run's parameters and
        results, which the `used` lists link to. Shows the first figure."""
        self._figures = list(figures)
        self._known = set(known_names)
        self.files.blockSignals(True)
        self.files.clear()
        for figure in self._figures:
            item = QListWidgetItem(theme.icon(_icon_for(figure.format), "foam"), figure.name)
            item.setToolTip(f"{figure.name} ({figure.format or 'unknown format'})")
            if figure.path is None:
                item.setForeground(theme.color("dim"))
            self.files.addItem(item)
        self.files.blockSignals(False)
        self.files.setVisible(len(self._figures) > 1)
        self.files.setCurrentRow(0 if self._figures else -1)
        self._show_figure(self.files.currentRow())

    def set_empty_text(self, text) -> None:
        self._empty_text = text
        if not self._figures:
            self.message.setText(text)

    def current(self):
        row = self.files.currentRow()
        return self._figures[row] if 0 <= row < len(self._figures) else None

    def open_current(self) -> None:
        """Hands the figure file to the system's default app (a PDF viewer…)."""
        figure = self.current()
        if figure is not None and figure.path is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(figure.path)))

    # -- Display -- #

    def _show_figure(self, row) -> None:
        figure = self._figures[row] if 0 <= row < len(self._figures) else None
        self._shown = figure
        self.image.set_image(QImage())
        self.footer.setVisible(figure is not None)
        if figure is None:
            self._message(self._empty_text)
            return

        self.caption.setText(figure.caption or "")
        self.caption.setVisible(bool(figure.caption))
        self.used.setText(self._used_html(figure.used))
        self.used.setVisible(bool(figure.used))
        self.open_button.setEnabled(figure.path is not None)

        if figure.path is None:
            self._message(f"{figure.name} was logged, but its file is not on disk.")
        elif figure.format == "svg":
            self.svg.load(str(figure.path))
            # Per load: loading resets the renderer's mode to stretch-to-fill.
            self.svg.renderer().setAspectRatioMode(Qt.KeepAspectRatio)
            self.stack.setCurrentIndex(self.SVG)
        elif figure.format in _raster_formats():
            self._message("Loading…")
            self._tasks.run(
                read_image,
                figure.path,
                on_finished=lambda image, figure=figure: self._image_read(figure, image),
                on_failed=lambda details, figure=figure: self._image_failed(figure, details),
            )
        else:
            self._message(
                f"{figure.name} is a {figure.format.upper() or 'file'} this tab cannot "
                "draw.\nOpen it in your default app."
            )

    def _image_read(self, figure, image) -> None:
        if figure is not self._shown:
            return  # the selection moved on while it decoded
        self.image.set_image(image)
        self.stack.setCurrentIndex(self.IMAGE)

    def _image_failed(self, figure, details) -> None:
        if figure is not self._shown:
            return
        self._message(details.strip().splitlines()[-1])
        self.failed.emit(f"Could not show figure {figure.name}.", details)

    def _message(self, text) -> None:
        self.message.setText(text)
        self.stack.setCurrentIndex(self.MESSAGE)

    def _used_html(self, used) -> str:
        foam = theme.color("foam").name()
        names = []
        for name in used:
            if name in self._known:
                names.append(
                    f"<a href='{quote(name)}' style='color:{foam}; text-decoration:none'>"
                    f"{escape(name)}</a>"
                )
            else:
                names.append(escape(name))  # not a parameter or result of this run
        return "Built from " + ", ".join(names)


def _icon_for(fmt: str) -> str:
    if fmt == "pdf":
        return "mdi6.file-pdf-box"
    if fmt == "svg":
        return "mdi6.vector-curve"
    return "mdi6.chart-line"
