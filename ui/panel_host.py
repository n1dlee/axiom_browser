"""Resizable host for plugin-contributed side panels."""

from dataclasses import dataclass

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QStackedWidget, QVBoxLayout, QWidget,
)

from ui.controls import IconButton, retint
from ui.theme import _DEFAULT_CHROME_THEME


@dataclass(frozen=True)
class PanelContribution:
    panel_id: str
    title: str
    widget: QWidget
    source: str = "axiom"


class AxiomPanelHost(QFrame):
    panel_changed = pyqtSignal(object)  # str | None

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("panel-host")
        self.setMinimumWidth(280)
        self.setMaximumWidth(520)
        self._panels: dict[str, PanelContribution] = {}
        self._active_panel_id: str | None = None
        self._theme_name = _DEFAULT_CHROME_THEME

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = QWidget()
        header.setObjectName("panel-header")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 0, 8, 0)
        self._title = QLabel()
        self._title.setObjectName("panel-title")
        self._close_btn = IconButton(
            "stop", "Close side panel", "Escape", object_name="panel-close-btn"
        )
        header_layout.addWidget(self._title, 1)
        header_layout.addWidget(self._close_btn)
        self._stack = QStackedWidget()
        layout.addWidget(header)
        layout.addWidget(self._stack, 1)
        self._close_btn.clicked.connect(self.close_panel)
        self.hide()

    @property
    def active_panel_id(self) -> str | None:
        return self._active_panel_id

    def register_panel(self, contribution: PanelContribution) -> None:
        if contribution.panel_id in self._panels:
            raise ValueError(f"Duplicate panel id: {contribution.panel_id}")
        if not contribution.panel_id or not contribution.title.strip():
            raise ValueError("Panel id and title are required")
        self._panels[contribution.panel_id] = contribution
        self._stack.addWidget(contribution.widget)
        self._theme_panel(contribution.widget)

    def unregister_source(self, source: str) -> int:
        ids = [key for key, value in self._panels.items() if value.source == source]
        for panel_id in ids:
            contribution = self._panels.pop(panel_id)
            self._stack.removeWidget(contribution.widget)
            contribution.widget.hide()
            contribution.widget.deleteLater()
            if self._active_panel_id == panel_id:
                self.close_panel()
        return len(ids)

    def show_panel(self, panel_id: str) -> bool:
        contribution = self._panels.get(panel_id)
        if contribution is None:
            return False
        if self._active_panel_id == panel_id and self.isVisible():
            self.close_panel()
            return True
        self._active_panel_id = panel_id
        self._title.setText(contribution.title)
        self._title.setAccessibleName(f"{contribution.title} side panel")
        self._stack.setCurrentWidget(contribution.widget)
        self.show()
        self._refresh_active()
        self.panel_changed.emit(panel_id)
        return True

    def close_panel(self) -> None:
        if self._active_panel_id is None and not self.isVisible():
            return
        self._active_panel_id = None
        self.hide()
        self.panel_changed.emit(None)

    def refresh_source(self, source: str) -> None:
        """Update the open panel if it belongs to ``source``."""
        contribution = self._panels.get(self._active_panel_id or "")
        if contribution is not None and contribution.source == source:
            self._refresh_active()

    def _refresh_active(self) -> None:
        refresh = getattr(self._panels[self._active_panel_id].widget, "refresh", None)
        if callable(refresh):
            refresh()

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        retint(self, theme_name)
        for contribution in self._panels.values():
            self._theme_panel(contribution.widget)

    def _theme_panel(self, panel: QWidget) -> None:
        apply_theme = getattr(panel, "apply_theme", None)
        if callable(apply_theme):
            apply_theme(self._theme_name)
