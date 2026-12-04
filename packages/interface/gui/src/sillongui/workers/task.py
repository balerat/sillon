"""Run a function on the global thread pool and hand its result back by signal."""

import logging
import traceback

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

__all__ = ["Task", "run_in_pool"]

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
        # Python owns the task (callers keep it until it reports), not the pool.
        self.setAutoDelete(False)
        self.fn = fn
        self.args = args
        self.signals = _Signals()
        self.done = False  # set before either signal, so receivers see it

    def run(self):
        try:
            result = self.fn(*self.args)
        except Exception:
            logger.exception("Background task %s failed", getattr(self.fn, "__name__", self.fn))
            self.done = True
            self.signals.failed.emit(traceback.format_exc())
        else:
            self.done = True
            self.signals.finished.emit(result)


def run_in_pool(fn, *args, on_finished, on_failed) -> Task:
    """Starts `fn(*args)` on the global pool and wires both outcomes."""
    task = Task(fn, *args)
    task.signals.finished.connect(on_finished)
    task.signals.failed.connect(on_failed)
    QThreadPool.globalInstance().start(task)
    return task
