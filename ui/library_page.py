"""Shared layout of the History, Downloads, Bookmarks and Extensions pages."""

from __future__ import annotations

import base64
import binascii
from collections.abc import Iterable

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from ui.controls import IconLabel, SearchField, retint
from ui.rows import Card
from ui.theme import _DEFAULT_CHROME_THEME

_CONTENT_WIDTH = 1140
_LEADING = 22


def favicon_pixmap(favicon_b64: str) -> QPixmap:
    """Decode a stored site icon; an unusable value gives a null pixmap."""
    pixmap = QPixmap()
    try:
        pixmap.loadFromData(base64.b64decode(favicon_b64, validate=True))
    except (binascii.Error, ValueError):
        return QPixmap()
    return pixmap


def leading_icon(name: str, theme_name: str, favicon_b64: str = "", role: str = "accent") -> QWidget:
    """A site's icon, or a shell icon when the site has none."""
    pixmap = favicon_pixmap(favicon_b64) if favicon_b64 else QPixmap()
    if pixmap.isNull():
        return IconLabel(name, _LEADING, role, theme_name)
    label = QLabel()
    label.setFixedSize(_LEADING, _LEADING)
    label.setScaledContents(True)
    label.setPixmap(pixmap)
    return label


class LibraryPage(QWidget):
    """A titled page holding cards of rows."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._theme_name = _DEFAULT_CHROME_THEME

        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("page-body")
        centre = QHBoxLayout(body)
        centre.setContentsMargins(32, 40, 32, 40)
        content = QWidget()
        content.setMaximumWidth(_CONTENT_WIDTH)
        centre.addStretch(1)
        centre.addWidget(content, 1000)
        centre.addStretch(1)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        heading = QLabel(title)
        heading.setObjectName("page-title")
        self._header = QHBoxLayout()
        self._header.setSpacing(10)
        self._header.addWidget(heading)
        self._header.addStretch(1)
        layout.addLayout(self._header)
        self._intro = QVBoxLayout()
        layout.addLayout(self._intro)
        layout.addSpacing(24)
        self._list = QVBoxLayout()
        self._list.setSpacing(0)
        layout.addLayout(self._list)
        layout.addStretch(1)
        scroll.setWidget(body)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)

    def add_search(self, placeholder: str) -> SearchField:
        field = SearchField(placeholder)
        field.setFixedWidth(260)
        self._header.addWidget(field)
        return field

    def add_header_widget(self, widget: QWidget) -> None:
        self._header.addWidget(widget)

    def add_intro(self, text: str) -> None:
        label = QLabel(text)
        label.setObjectName("page-subtitle")
        label.setWordWrap(True)
        self._intro.addSpacing(8)
        self._intro.addWidget(label)

    def show_groups(self, groups: Iterable[tuple[str, list[QWidget]]], empty: str) -> None:
        """Replace the list; each group is a heading and its rows."""
        while self._list.count():
            item = self._list.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        filled = [(heading, rows) for heading, rows in groups if rows]
        if not filled:
            label = QLabel(empty)
            label.setObjectName("empty-state")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            card = Card()
            card.add_row(label)
            self._list.addWidget(card)
            return
        for heading, rows in filled:
            if self._list.count():
                self._list.addSpacing(25)
            if heading:
                label = QLabel(heading)
                label.setObjectName("section-heading")
                self._list.addWidget(label)
                self._list.addSpacing(10)
            card = Card()
            for row in rows:
                card.add_row(row)
            self._list.addWidget(card)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        retint(self, theme_name)
