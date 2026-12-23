"""Keyboard-first command and open-tab switcher."""

from dataclasses import dataclass

from PyQt6.QtCore import pyqtSignal, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import (
    QDialog, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout,
)

from core.commands import Command, CommandRegistry

_MAX_COMMANDS = 200


@dataclass(frozen=True)
class TabPaletteEntry:
    tab_id: int
    title: str
    url: str


class _PaletteInput(QLineEdit):
    move_requested = pyqtSignal(int)
    accept_requested = pyqtSignal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Down:
            self.move_requested.emit(1)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Up:
            self.move_requested.emit(-1)
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.accept_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class AxiomCommandPalette(QDialog):
    command_requested = pyqtSignal(str)
    tab_requested = pyqtSignal(int)

    def __init__(self, registry: CommandRegistry, parent=None) -> None:
        super().__init__(parent)
        self._registry = registry
        self._mode = "commands"
        self._tabs: list[TabPaletteEntry] = []
        self.setObjectName("command-palette")
        self.setWindowTitle("ONCA command palette")
        self.setModal(False)
        self.setFixedSize(620, 420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        self._input = _PaletteInput()
        self._input.setObjectName("palette-input")
        self._input.setAccessibleName("Command palette search")
        self._results = QListWidget()
        self._results.setObjectName("palette-results")
        self._results.setAccessibleName("Command palette results")
        layout.addWidget(self._input)
        layout.addWidget(self._results, 1)

        self._input.textChanged.connect(self._refresh)
        self._input.move_requested.connect(self._move_selection)
        self._input.accept_requested.connect(self._activate_current)
        # A click runs the command; Qt alone would wait for a double click.
        self._results.itemClicked.connect(lambda _item: self._activate_current())
        self._results.itemActivated.connect(lambda _item: self._activate_current())

    def open_commands(self) -> None:
        self._mode = "commands"
        self._tabs = []
        self._input.setPlaceholderText("Type a command")
        self._open()

    def open_tabs(self, tabs: list[TabPaletteEntry]) -> None:
        self._mode = "tabs"
        self._tabs = list(tabs)
        self._input.setPlaceholderText("Search open tabs")
        self._open()

    def _open(self) -> None:
        self._input.clear()
        self._refresh()
        parent = self.parentWidget()
        if parent is not None:
            origin = parent.rect().center() - self.rect().center()
            self.move(parent.mapToGlobal(origin))
        self.show()
        self.raise_()
        self.activateWindow()
        self._input.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _refresh(self) -> None:
        query = self._input.text().strip().casefold()
        self._results.clear()
        if self._mode == "commands":
            for command in self._registry.search(query, limit=_MAX_COMMANDS):
                subtitle = command.description or command.command_id
                if command.shortcut:
                    subtitle = f"{subtitle}    {command.shortcut}"
                self._add_item(command.title, subtitle, command.command_id)
        else:
            for tab in self._tabs:
                haystack = f"{tab.title} {tab.url}".casefold()
                if query and query not in haystack:
                    continue
                self._add_item(tab.title or "New tab", tab.url, tab.tab_id)
        if self._results.count():
            self._results.setCurrentRow(0)

    def _add_item(self, title: str, subtitle: str, payload: str | int) -> None:
        item = QListWidgetItem(f"{title}\n{subtitle}")
        item.setData(Qt.ItemDataRole.UserRole, payload)
        item.setToolTip(subtitle)
        self._results.addItem(item)

    def _move_selection(self, delta: int) -> None:
        count = self._results.count()
        if not count:
            return
        row = (self._results.currentRow() + delta) % count
        self._results.setCurrentRow(row)

    def _activate_current(self) -> None:
        item = self._results.currentItem()
        if item is None or not self.isVisible():
            return
        payload = item.data(Qt.ItemDataRole.UserRole)
        self.hide()
        if self._mode == "commands":
            self.command_requested.emit(str(payload))
        else:
            self.tab_requested.emit(int(payload))
