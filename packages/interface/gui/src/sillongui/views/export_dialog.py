"""Where `Export…` writes, and whether it takes the data along."""

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

__all__ = ["ExportDialog"]


class ExportDialog(QDialog):
    """A folder (the engine names the bundle file) and an include-data switch."""

    def __init__(self, run_count: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Export runs")

        self.folder = QLineEdit(str(Path.home()))
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.folder)
        row.addWidget(browse)

        self.with_data = QCheckBox("Include the data (arrays, artifacts, figures)")
        self.with_data.setChecked(True)
        self.with_data.setToolTip("Unchecked: an index-only bundle, whose runs import as stubs.")

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Export")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Write a bundle of {run_count} run(s) into this folder:"))
        layout.addLayout(row)
        layout.addWidget(self.with_data)
        layout.addWidget(buttons)

    def _browse(self):
        chosen = QFileDialog.getExistingDirectory(self, "Export into", self.folder.text())
        if chosen:
            self.folder.setText(chosen)

    @classmethod
    def ask(cls, run_count: int, parent=None):
        """`(folder, with_data)`, or None if cancelled."""
        dialog = cls(run_count, parent)
        if dialog.exec() != QDialog.Accepted:
            return None
        return Path(dialog.folder.text()).expanduser(), dialog.with_data.isChecked()
