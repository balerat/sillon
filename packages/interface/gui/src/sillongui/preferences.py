"""The GUI's own settings: how it looks, and the window layout it reopens with.

They live in an INI file of the GUI's (`QSettings`, "sillon/sillon-gui"), never
in a project: nothing here touches a project or its database. `current()` is
the one copy in use; `update(...)` changes it, saves it, re-themes the app and
announces it on `hub().changed` for the windows to follow.
"""

import logging
import sys
from dataclasses import asdict, dataclass, fields, replace

from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtWidgets import QApplication

from sillongui import theme

__all__ = ["Preferences", "current", "update", "reset", "hub", "store", "BLUR_AVAILABLE"]

logger = logging.getLogger(__name__)

# The blur is macOS's (NSVisualEffectView); elsewhere the window stays opaque.
BLUR_AVAILABLE = sys.platform == "darwin"


@dataclass(frozen=True)
class Preferences:
    zoom: int = 100  # text size, percent of the system's (`theme.ZOOMS`)
    density: str = "comfortable"  # or "compact" (`theme.DENSITIES`)
    translucent: bool = True  # blur behind the window, where the system has it
    opacity: int = 80  # percent, when translucent
    relative_dates: bool = False  # "3 h ago" in the run list
    restore_layout: bool = True  # reopen with the last window size, panes and tab

    @property
    def effective_opacity(self) -> float:
        """The window background's opacity as drawn: 1 unless the blur is on."""
        if self.translucent and BLUR_AVAILABLE and _blur_platform():
            return max(0.4, min(1.0, self.opacity / 100))
        return 1.0

    def normalized(self) -> "Preferences":
        zoom = min(theme.ZOOMS, key=lambda step: abs(step - self.zoom))
        density = self.density if self.density in theme.DENSITIES else "comfortable"
        return replace(self, zoom=zoom, density=density, opacity=max(40, min(100, self.opacity)))


def _blur_platform() -> bool:
    app = QApplication.instance()
    return app is not None and app.platformName() == "cocoa"


class _Hub(QObject):
    changed = Signal(object)  # the new Preferences


_hub = None
_current = None


def hub() -> _Hub:
    global _hub
    if _hub is None:
        _hub = _Hub()
    return _hub


def store() -> QSettings:
    """The GUI's settings file (an INI file, so tests can move it)."""
    return QSettings(QSettings.IniFormat, QSettings.UserScope, "sillon", "sillon-gui")


def current() -> Preferences:
    global _current
    if _current is None:
        _current = _load()
    return _current


def update(**changes) -> Preferences:
    """Changes some preferences: saved, applied to the app, announced."""
    global _current
    new = replace(current(), **changes).normalized()
    if new == _current:
        return new
    _current = new
    _save(new)
    app = QApplication.instance()
    if app is not None:
        theme.apply(app, new)
    hub().changed.emit(new)
    return new


def reset() -> Preferences:
    """Back to the defaults (the window layout is kept)."""
    return update(**asdict(Preferences()))


def _load() -> Preferences:
    settings = store()
    defaults = Preferences()
    values = {}
    for spec in fields(Preferences):
        raw = settings.value(f"display/{spec.name}", getattr(defaults, spec.name))
        try:
            values[spec.name] = _coerce(raw, type(getattr(defaults, spec.name)))
        except (TypeError, ValueError):
            logger.exception("Ignoring the unreadable setting display/%s=%r", spec.name, raw)
    return Preferences(**values).normalized()


def _save(preferences: Preferences) -> None:
    settings = store()
    for name, value in asdict(preferences).items():
        settings.setValue(f"display/{name}", value)
    settings.sync()


def _coerce(raw, kind):
    # INI files give back text: "true", "80".
    if kind is bool:
        return raw if isinstance(raw, bool) else str(raw).lower() in ("true", "1", "yes")
    return kind(raw)
