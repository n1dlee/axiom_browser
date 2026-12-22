"""Download shelf at the bottom of the browser.

Appears when a download starts, follows its progress and offers to open the
finished file or its folder.
"""

import os
import time

from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from system.file_opener import open_file, show_in_folder
from ui.controls import ElidedLabel, IconButton, TextIconButton, repolish, retint
from ui.theme import _DEFAULT_CHROME_THEME

_BAR_HEIGHT = 70


def format_bytes(size: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.0f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


class _DownloadItem(QWidget):
    """A single download card inside the shelf."""

    remove_me = pyqtSignal(object)   # emits self

    _DownloadState = QWebEngineDownloadRequest.DownloadState

    def __init__(self, download: QWebEngineDownloadRequest, parent=None):
        super().__init__(parent)
        self.setObjectName("dl-item")
        self.setFixedSize(250, 56)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._dl = download
        self._save_path = os.path.join(
            download.downloadDirectory(), download.downloadFileName()
        )
        self._last_bytes: int = 0
        self._last_time: float = time.monotonic()
        self._speed: float = 0.0

        self._build()
        self._connect()

        # Speed-smoothing timer — recalculate every 800 ms
        self._speed_timer = QTimer(self)
        self._speed_timer.setInterval(800)
        self._speed_timer.timeout.connect(self._recalc_speed)
        self._speed_timer.start()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 6, 6, 6)
        root.setSpacing(3)

        # Row 1: filename + × dismiss
        top = QHBoxLayout()
        top.setSpacing(4)

        self._name_lbl = ElidedLabel(self._dl.downloadFileName(), "dl-filename")
        self._name_lbl.setToolTip(self._dl.downloadFileName())
        top.addWidget(self._name_lbl, 1)

        self._close_btn = IconButton(
            "stop", "Cancel download", object_name="tab-close", size=QSize(20, 20), icon_size=12
        )
        self._close_btn.clicked.connect(self._on_close)
        top.addWidget(self._close_btn)

        root.addLayout(top)

        # Row 2: progress bar (hidden once done)
        self._progress = QProgressBar()
        self._progress.setObjectName("dl-progress")
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setTextVisible(False)
        root.addWidget(self._progress)

        # Row 3: status + action buttons
        bot = QHBoxLayout()
        bot.setSpacing(0)
        bot.setContentsMargins(0, 0, 0, 0)

        self._status_lbl = QLabel("Starting…")
        self._status_lbl.setObjectName("dl-status")
        bot.addWidget(self._status_lbl, 1)

        # Action buttons (hidden until finished)
        self._open_btn = QPushButton("Open")
        self._open_btn.setObjectName("dl-action-btn")
        self._open_btn.hide()
        self._open_btn.clicked.connect(lambda: open_file(self._save_path))

        self._folder_btn = QPushButton("Folder")
        self._folder_btn.setObjectName("dl-action-btn")
        self._folder_btn.hide()
        self._folder_btn.clicked.connect(lambda: show_in_folder(self._save_path))

        bot.addWidget(self._open_btn)
        bot.addWidget(self._folder_btn)
        root.addLayout(bot)

    def _connect(self) -> None:
        self._dl.receivedBytesChanged.connect(self._on_progress)
        self._dl.totalBytesChanged.connect(self._on_progress)
        self._dl.isFinishedChanged.connect(self._on_finished)

    def _on_progress(self) -> None:
        received = self._dl.receivedBytes()
        total    = self._dl.totalBytes()

        if total > 0:
            pct = int(received * 100 / total)
            self._progress.setRange(0, 100)
            self._progress.setValue(pct)
        else:
            # Unknown size — use busy indicator
            self._progress.setRange(0, 0)

        # Update status text
        if self._speed > 0:
            speed_str = f"{format_bytes(self._speed)}/s  ·  "
        else:
            speed_str = ""

        if total > 0:
            self._status_lbl.setText(
                f"{speed_str}{format_bytes(received)} / {format_bytes(total)}"
            )
        else:
            self._status_lbl.setText(f"{speed_str}{format_bytes(received)}")

    def _recalc_speed(self) -> None:
        now = time.monotonic()
        received = self._dl.receivedBytes()
        dt = now - self._last_time
        if dt > 0 and received > self._last_bytes:
            raw_speed = (received - self._last_bytes) / dt
            # Exponential smoothing
            self._speed = self._speed * 0.4 + raw_speed * 0.6
        self._last_bytes = received
        self._last_time  = now
        self._on_progress()

    def _on_finished(self) -> None:
        self._speed_timer.stop()
        self._progress.setRange(0, 100)

        state = self._dl.state()
        if state == self._DownloadState.DownloadCompleted:
            self._progress.setValue(100)
            self._set_outcome("dl-done", f"Done  ·  {format_bytes(self._dl.receivedBytes())}")
            self._open_btn.show()
            self._folder_btn.show()

            # Auto-dismiss after 8 seconds if user hasn't interacted
            QTimer.singleShot(8_000, self._auto_dismiss)

        elif state == self._DownloadState.DownloadCancelled:
            self._progress.setValue(0)
            self._set_outcome("dl-fail", "Cancelled")
            QTimer.singleShot(3_000, self._auto_dismiss)

        else:  # DownloadInterrupted
            self._progress.setValue(0)
            self._set_outcome("dl-fail", "Failed")

    def _set_outcome(self, object_name: str, text: str) -> None:
        self._status_lbl.setObjectName(object_name)
        self._status_lbl.setText(text)
        repolish(self._status_lbl)
        self._close_btn.set_label("Dismiss")

    def is_running(self) -> bool:
        return self._dl.state() == self._DownloadState.DownloadInProgress

    def _on_close(self) -> None:
        if self.is_running():
            self._dl.cancel()
        self.remove_me.emit(self)

    def _auto_dismiss(self) -> None:
        """Remove completed/cancelled items silently after delay."""
        self.remove_me.emit(self)


