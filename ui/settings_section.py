"""Layout shared by the sections of the Settings page."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ui.controls import ToggleSwitch
from ui.rows import Card, SettingRow


class SettingsSection(QWidget):
    """A titled column of row groups; its rows are what Settings search finds."""

    def __init__(self, title: str, description: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.title = title
        self.rows: list[SettingRow] = []
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        heading = QLabel(title)
        heading.setObjectName("page-title")
        subtitle = QLabel(description)
        subtitle.setObjectName("page-subtitle")
        subtitle.setWordWrap(True)
        self._layout.addWidget(heading)
        self._layout.addSpacing(8)
        self._layout.addWidget(subtitle)

    def add_group(self, heading: str, rows: Iterable[SettingRow]) -> None:
        self._layout.addSpacing(28)
        if heading:
            label = QLabel(heading)
            label.setObjectName("section-heading")
            self._layout.addWidget(label)
            self._layout.addSpacing(11)
        card = Card()
        for row in rows:
            card.add_row(row)
            self.rows.append(row)
        self._layout.addWidget(card)


def toggle_row(
    icon: str, title: str, description: str, checked: bool, on_toggled: Callable[[bool], object],
) -> tuple[SettingRow, ToggleSwitch]:
    row = SettingRow(icon, title, description)
    toggle = ToggleSwitch(title, checked)
    toggle.toggled.connect(on_toggled)
    row.add_control(toggle)
    return row, toggle


def button_row(
    icon: str, title: str, description: str, label: str, on_clicked: Callable[[], object],
    object_name: str = "action-btn",
) -> SettingRow:
    row = SettingRow(icon, title, description)
    row.add_control(action_button(label, on_clicked, object_name))
    return row


def action_button(
    label: str, on_clicked: Callable[[], object], object_name: str = "action-btn",
) -> QPushButton:
    button = QPushButton(label)
    button.setObjectName(object_name)
    button.clicked.connect(lambda _checked=False: on_clicked())
    return button


def button_group(*buttons: QPushButton) -> QWidget:
    group = QWidget()
    layout = QHBoxLayout(group)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    for button in buttons:
        layout.addWidget(button)
    return group
