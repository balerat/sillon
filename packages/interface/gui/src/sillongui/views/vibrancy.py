"""The macOS window blur: an `NSVisualEffectView` behind a Qt window.

Qt has no API for it, and PyObjC is not a dependency, so this talks to the
Objective-C runtime through ctypes, for four calls: make the effect view,
size it with the window, put it under Qt's content view, show or hide it. The
Qt window is translucent (`WA_TranslucentBackground`, set before it is first
shown); how much of the blur shows is the alpha of the style sheet's
backgrounds (`theme.stylesheet(opacity=...)`).

`attach(window)` returns a `Blur`, or None where there is no such thing (not
macOS, or Qt not on Cocoa, as under the offscreen platform in tests).
"""

import ctypes
import ctypes.util
import logging
import sys

from PySide6.QtGui import QGuiApplication

__all__ = ["attach", "Blur"]

logger = logging.getLogger(__name__)

_NS_WINDOW_BELOW = -1
_WIDTH_SIZABLE, _HEIGHT_SIZABLE = 2, 16
_BEHIND_WINDOW = 0  # NSVisualEffectBlendingModeBehindWindow
_UNDER_WINDOW_BACKGROUND = 21  # NSVisualEffectMaterialUnderWindowBackground
_STATE_ACTIVE = 1  # blurred even while the window is in the background


class _Rect(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double),
                ("width", ctypes.c_double), ("height", ctypes.c_double)]


class _Runtime:
    def __init__(self):
        self.objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        ctypes.cdll.LoadLibrary("/System/Library/Frameworks/AppKit.framework/AppKit")
        self.objc.objc_getClass.restype = ctypes.c_void_p
        self.objc.objc_getClass.argtypes = [ctypes.c_char_p]
        self.objc.sel_registerName.restype = ctypes.c_void_p
        self.objc.sel_registerName.argtypes = [ctypes.c_char_p]

    def cls(self, name: str):
        return self.objc.objc_getClass(name.encode())

    def send(self, receiver, selector: str, *args, restype=ctypes.c_void_p, argtypes=()):
        """`[receiver selector:args...]`, typed: objc_msgSend has no signature of its own."""
        function = ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes)(
            ctypes.cast(self.objc.objc_msgSend, ctypes.c_void_p).value
        )
        return function(receiver, self.objc.sel_registerName(selector.encode()), *args)


_runtime = None


class Blur:
    """The effect view of one window."""

    def __init__(self, runtime, effect_view):
        self._rt = runtime
        self._view = effect_view

    def set_visible(self, visible: bool) -> None:
        self._rt.send(self._view, "setHidden:", not visible, restype=None,
                      argtypes=(ctypes.c_bool,))


def attach(window):
    """Puts the blur under `window` (a QWidget whose WA_TranslucentBackground
    is set). None where the platform has no blur; raises if AppKit refuses."""
    global _runtime
    if sys.platform != "darwin" or QGuiApplication.platformName() != "cocoa":
        return None
    if _runtime is None:
        _runtime = _Runtime()
    rt = _runtime

    content = ctypes.c_void_p(int(window.winId()))  # Qt's NSView
    ns_window = rt.send(content, "window")
    frame_view = rt.send(content, "superview")
    if not ns_window or not frame_view:
        raise RuntimeError("the window has no NSWindow yet")
    bounds = rt.send(frame_view, "bounds", restype=_Rect)

    effect = rt.send(rt.send(rt.cls("NSVisualEffectView"), "alloc"), "initWithFrame:", bounds,
                     argtypes=(_Rect,))
    if not effect:
        raise RuntimeError("AppKit did not make an NSVisualEffectView")
    void, long_ = None, ctypes.c_long
    rt.send(effect, "setAutoresizingMask:", _WIDTH_SIZABLE | _HEIGHT_SIZABLE,
            restype=void, argtypes=(ctypes.c_ulong,))
    rt.send(effect, "setBlendingMode:", _BEHIND_WINDOW, restype=void, argtypes=(long_,))
    rt.send(effect, "setMaterial:", _UNDER_WINDOW_BACKGROUND, restype=void, argtypes=(long_,))
    rt.send(effect, "setState:", _STATE_ACTIVE, restype=void, argtypes=(long_,))
    # Beside Qt's view, below it: a subview of Qt's view would paint over the app.
    rt.send(frame_view, "addSubview:positioned:relativeTo:", effect, _NS_WINDOW_BELOW, content,
            restype=void, argtypes=(ctypes.c_void_p, long_, ctypes.c_void_p))
    rt.send(effect, "release", restype=void)  # the frame view keeps it
    rt.send(ns_window, "setOpaque:", False, restype=void, argtypes=(ctypes.c_bool,))
    clear = rt.send(rt.cls("NSColor"), "clearColor")
    rt.send(ns_window, "setBackgroundColor:", clear, restype=void, argtypes=(ctypes.c_void_p,))
    return Blur(rt, effect)
