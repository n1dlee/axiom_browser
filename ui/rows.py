"""Rows and cards that lists and settings are built from."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ui.controls import ClickableFrame, ElidedLabel, IconLabel, repolish


def _fill_row(
    row: QFrame, leading: QWidget | None, title: QLabel, description: QLabel | None
) -> tuple[QHBoxLayout, QVBoxLayout]:
    layout = QHBoxLayout(row)
    layout.setContentsMargins(18, 13, 18, 13)
    layout.setSpacing(16)
    if leading is not None:
        layout.addWidget(leading)
    text = QVBoxLayout()
    text.setSpacing(4)
    text.addWidget(title)
    if description is not None:
        text.addWidget(description)
    layout.addLayout(text, 1)
    layout.addStrut(39)
    return layout, text


class SettingRow(QFrame):
    """Icon, name and description with a control on the right."""

    def __init__(self, icon: str, title: str, description: str = "") -> None:
        super().__init__()
        self.setObjectName("row")
        self.title = title
        self._name = QLabel(title)
        self._name.setObjectName("row-title")
        self._description = QLabel(description)
        self._description.setObjectName("row-desc")
        self._description.setTextFormat(Qt.TextFormat.PlainText)
        self._description.setWordWrap(True)
        self._layout, self._text = _fill_row(
            self, IconLabel(icon, 20), self._name, self._description
        )
        if not description:
            self._description.hide()

    def description(self) -> str:
        return self._description.text()

    def set_title(self, title: str) -> None:
        self._name.setText(title)

    def set_description(self, text: str, tone: str = "") -> None:
        """Show ``text``; ``tone`` is empty, "success" or "danger"."""
        self._description.setText(text)
        self._description.setVisible(bool(text))
        self._description.setProperty("tone", tone)
        repolish(self._description)

    def add_control(self, control: QWidget) -> None:
        self._layout.addWidget(control)

    def add_content(self, content: QWidget) -> None:
        """Put a wide control under the text instead of beside it."""
        icon = self._layout.itemAt(0).widget()
        self._layout.setAlignment(icon, Qt.AlignmentFlag.AlignTop)
        self._text.addSpacing(6)
        self._text.addWidget(content)


class LinkRow(ClickableFrame):
    """A whole-row link: an entry of a list page or a settings action."""

    def __init__(
        self, title: str, description: str = "", leading: QWidget | None = None,
    ) -> None:
        super().__init__(title)
        self.setObjectName("row")
        self.setProperty("link", "true")
        self.setAccessibleDescription(description)
        self._layout, _text = _fill_row(
            self, leading, ElidedLabel(title, "row-title"),
            ElidedLabel(description, "row-desc") if description else None,
        )

    def add_control(self, control: QWidget) -> None:
        self._layout.addWidget(control)


class Card(QFrame):
    """A rounded group of rows separated by hairlines."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self._rows: list[QWidget] = []
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(1, 1, 1, 1)
        self._layout.setSpacing(0)

    def add_row(self, row: QWidget) -> None:
        if self._rows:
            line = QFrame()
            line.setObjectName("card-divider")
            line.setFixedHeight(1)
            self._layout.addWidget(line)
        self._layout.addWidget(row)
        self._rows.append(row)
        # Outer rows follow the card's corners so hover fills stay inside it.
        only = len(self._rows) == 1
        row.setProperty("edge", "only" if only else "last")
        if not only:
            previous = self._rows[-2]
            previous.setProperty("edge", "first" if len(self._rows) == 2 else "")
            repolish(previous)
