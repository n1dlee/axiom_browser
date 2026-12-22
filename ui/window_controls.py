"""Minimize, maximize and close buttons drawn inside the tab strip."""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import QHBoxLayout, QWidget

from ui.controls import IconButton, repolish

_BUTTON = QSize(41, 34)


class WindowControls(QWidget):
    minimize_requested = pyqtSignal()
    maximize_requested = pyqtSignal()
    close_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        self._minimize = self._button("minimize", "Minimize")
        self._maximize = self._button("maximize", "Maximize")
        self._close = self._button("stop", "Close")
        self._close.setProperty("close", "true")
        for button in (self._minimize, self._maximize, self._close):
            layout.addWidget(button)
        self._minimize.clicked.connect(self.minimize_requested)
        self._maximize.clicked.connect(self.maximize_requested)
        self._close.clicked.connect(self.close_requested)
        # Windows owns the mouse over the maximize button (snap layouts), so Qt
        # never reports that the pointer left it.
        self._hover_timer = QTimer(self)
        self._hover_timer.setInterval(80)
        self._hover_timer.timeout.connect(self._check_hover)

    @staticmethod
    def _button(icon: str, label: str) -> IconButton:
        button = IconButton(
            icon, label, object_name="window-btn", size=_BUTTON, icon_size=14, role="text_muted"
        )
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return button

    def set_maximized(self, maximized: bool) -> None:
        self._maximize.set_icon("restore" if maximized else "maximize")
        self._maximize.set_label("Restore" if maximized else "Maximize")

    def is_maximize_at(self, global_pos: QPoint) -> bool:
        button = self._maximize
        return button.isVisible() and button.rect().contains(button.mapFromGlobal(global_pos))

    def show_maximize_hover(self) -> None:
        if not self._hover_timer.isActive():
            self._set_hover(True)
            self._hover_timer.start()

    def _check_hover(self) -> None:
        if not self.is_maximize_at(QCursor.pos()):
            self._hover_timer.stop()
            self._set_hover(False)

    def _set_hover(self, hover: bool) -> None:
        self._maximize.setProperty("hover", "true" if hover else "false")
        repolish(self._maximize)
