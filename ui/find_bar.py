"""Compact keyboard-first Find in Page surface."""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal, QSize, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget

from ui.icons import shell_icon
from ui.theme import TEXT_SECONDARY, theme_tokens, _DEFAULT_CHROME_THEME


class _FindLineEdit(QLineEdit):
    step_requested = pyqtSignal(bool)  # backward
    close_requested = pyqtSignal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            backward = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self.step_requested.emit(backward)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape:
            self.close_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class AxiomFindBar(QWidget):
    find_requested = pyqtSignal(str, bool)
    closed = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("find-bar")
        self.setFixedHeight(42)
        self._theme_name = _DEFAULT_CHROME_THEME

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 4, 14, 4)
        layout.setSpacing(6)
        layout.addStretch(1)

        self._input = _FindLineEdit()
        self._input.setObjectName("find-input")
        self._input.setPlaceholderText("Find in page")
        self._input.setAccessibleName("Find in page")
        self._input.setFixedWidth(320)

        self._count = QLabel("0 / 0")
        self._count.setObjectName("find-count")
        self._count.setMinimumWidth(64)
        self._count.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._previous = self._button("up", "Previous match  (Shift+Enter)")
        self._next = self._button("down", "Next match  (Enter)")
        self._close = self._button("stop", "Close find bar  (Escape)")

        layout.addWidget(self._input)
        layout.addWidget(self._count)
        layout.addWidget(self._previous)
        layout.addWidget(self._next)
        layout.addWidget(self._close)

        self._input.textEdited.connect(
            lambda text: self.find_requested.emit(text, False)
        )
        self._input.step_requested.connect(self._request_step)
        self._input.close_requested.connect(self.close_find)
        self._previous.clicked.connect(lambda: self._request_step(True))
        self._next.clicked.connect(lambda: self._request_step(False))
        self._close.clicked.connect(self.close_find)
        self.hide()

    @staticmethod
    def _button(icon_name: str, tooltip: str) -> QPushButton:
        button = QPushButton()
        button.setObjectName("find-action")
        button.setFixedSize(30, 30)
        button.setIcon(shell_icon(icon_name, TEXT_SECONDARY))
        button.setIconSize(QSize(16, 16))
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip.split("  ", 1)[0])
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    def _request_step(self, backward: bool) -> None:
        self.find_requested.emit(self._input.text(), backward)

    def open_find(self, initial_text: str = "") -> None:
        self.show()
        if initial_text and initial_text != self._input.text():
            self._input.setText(initial_text)
            self.find_requested.emit(initial_text, False)
        self._input.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self._input.selectAll()

    def close_find(self) -> None:
        if self.isVisible():
            self.hide()
            self.closed.emit()

    def set_result(self, active: int, total: int) -> None:
        self._count.setText(f"{active} / {total}" if total else "No matches")
        self._count.setAccessibleName(
            f"Match {active} of {total}" if total else "No matches"
        )

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        color = theme_tokens(theme_name)["text_secondary"]
        for button, icon in (
            (self._previous, "up"), (self._next, "down"), (self._close, "stop")
        ):
            button.setIcon(shell_icon(icon, color))
