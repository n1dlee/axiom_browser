"""Address and search input shared by the toolbar and the new-tab page."""

from __future__ import annotations

from PyQt6.QtCore import QStringListModel, Qt, pyqtSignal
from PyQt6.QtGui import QContextMenuEvent, QKeyEvent
from PyQt6.QtWidgets import QApplication, QCompleter, QLineEdit, QWidget

from core.suggestions import OmniboxSuggestion
from ui.controls import round_corners

_MAX_VISIBLE_SUGGESTIONS = 8


class OmniboxInput(QLineEdit):
    navigate_requested = pyqtSignal(str)
    suggestions_requested = pyqtSignal(str)
    suggestion_activated = pyqtSignal(object)  # OmniboxSuggestion
    escape_pressed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAccessibleName("Address and search bar")
        self.setAccessibleDescription("Enter a web address or a search query")
        self._by_label: dict[str, OmniboxSuggestion] = {}
        self._model = QStringListModel(self)
        completer = QCompleter(self._model, self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        completer.setMaxVisibleItems(_MAX_VISIBLE_SUGGESTIONS)
        popup = completer.popup()
        popup.setObjectName("omnibox-suggestions")
        popup.setAccessibleName("Address suggestions")
        self.setCompleter(completer)
        self.returnPressed.connect(self._submit)
        self.textEdited.connect(self.suggestions_requested)
        completer.activated.connect(self._activate)

    def set_suggestions(self, suggestions: list[OmniboxSuggestion]) -> None:
        self._by_label.clear()
        for index, suggestion in enumerate(suggestions):
            label = suggestion.display_text
            if label in self._by_label:
                label = f"{label}  ({index + 1})"
            self._by_label[label] = suggestion
        self._model.setStringList(list(self._by_label))
        if self._by_label and self.hasFocus() and self.text().strip():
            self.completer().setCompletionPrefix(self.text())
            self.completer().complete()
        else:
            self.completer().popup().hide()

    def suggestion_labels(self) -> list[str]:
        return self._model.stringList()

    def _submit(self) -> None:
        popup = self.completer().popup()
        if popup.isVisible() and popup.currentIndex().isValid():
            # The completer reports the highlighted suggestion itself.
            return
        text = self.text().strip()
        if text in self._by_label:
            self._activate(text)
        elif text:
            self.navigate_requested.emit(text)

    def _activate(self, label: str) -> None:
        suggestion = self._by_label.get(label)
        if suggestion is None:
            return
        self.setText(suggestion.value)
        self.completer().popup().hide()
        self.suggestion_activated.emit(suggestion)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            popup = self.completer().popup()
            if popup.isVisible():
                popup.hide()
            else:
                self.escape_pressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = self.createStandardContextMenu()
        round_corners(menu)
        clipboard_text = QApplication.clipboard().text().strip()
        if clipboard_text:
            menu.addSeparator()
            action = menu.addAction("Paste and go")
            action.triggered.connect(
                lambda _checked=False: self.navigate_requested.emit(clipboard_text)
            )
        menu.exec(event.globalPos())
