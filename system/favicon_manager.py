"""Asynchronous, privacy-preserving favicon retrieval for saved bookmarks.

ONCA asks the bookmarked site's own origin for ``/favicon.ico``.  Requests are
bounded, processed in a small queue, and normalised to compact PNGs before they
are persisted by :class:`BookmarksManager`.  No third-party favicon proxy sees
the user's bookmark list.
"""

from __future__ import annotations

import base64
from collections import deque
from urllib.parse import urlsplit, urlunsplit

from PyQt6.QtCore import (
    QByteArray, QBuffer, QIODeviceBase, QObject, QSize, Qt, QUrl, pyqtSignal,
)
from PyQt6.QtGui import QImage
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest


_MAX_DOWNLOAD_BYTES = 512 * 1024
_ICON_SIZE = 32
_MAX_CONCURRENT = 4


def favicon_url_for_page(page_url: str) -> str:
    """Return the site's same-origin conventional favicon URL, or ``""``."""
    try:
        parts = urlsplit(page_url.strip())
    except (AttributeError, TypeError, ValueError):
        return ""
    if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
        return ""
    host = parts.hostname
    netloc = f"[{host}]" if ":" in host else host
    try:
        if parts.port is not None:
            netloc += f":{parts.port}"
    except ValueError:
        return ""
    return urlunsplit((parts.scheme.lower(), netloc, "/favicon.ico", "", ""))


def normalise_favicon(data: bytes) -> str:
    """Decode an arbitrary Qt-supported icon and return a 32 px PNG as base64."""
    if not data or len(data) > _MAX_DOWNLOAD_BYTES:
        return ""
    image = QImage.fromData(QByteArray(data))
    if image.isNull():
        return ""
    image = image.scaled(
        QSize(_ICON_SIZE, _ICON_SIZE),
        aspectRatioMode=Qt.AspectRatioMode.KeepAspectRatio,
        transformMode=Qt.TransformationMode.SmoothTransformation,
    )
    buffer = QBuffer()
    if not buffer.open(QIODeviceBase.OpenModeFlag.WriteOnly):
        return ""
    if not image.save(buffer, "PNG"):
        return ""
    return base64.b64encode(bytes(buffer.data())).decode("ascii")


class FaviconManager(QObject):
    """Fetch missing bookmark icons without blocking the browser UI."""

    favicon_ready = pyqtSignal(str, str)  # original page URL, base64 PNG
    batch_finished = pyqtSignal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._network = QNetworkAccessManager(self)
        self._queue: deque[tuple[str, str]] = deque()
        self._queued_pages: set[str] = set()
        self._attempted_pages: set[str] = set()
        self._inflight: dict[QNetworkReply, str] = {}

    def request_missing(self, page_urls: list[str]) -> None:
        added = False
        for page_url in page_urls:
            icon_url = favicon_url_for_page(page_url)
            if not icon_url or page_url in self._queued_pages or page_url in self._attempted_pages:
                continue
            self._queue.append((page_url, icon_url))
            self._queued_pages.add(page_url)
            added = True
        if added:
            self._pump()

    def _pump(self) -> None:
        while self._queue and len(self._inflight) < _MAX_CONCURRENT:
            page_url, icon_url = self._queue.popleft()
            self._queued_pages.discard(page_url)
            self._attempted_pages.add(page_url)

            request = QNetworkRequest(QUrl(icon_url))
            request.setTransferTimeout(6000)
            request.setAttribute(
                QNetworkRequest.Attribute.RedirectPolicyAttribute,
                QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
            )
            request.setRawHeader(b"Accept", b"image/avif,image/webp,image/png,image/svg+xml,image/*;q=0.8")
            request.setRawHeader(b"User-Agent", b"ONCA Browser favicon fetcher")
            reply = self._network.get(request)
            self._inflight[reply] = page_url
            reply.downloadProgress.connect(
                lambda received, _total, active=reply: self._abort_oversize(active, received)
            )
            reply.finished.connect(lambda active=reply: self._finish(active))

        if not self._queue and not self._inflight:
            self.batch_finished.emit()

    @staticmethod
    def _abort_oversize(reply: QNetworkReply, received: int) -> None:
        if received > _MAX_DOWNLOAD_BYTES:
            reply.abort()

    def _finish(self, reply: QNetworkReply) -> None:
        page_url = self._inflight.pop(reply, "")
        if (
            page_url
            and reply.error() == QNetworkReply.NetworkError.NoError
            and reply.bytesAvailable() <= _MAX_DOWNLOAD_BYTES
        ):
            favicon_b64 = normalise_favicon(bytes(reply.readAll()))
            if favicon_b64:
                self.favicon_ready.emit(page_url, favicon_b64)
        reply.deleteLater()
        self._pump()
