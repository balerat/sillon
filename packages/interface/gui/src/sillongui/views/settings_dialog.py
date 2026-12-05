"""Settings (⌘,): how the GUI looks. Changes apply as they are made.

Every control writes through `preferences.update`, which re-themes the app and
tells each window; the dialog follows `hub().changed` in turn, so a change made
elsewhere (⌘+ in the View menu) shows here too. One dialog for the app.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from sillongui import preferences, theme

__all__ = ["SettingsDialog"]

_DENSITY_LABELS = {"comfortable": "Comfortable", "compact": "Compact"}


class SettingsDialog(QDialog):
    _instance = None

    @classmethod
    def open_for(cls, parent=None) -> "SettingsDialog":
        """Shows the app's one Settings dialog, raising it if already open."""
        if cls._instance is None:
            cls._instance = SettingsDialog(parent)
            cls._instance.destroyed.connect(lambda: setattr(cls, "_instance", None))
        cls._instance.show()
        cls._instance.raise_()
        cls._instance.activateWindow()
        return cls._instance

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumWidth(460)

        # -- Appearance -- #
        self.zoom = QSlider(Qt.Horizontal, minimum=0, maximum=len(theme.ZOOMS) - 1)
        self.zoom.setPageStep(1)
        self.zoom.setTickPosition(QSlider.TicksBelow)
        self.zoom_label = QLabel(objectName="settingsHint")
        self.zoom_label.setMinimumWidth(44)
        self.zoom.valueChanged.connect(lambda i: preferences.update(zoom=theme.ZOOMS[i]))

        self.density = QComboBox()
        for key, label in _DENSITY_LABELS.items():
            self.density.addItem(label, key)
        self.density.currentIndexChanged.connect(
            lambda _: preferences.update(density=self.density.currentData())
        )

        self.translucent = QCheckBox("Blur what is behind the window")
        self.translucent.toggled.connect(lambda on: preferences.update(translucent=on))
        self.opacity = QSlider(Qt.Horizontal, minimum=40, maximum=100)
        self.opacity.setPageStep(5)
        self.opacity_label = QLabel(objectName="settingsHint")
        self.opacity_label.setMinimumWidth(44)
        self.opacity.valueChanged.connect(lambda v: preferences.update(opacity=v))
        if not preferences.BLUR_AVAILABLE:
            self.translucent.setEnabled(False)
            self.translucent.setToolTip("The window blur is macOS's; not available here.")

        # -- Run list -- #
        self.relative_dates = QCheckBox("Show recent dates as time ago (“3 h ago”)")
        self.relative_dates.toggled.connect(lambda on: preferences.update(relative_dates=on))

        # -- Window -- #
        self.restore_layout = QCheckBox("Reopen with the last size, panes and tab")
        self.restore_layout.toggled.connect(lambda on: preferences.update(restore_layout=on))

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        form.addRow(_section("APPEARANCE"))
        form.addRow("Text size", _with_label(self.zoom, self.zoom_label))
        form.addRow("Rows", self.density)
        form.addRow("Translucency", self.translucent)
        form.addRow("Opacity", _with_label(self.opacity, self.opacity_label))
        form.addRow(_section("RUN LIST"))
        form.addRow("Dates", self.relative_dates)
        form.addRow(_section("WINDOW"))
        form.addRow("Layout", self.restore_layout)

        buttons = QDialogButtonBox(QDialogButtonBox.RestoreDefaults | QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(preferences.reset)
        buttons.rejected.connect(self.close)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 16, 22, 16)
        layout.setSpacing(16)
        layout.addLayout(form)
        layout.addWidget(buttons)

        preferences.hub().changed.connect(self._show)
        self._show(preferences.current())

    def _show(self, prefs) -> None:
        """Puts `prefs` in the controls, without writing them back."""
        controls = (self.zoom, self.density, self.translucent, self.opacity,
                    self.relative_dates, self.restore_layout)
        for control in controls:
            control.blockSignals(True)
        self.zoom.setValue(theme.ZOOMS.index(prefs.zoom))
        self.zoom_label.setText(f"{prefs.zoom} %")
        self.density.setCurrentIndex(self.density.findData(prefs.density))
        self.translucent.setChecked(prefs.translucent and preferences.BLUR_AVAILABLE)
        self.opacity.setValue(prefs.opacity)
        self.opacity_label.setText(f"{prefs.opacity} %")
        self.opacity.setEnabled(self.translucent.isChecked())
        self.relative_dates.setChecked(prefs.relative_dates)
        self.restore_layout.setChecked(prefs.restore_layout)
        for control in controls:
            control.blockSignals(False)


def _section(text: str) -> QLabel:
    return QLabel(text, objectName="settingsSection")


def _with_label(slider, label) -> QWidget:
    box = QWidget()
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 0)
    row.addWidget(slider, 1)
    row.addWidget(label)
    return box
