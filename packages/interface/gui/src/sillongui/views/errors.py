"""How a failure reaches the user: a dialog with the traceback attached."""

from PySide6.QtWidgets import QMessageBox

__all__ = ["show_error"]


def show_error(parent, message: str, details: str) -> None:
    """Non-blocking error dialog; `details` (the traceback) is one click away.

    The failure has already been logged by whoever caught it.
    """
    box = QMessageBox(QMessageBox.Critical, "sillon", message, parent=parent)
    box.setDetailedText(details)
    box.open()
