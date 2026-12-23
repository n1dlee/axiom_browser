"""Answers what web pages ask the browser for: devices, location, notifications."""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QObject, Qt, QTimer
from PyQt6.QtWebEngineCore import (
    QWebEngineDesktopMediaRequest, QWebEngineNotification, QWebEnginePermission, QWebEngineProfile,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QInputDialog, QMessageBox, QWidget

_FOCUS_DELAY_MS = 120
_Type = QWebEnginePermission.PermissionType
_REQUESTS = {
    _Type.Geolocation: "know your location",
    _Type.Notifications: "show notifications",
    _Type.MediaAudioCapture: "use your microphone",
    _Type.MediaVideoCapture: "use your camera",
    _Type.MediaAudioVideoCapture: "use your camera and microphone",
    _Type.DesktopVideoCapture: "see your screen",
    _Type.DesktopAudioVideoCapture: "see your screen and hear its sound",
    _Type.ClipboardReadWrite: "see text and images you copy",
    _Type.LocalFontsAccess: "see the fonts installed on this computer",
}


class PageRequests(QObject):
    def __init__(
        self, profile: QWebEngineProfile, notify: Callable[..., None], window: QWidget,
    ) -> None:
        super().__init__(window)
        self._window = window
        self._notify = notify
        profile.setNotificationPresenter(self._present_notification)

    def attach(self, view: QWebEngineView) -> None:
        page = view.page()
        page.permissionRequested.connect(lambda request: self._on_permission(view, request))
        page.desktopMediaRequested.connect(self._on_screen_share)

    def _on_permission(self, page: QWidget, request: QWebEnginePermission) -> None:
        # Qt frees the request after this call, while the answer comes later.
        permission = QWebEnginePermission(request)
        kind = permission.permissionType()
        if kind == _Type.MouseLock:
            # Games need it, and Escape always releases the pointer.
            permission.grant()
            return
        if kind not in _REQUESTS:
            permission.deny()
            return
        site = permission.origin().host() or permission.origin().toString()
        box = QMessageBox(
            QMessageBox.Icon.Question, "Site permission", f"{site} wants to {_REQUESTS[kind]}.",
            QMessageBox.StandardButton.NoButton, self._window,
        )
        box.setInformativeText("ONCA remembers your answer until it is closed.")
        allow = box.addButton("Allow", QMessageBox.ButtonRole.AcceptRole)
        block = box.addButton("Block", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(block)
        box.setEscapeButton(block)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        def answer(_result: int) -> None:
            if box.clickedButton() is not allow:
                permission.deny()
                return
            # Reading the clipboard fails unless the page has the focus again.
            page.setFocus()
            QTimer.singleShot(_FOCUS_DELAY_MS, permission.grant)

        box.finished.connect(answer)
        # Not exec(): the other tabs keep working while the question is open.
        box.open()

    def _on_screen_share(self, request: QWebEngineDesktopMediaRequest) -> None:
        sources = []
        for model, select, kind in (
            (request.screensModel(), request.selectScreen, "Screen"),
            (request.windowsModel(), request.selectWindow, "Window"),
        ):
            for row in range(model.rowCount()):
                index = model.index(row, 0)
                name = f"{len(sources) + 1}. {kind}: {index.data() or 'untitled'}"
                sources.append((name, select, index))
        names = [name for name, _select, _index in sources]
        chosen, accepted = QInputDialog.getItem(
            self._window, "Share your screen", "The site will see:", names, 0, False,
        )
        if not accepted or chosen not in names:
            request.cancel()
            return
        _name, select, index = sources[names.index(chosen)]
        select(index)

    def _present_notification(self, notification: QWebEngineNotification) -> None:
        notification.show()
        parts = (notification.origin().host(), notification.title(), notification.message())
        self._notify(
            " · ".join(part for part in parts if part), 8000, on_click=notification.click,
        )
