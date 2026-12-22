"""Lets ONCA draw its tab strip where Windows would draw a title bar.

The window keeps its native frame, so resizing, snapping, shadows and rounded
corners still come from Windows; only the caption area becomes client area.
"""

from __future__ import annotations

import ctypes
import os
from collections.abc import Callable
from ctypes import wintypes
from enum import Enum

from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QWidget

_WM_NCCALCSIZE = 0x0083
_WM_NCHITTEST = 0x0084
_WM_NCMOUSEMOVE = 0x00A0
_WM_NCLBUTTONDOWN = 0x00A1
_WM_NCLBUTTONUP = 0x00A2
_WM_NCLBUTTONDBLCLK = 0x00A3
_HTCLIENT, _HTCAPTION, _HTMAXBUTTON = 1, 2, 9
_HTTOP, _HTTOPLEFT, _HTTOPRIGHT = 12, 13, 14
_GWL_STYLE = -16
_WS_CAPTION = 0x00C00000
_SM_CYSIZEFRAME, _SM_CXPADDEDBORDER = 33, 92
_SWP_FRAME_ONLY = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020
_TOP_RESIZE_EDGE = 5

NativeResult = tuple[bool, int]


class FrameZone(Enum):
    CONTENT = "content"
    CAPTION = "caption"
    MAXIMIZE = "maximize"


def custom_frame_supported() -> bool:
    return os.name == "nt" and QGuiApplication.platformName() == "windows"


class WindowFrame:
    """Handles the native messages of one top-level window."""

    def __init__(
        self,
        window: QWidget,
        zone_at: Callable[[QPoint], FrameZone],
        on_maximize_hover: Callable[[], None],
        on_maximize_click: Callable[[], None],
    ) -> None:
        self._window = window
        self._zone_at = zone_at
        self._on_maximize_hover = on_maximize_hover
        self._on_maximize_click = on_maximize_click
        self._user32 = ctypes.WinDLL("user32")
        self._user32.DefWindowProcW.argtypes = (
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
        )
        self._user32.DefWindowProcW.restype = ctypes.c_ssize_t
        self._user32.SetWindowPos.argtypes = (
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        )
        self._user32.GetDpiForWindow.argtypes = (wintypes.HWND,)
        self._user32.IsZoomed.argtypes = (wintypes.HWND,)
        self._user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
        self._user32.ScreenToClient.argtypes = (
            wintypes.HWND, ctypes.POINTER(wintypes.POINT),
        )

    def refresh(self) -> None:
        """Make Windows recompute the frame after the window was created."""
        self._user32.SetWindowPos(
            int(self._window.winId()), None, 0, 0, 0, 0, _SWP_FRAME_ONLY
        )

    def handle(self, event_type: object, message: object) -> NativeResult | None:
        """Process a ``nativeEvent``; None leaves it to Qt."""
        if bytes(event_type) != b"windows_generic_MSG":
            return None
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == _WM_NCCALCSIZE and msg.wParam:
            return self._extend_client_area(msg)
        if msg.message == _WM_NCHITTEST:
            return self._hit_test(msg)
        if msg.wParam == _HTMAXBUTTON:
            return self._maximize_button(msg.message)
        return None

    def _extend_client_area(self, msg: wintypes.MSG) -> NativeResult | None:
        style = self._user32.GetWindowLongW(msg.hWnd, _GWL_STYLE)
        if style & _WS_CAPTION != _WS_CAPTION:
            return None  # full screen: there is no caption to replace
        rect = wintypes.RECT.from_address(msg.lParam)
        top = rect.top
        self._user32.DefWindowProcW(msg.hWnd, msg.message, msg.wParam, msg.lParam)
        if self._user32.IsZoomed(msg.hWnd):
            # A maximized window hangs over the screen by its frame thickness.
            dpi = self._user32.GetDpiForWindow(msg.hWnd)
            top += self._user32.GetSystemMetricsForDpi(_SM_CYSIZEFRAME, dpi)
            top += self._user32.GetSystemMetricsForDpi(_SM_CXPADDEDBORDER, dpi)
        rect.top = top
        return True, 0

    def _hit_test(self, msg: wintypes.MSG) -> NativeResult | None:
        native = self._user32.DefWindowProcW(msg.hWnd, msg.message, msg.wParam, msg.lParam)
        if native != _HTCLIENT:
            return True, native
        point = wintypes.POINT(
            ctypes.c_short(msg.lParam & 0xFFFF).value,
            ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value,
        )
        self._user32.ScreenToClient(msg.hWnd, ctypes.byref(point))
        ratio = self._window.devicePixelRatioF()
        local = QPoint(int(point.x / ratio), int(point.y / ratio))
        resizable = not (self._window.isMaximized() or self._window.isFullScreen())
        if resizable and local.y() < _TOP_RESIZE_EDGE:
            if local.x() < 2 * _TOP_RESIZE_EDGE:
                return True, _HTTOPLEFT
            if local.x() > self._window.width() - 2 * _TOP_RESIZE_EDGE:
                return True, _HTTOPRIGHT
            return True, _HTTOP
        zone = self._zone_at(local)
        if zone is FrameZone.CAPTION:
            return True, _HTCAPTION
        if zone is FrameZone.MAXIMIZE:
            # Windows 11 shows its snap layouts for this hit-test value.
            return True, _HTMAXBUTTON
        return None

    def _maximize_button(self, message: int) -> NativeResult | None:
        if message == _WM_NCMOUSEMOVE:
            self._on_maximize_hover()
            return None
        if message == _WM_NCLBUTTONUP:
            self._on_maximize_click()
            return True, 0
        if message in (_WM_NCLBUTTONDOWN, _WM_NCLBUTTONDBLCLK):
            return True, 0
        return None
