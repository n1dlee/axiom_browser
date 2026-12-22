"""Safe host-rendered view for plugin side-panel data."""

import html
import json

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from plugins.manager import PluginManager
from plugins.runtime import PluginRuntimeError


class AxiomPluginPanel(QWidget):
    def __init__(self, manager: PluginManager, plugin_id: str, panel_id: str, parent=None) -> None:
        super().__init__(parent)
        self._manager = manager
        self._plugin_id = plugin_id
        self._panel_id = panel_id
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        self._status = QLabel("Plugin content is host-rendered for safety.")
        self._status.setObjectName("row-desc")
        self._content = QTextBrowser()
        self._content.setOpenExternalLinks(False)
        self._refresh = QPushButton("Refresh")
        self._refresh.setObjectName("panel-btn")
        self._refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh.setAccessibleName("Refresh plugin panel")
        layout.addWidget(self._status)
        layout.addWidget(self._content, 1)
        layout.addWidget(self._refresh)
        self._refresh.clicked.connect(self.refresh)

    def refresh(self) -> None:
        try:
            value = self._manager.invoke(
                self._plugin_id, "panel.open", {"panel_id": self._panel_id}
            )
            rendered = json.dumps(value, ensure_ascii=False, indent=2)
            self._content.setHtml(f"<pre>{html.escape(rendered)}</pre>")
            self._status.setText("Updated")
        except PluginRuntimeError as exc:
            self._status.setText(f"Plugin error: {exc}")