class AxiomDownloadBar(QWidget):
    """Horizontal shelf of downloads that hides once it is empty."""

    open_downloads_page = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("download-bar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(_BAR_HEIGHT)
        self._theme_name = _DEFAULT_CHROME_THEME
        self._items: list[_DownloadItem] = []
        self._setup_ui()
        self.hide()

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        retint(self, theme_name)

    def _setup_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 0, 12, 0)
        outer.setSpacing(10)
        show_all = TextIconButton("download", "All downloads")
        show_all.clicked.connect(self.open_downloads_page)

        self._scroll = QScrollArea()
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setWidgetResizable(True)
        container = QWidget()
        container.setObjectName("page-body")
        self._item_layout = QHBoxLayout(container)
        self._item_layout.setContentsMargins(0, 0, 0, 0)
        self._item_layout.setSpacing(8)
        self._item_layout.addStretch(1)
        self._scroll.setWidget(container)

        hide_button = IconButton("stop", "Hide downloads")
        hide_button.clicked.connect(self._hide_shelf)
        outer.addWidget(show_all)
        outer.addWidget(self._scroll, 1)
        outer.addWidget(hide_button)

    def add_download(self, download: QWebEngineDownloadRequest) -> None:
        """Register a new download and show the shelf."""
        item = _DownloadItem(download)
        retint(item, self._theme_name)
        item.remove_me.connect(self._remove_item)
        self._item_layout.insertWidget(self._item_layout.count() - 1, item)
        self._items.append(item)
        # The scroll range grows only after the layout has been applied.
        QTimer.singleShot(50, self._scroll_to_newest)
        self.show()

    def _scroll_to_newest(self) -> None:
        bar = self._scroll.horizontalScrollBar()
        bar.setValue(bar.maximum())

    def _remove_item(self, item: _DownloadItem) -> None:
        if item in self._items:
            self._items.remove(item)
            self._item_layout.removeWidget(item)
            item.deleteLater()
        if not self._items:
            self.hide()

    def _hide_shelf(self) -> None:
        """Hide the shelf; running downloads continue in the background."""
        for item in list(self._items):
            if not item.is_running():
                self._remove_item(item)
        self.hide()
