"""The "Continue browsing" and "Customize" panels of the new tab page."""

from __future__ import annotations

import time
from dataclasses import dataclass

from PyQt6.QtCore import QSize, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ui.controls import (
    CheckBox, ClickableFrame, ElidedLabel, IconButton, IconLabel, ShellMenu, Swatch,
    TextIconButton,
)
from ui.theme import FEATURED_THEMES


@dataclass(frozen=True)
class RecentPage:
    """A visited page offered under "Continue browsing"."""

    url: str
    title: str
    domain: str
    visited_at: float
    icon: QIcon


def time_ago(moment: float, now: float) -> str:
    minutes = max(0, int((now - moment) // 60))
    if minutes < 1:
        return "Just now"
    if minutes < 60:
        return f"{minutes} min ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} hr ago"
    days = hours // 24
    return "Yesterday" if days == 1 else f"{days} days ago"


class _RecentRow(ClickableFrame):
    def __init__(self, page: RecentPage, theme_name: str) -> None:
        super().__init__(page.title)
        self.setObjectName("recent-row")
        self.setAccessibleDescription(page.url)
        self.setToolTip(page.url)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 9, 6, 9)
        layout.setSpacing(13)
        if page.icon.isNull():
            layout.addWidget(IconLabel("globe", 21, "accent", theme_name))
        else:
            icon = QLabel()
            icon.setPixmap(page.icon.pixmap(QSize(21, 21), self.devicePixelRatioF()))
            icon.setFixedSize(21, 21)
            layout.addWidget(icon)
        text = QVBoxLayout()
        text.setSpacing(3)
        text.addWidget(ElidedLabel(page.title, "recent-name"))
        text.addWidget(ElidedLabel(page.domain, "recent-domain"))
        layout.addLayout(text, 1)
        when = QLabel(time_ago(page.visited_at, time.time()))
        when.setObjectName("recent-time")
        layout.addWidget(when)


class RecentPanel(QFrame):
    page_requested = pyqtSignal(str)
    history_requested = pyqtSignal()
    hide_requested = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("recent-panel")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(15, 13, 15, 11)
        self._layout.setSpacing(0)
        heading = QHBoxLayout()
        heading.setContentsMargins(6, 0, 0, 7)
        heading.setSpacing(11)
        title = QLabel("Continue browsing")
        title.setObjectName("recent-heading")
        self._more = IconButton(
            "more", "Continue browsing options", size=QSize(28, 26), role="accent"
        )
        self._more.clicked.connect(self._show_options)
        heading.addWidget(IconLabel("history", 20, "accent"))
        heading.addWidget(title, 1)
        heading.addWidget(self._more)
        self._layout.addLayout(heading)
        self._rows: list[QWidget] = []

    def set_pages(self, pages: list[RecentPage], theme_name: str) -> None:
        for row in self._rows:
            self._layout.removeWidget(row)
            row.hide()
            row.deleteLater()
        self._rows = []
        for page in pages:
            if self._rows:
                line = QFrame()
                line.setObjectName("card-divider")
                line.setFixedHeight(1)
                self._append(line)
            row = _RecentRow(page, theme_name)
            row.activated.connect(lambda url=page.url: self.page_requested.emit(url))
            self._append(row)

    def _append(self, widget: QWidget) -> None:
        self._layout.addWidget(widget)
        self._rows.append(widget)

    def _show_options(self) -> None:
        menu = ShellMenu(self)
        menu.addAction("Open history").triggered.connect(
            lambda _checked=False: self.history_requested.emit()
        )
        menu.addAction("Hide recent pages").triggered.connect(
            lambda _checked=False: self.hide_requested.emit()
        )
        menu.open_below(self._more)


class CustomizePanel(QFrame):
    theme_chosen = pyqtSignal(str)
    recent_toggled = pyqtSignal(bool)
    background_requested = pyqtSignal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("customize-panel")
        self.setFixedWidth(270)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        title = QLabel("Customize this page")
        title.setObjectName("recent-heading")
        accent = QLabel("Accent color")
        accent.setObjectName("quick-name")
        layout.addWidget(title)
        layout.addWidget(accent)
        row = QHBoxLayout()
        row.setSpacing(9)
        self._swatches = {name: Swatch(name) for name in FEATURED_THEMES}
        for name, swatch in self._swatches.items():
            swatch.clicked.connect(lambda _checked=False, n=name: self.theme_chosen.emit(n))
            row.addWidget(swatch)
        row.addStretch(1)
        layout.addLayout(row)
        self._recent = CheckBox("Show recently visited pages")
        self._recent.toggled.connect(self.recent_toggled)
        layout.addWidget(self._recent)
        more = TextIconButton("image", "Background and more themes")
        more.clicked.connect(self.background_requested)
        layout.addWidget(more)
        self.hide()

    def show_state(self, theme_name: str, show_recent: bool) -> None:
        for name, swatch in self._swatches.items():
            swatch.set_selected(name == theme_name)
        self._recent.blockSignals(True)
        self._recent.setChecked(show_recent)
        self._recent.blockSignals(False)
