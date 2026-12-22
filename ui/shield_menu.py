"""Popup behind the toolbar shield: ad blocking state and its switch."""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget, QWidgetAction

from core.adblock import AdBlockInterceptor
from ui.controls import ShellMenu, ToggleSwitch


class ShieldMenu(ShellMenu):
    adblock_toggled = pyqtSignal(bool)
    settings_requested = pyqtSignal()

    def __init__(self, interceptor: AdBlockInterceptor, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._interceptor = interceptor
        self.setAccessibleName("Privacy shield")
        self.setMinimumWidth(290)

        content = QWidget()
        content.setObjectName("menu-header")
        row = QHBoxLayout(content)
        row.setContentsMargins(11, 10, 11, 10)
        row.setSpacing(18)
        copy = QVBoxLayout()
        copy.setSpacing(4)
        title = QLabel("Block ads and trackers")
        title.setObjectName("menu-title")
        self._count = QLabel()
        self._count.setObjectName("menu-text")
        copy.addWidget(title)
        copy.addWidget(self._count)
        row.addLayout(copy, 1)
        self._switch = ToggleSwitch("Block ads and trackers")
        row.addWidget(self._switch)

        action = QWidgetAction(self)
        action.setDefaultWidget(content)
        self.addAction(action)
        self.addSeparator()
        self.addAction("Privacy settings").triggered.connect(
            lambda _checked=False: self.settings_requested.emit()
        )
        self._switch.toggled.connect(self.adblock_toggled)
        self.aboutToShow.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        self._switch.set_checked_silently(self._interceptor.enabled)
        count = self._interceptor.blocked_count
        noun = "request" if count == 1 else "requests"
        self._count.setText(f"{count:,} {noun} blocked in this session")
