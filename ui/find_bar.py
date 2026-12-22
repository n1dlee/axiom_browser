"""Compact keyboard-first Find in Page surface."""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QWidget

from ui.controls import IconButton, retint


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


def _find_button(icon: str, label: str, shortcut: str) -> IconButton:
    return IconButton(
        icon, label, shortcut, object_name="find-action", size=QSize(30, 30), icon_size=16
    )


class AxiomFindBar(QWidget):
    find_requested = pyqtSignal(str, bool)
    closed = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("find-bar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedHeight(46)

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

        self._previous = _find_button("up", "Previous match", "Shift+Enter")
        self._next = _find_button("down", "Next match", "Enter")
        self._close = _find_button("stop", "Close find bar", "Escape")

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
        retint(self, theme_name)
