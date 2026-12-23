"""A short message over the page that disappears by itself."""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QLabel, QWidget

_MAX_WIDTH = 460
_BOTTOM_GAP = 34
_MAX_TEXT = 240


class Toast(QLabel):
    """Shows results and errors that have no place of their own in the shell."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.setObjectName("toast")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self._on_click: Callable[[], object] | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        window.installEventFilter(self)
        self.hide()

    def show_message(
        self, text: str, milliseconds: int = 5000, on_click: Callable[[], object] | None = None,
    ) -> None:
        clean = " ".join(text.split())
        if len(clean) > _MAX_TEXT:
            clean = clean[:_MAX_TEXT] + "…"
        self._on_click = on_click
        self.setText(clean)
        self.setAccessibleName(clean)
        self._place()
        self.show()
        self.raise_()
        self._timer.start(milliseconds)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self.hide()
        if self._on_click is not None:
            self._on_click()
        event.accept()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize and self.isVisible():
            self._place()
        return super().eventFilter(watched, event)

    def _place(self) -> None:
        area = self.parentWidget().rect()
        self.ensurePolished()
        margins = self.contentsMargins()
        text_width = self.fontMetrics().horizontalAdvance(self.text())
        width = min(text_width + margins.left() + margins.right() + 44, _MAX_WIDTH, area.width() - 40)
        height = self.heightForWidth(width)
        self.setGeometry(
            (area.width() - width) // 2, area.height() - height - _BOTTOM_GAP, width, height
        )
