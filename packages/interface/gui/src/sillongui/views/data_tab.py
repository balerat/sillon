"""The Data tab's place-holder: the silx viewer is built the first time it shows.

silx's data viewer is half the GUI's start-up (its plots pull in matplotlib
and OpenGL), and only this tab needs it. `DataTab` stands in for `DataView`
until then: it remembers the selected run and hands it over when it builds the
viewer. `prewarm()` imports silx on a background thread once the window is up,
so the first visit to the tab is quick too.
"""

import logging
import threading

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

__all__ = ["DataTab", "prewarm"]

logger = logging.getLogger(__name__)


def _import_viewer() -> None:
    try:
        import sillongui.views.data_view  # noqa: F401  (the import is the work)
    except Exception:
        # Not fatal here: the tab imports it again when it opens, and reports it then.
        logger.exception("Could not import the data viewer ahead of time")


def prewarm() -> threading.Thread:
    """Imports the data viewer's modules off the GUI thread (no widgets made)."""
    thread = threading.Thread(target=_import_viewer, name="sillon-prewarm", daemon=True)
    thread.start()
    return thread


class DataTab(QWidget):
    """Stands in for `DataView` until the tab is first shown (or `ensure()`)."""

    failed = Signal(str, str)  # as DataView.failed

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.project = project
        self.view = None
        self._uuid = None
        self._placeholder = QLabel("Opening the data viewer…", objectName="emptyState")
        self._placeholder.setAlignment(Qt.AlignCenter)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.addWidget(self._placeholder)

    def ensure(self):
        """The real `DataView`, built now if it was not yet."""
        if self.view is None:
            from sillongui.views.data_view import DataView

            self.view = DataView(self.project)
            self.view.failed.connect(self.failed)
            self._layout.removeWidget(self._placeholder)
            self._placeholder.deleteLater()
            self._layout.addWidget(self.view)
            self.view.show_run(self._uuid)
        return self.view

    def show_run(self, uuid) -> None:
        self._uuid = uuid
        if self.view is not None:
            self.view.show_run(uuid)

    def close_file(self) -> None:
        if self.view is not None:
            self.view.close_file()

    def showEvent(self, event):
        super().showEvent(event)
        if self.view is None:
            QTimer.singleShot(0, self.ensure)  # the place-holder paints first
