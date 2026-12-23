"""Safe host-rendered view for plugin side-panel data."""

import html
import json

from PyQt6.QtCore import QUrl, pyqtSignal
from PyQt6.QtWidgets import QLabel, QTextBrowser, QVBoxLayout, QWidget

from plugins.manager import PluginManager
from plugins.runtime import PluginRuntimeError
from ui.controls import TextIconButton
from ui.theme import _DEFAULT_CHROME_THEME, theme_tokens

_EMPTY = "<p>Nothing here yet.</p>"


def _render_entry(entry: object) -> str:
    if not isinstance(entry, dict):
        text = entry if isinstance(entry, str) else json.dumps(entry, ensure_ascii=False)
        return f"<p>{html.escape(text)}</p>"
    fields = {str(key): value for key, value in entry.items() if value not in (None, "")}
    url = str(fields.pop("url", ""))
    title = str(fields.pop("title", "") or url)
    heading = html.escape(title)
    if url.startswith(("https://", "http://")):
        heading = f'<a href="{html.escape(url, quote=True)}">{heading}</a>'
    lines = [f"<b>{heading}</b>"] if heading else []
    for value in fields.values():
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        lines.append(html.escape(text).replace("\n", "<br>"))
    return f"<p>{'<br>'.join(lines)}</p>"


def render_panel(value: object) -> str:
    """Turn plugin data into HTML; nothing in it is trusted as markup."""
    entries = value if isinstance(value, list) else [value]
    return "".join(_render_entry(entry) for entry in entries if entry) or _EMPTY


class AxiomPluginPanel(QWidget):
    link_requested = pyqtSignal(str)

    def __init__(self, manager: PluginManager, plugin_id: str, panel_id: str, parent=None) -> None:
        super().__init__(parent)
        self._manager = manager
        self._plugin_id = plugin_id
        self._panel_id = panel_id
        self._html = _EMPTY
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        self._error = QLabel()
        self._error.setObjectName("row-desc")
        self._error.setProperty("tone", "danger")
        self._error.setWordWrap(True)
        self._error.hide()
        self._content = QTextBrowser()
        self._content.setOpenLinks(False)
        self._content.anchorClicked.connect(self._on_link)
        self._refresh = TextIconButton("reload", "Refresh")
        self._refresh.setAccessibleName("Refresh plugin panel")
        layout.addWidget(self._error)
        layout.addWidget(self._content, 1)
        layout.addWidget(self._refresh)
        self._refresh.clicked.connect(self.refresh)
        self.apply_theme(_DEFAULT_CHROME_THEME)

    def refresh(self) -> None:
        try:
            value = self._manager.invoke(
                self._plugin_id, "panel.open", {"panel_id": self._panel_id}
            )
        except PluginRuntimeError as exc:
            self._error.setText(f"Extension error: {exc}")
            self._error.show()
            return
        self._error.hide()
        self._html = render_panel(value)
        self._content.setHtml(self._html)

    def apply_theme(self, theme_name: str) -> None:
        self._refresh.apply_theme(theme_name)
        accent = theme_tokens(theme_name)["accent"]
        self._content.document().setDefaultStyleSheet(f"a {{ color: {accent}; }}")
        self._content.setHtml(self._html)

    def _on_link(self, url: QUrl) -> None:
        if url.scheme() in ("http", "https"):
            self.link_requested.emit(url.toString())
