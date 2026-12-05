"""Run functions on the global thread pool and hand their results back by signal."""

import logging
import traceback

import shiboken6
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

__all__ = ["Task", "TaskRunner"]

logger = logging.getLogger(__name__)


class _Signals(QObject):
    # QRunnable is not a QObject, so it cannot carry signals itself.
    finished = Signal(object)
    failed = Signal(str)


class Task(QRunnable):
    """Calls `fn(*args)` off the GUI thread.

    Emits `signals.finished(result)`, or `signals.failed(traceback_text)` after
    logging the exception — the receiver decides how to show it.
    """

    def __init__(self, fn, *args):
        super().__init__()
        # Python owns the task (its runner keeps it until it reports), not the pool.
        self.setAutoDelete(False)
        self.fn = fn
        self.args = args
        self.signals = _Signals()

    def run(self):
        try:
            result = self.fn(*self.args)
        except Exception:
            logger.exception("Background task %s failed", getattr(self.fn, "__name__", self.fn))
            self.signals.failed.emit(traceback.format_exc())
        else:
            self.signals.finished.emit(result)


class TaskRunner:
    """Starts tasks, and keeps each one alive exactly until it has reported.

    Callbacks run on the GUI thread. One runner per widget that starts work:
    `owner`, that widget. A task that reports after its owner is deleted
    (a window closed mid-load) is dropped, not delivered to a dead widget.
    """

    def __init__(self, owner=None):
        self._owner = owner
        self._running = set()

    def run(self, fn, *args, on_finished, on_failed) -> Task:
        task = Task(fn, *args)

        def reported(callback):
            def deliver(payload):
                self._running.discard(task)
                if self._owner is None or shiboken6.isValid(self._owner):
                    callback(payload)

            return deliver

        task.signals.finished.connect(reported(on_finished))
        task.signals.failed.connect(reported(on_failed))
        self._running.add(task)
        QThreadPool.globalInstance().start(task)
        return task

    def __len__(self):
        """How many tasks have not reported yet."""
        return len(self._running)
