"""Native window chrome integration kept behind a platform-safe boundary."""

from __future__ import annotations

import logging
import os

_log = logging.getLogger(__name__)


def _colorref(hex_color: str) -> int:
    value = hex_color.lstrip("#")
    if len(value) != 6:
        raise ValueError(f"Expected #RRGGBB, got {hex_color!r}")
    red, green, blue = (int(value[i:i + 2], 16) for i in (0, 2, 4))
    return red | (green << 8) | (blue << 16)


def apply_native_window_chrome(
    window: object,
    *,
    caption: str = "#11141B",
    border: str = "#293142",
    text: str = "#F2F5FA",
    dark: bool = True,
) -> bool:
    """Apply Windows 11 DWM caption colors; return False when unavailable."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        hwnd = int(window.winId())  # type: ignore[attr-defined]
        dwm = ctypes.windll.dwmapi

        def set_int(attribute: int, value: int) -> None:
            native = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(native), ctypes.sizeof(native)
            )

        # Attribute 20 is current; 19 supports older Windows 10 builds.
        try:
            set_int(20, int(dark))
        except OSError:
            set_int(19, int(dark))

        for attribute, value in (
            (34, _colorref(border)),
            (35, _colorref(caption)),
            (36, _colorref(text)),
        ):
            set_int(attribute, value)
        return True
    except (AttributeError, OSError, TypeError, ValueError) as exc:
        _log.debug("Native window chrome is unavailable: %s", exc)
        return False
