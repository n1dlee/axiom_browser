"""Connects installed extensions to commands, shortcuts, panels and the toolbar."""

from __future__ import annotations

from collections.abc import Callable
import threading

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QInputDialog, QWidget

from core.commands import Command, CommandRegistry
from plugins.manager import PluginManager, PluginRecord
from plugins.runtime import PluginRuntimeError
from ui.controls import ShellMenu
from ui.panel_host import AxiomPanelHost, PanelContribution
from ui.plugin_panel import AxiomPluginPanel

# Taking these over would break typing and editing in the browser.
_EDITING_KEYS = frozenset({
    "Ctrl+A", "Ctrl+C", "Ctrl+V", "Ctrl+X", "Ctrl+Y", "Ctrl+Z", "Ctrl+Shift+V", "Ctrl+Shift+Z",
})


class ExtensionHost(QObject):
    changed = pyqtSignal()
    link_requested = pyqtSignal(str)
    _launched = pyqtSignal(str, object, str)  # plugin id, runtime or None, error

    def __init__(
        self,
        manager: PluginManager,
        commands: CommandRegistry,
        panels: AxiomPanelHost,
        active_page: Callable[[], tuple[str, str]],
        notify: Callable[[str], None],
        window: QWidget,
    ) -> None:
        super().__init__(window)
        self._manager = manager
        self._commands = commands
        self._panels = panels
        self._active_page = active_page
        self._notify = notify
        self._window = window
        self._sources: set[str] = set()
        self._shortcuts: list[QShortcut] = []
        self._launched.connect(self._on_launched)

    def restore(self) -> None:
        """Start the extensions of the last session without holding up the window."""
        for plugin_id in self._manager.pending_restore():
            threading.Thread(target=self._launch, args=(plugin_id,), daemon=True).start()

    def _launch(self, plugin_id: str) -> None:
        runtime, error = None, ""
        try:
            runtime = self._manager.launch(plugin_id)
        except (PermissionError, PluginRuntimeError) as exc:
            error = str(exc)
        try:
            self._launched.emit(plugin_id, runtime, error)
        except RuntimeError:
            # The window is gone, so nobody is left to own the process.
            if runtime is not None:
                runtime.stop()

    def _on_launched(self, plugin_id: str, runtime: object, error: str) -> None:
        self._manager.adopt(plugin_id, runtime, error)
        record = self._manager.get(plugin_id)
        if error and record is not None:
            self._notify(f"{record.manifest.name} could not start: {error}")
        self.reload()

    def reload(self) -> None:
        """Offer exactly what the enabled extensions contribute now."""
        open_panel = self._panels.active_panel_id
        self._clear()
        for record in self._manager.records():
            if not record.enabled:
                continue
            self._sources.add(record.manifest.plugin_id)
            try:
                self._register(record)
            except ValueError as exc:
                record.error = str(exc)
        if open_panel is not None and self._panels.active_panel_id is None:
            self._panels.show_panel(open_panel)
        self.changed.emit()

    def _clear(self) -> None:
        for shortcut in self._shortcuts:
            shortcut.setEnabled(False)
            shortcut.deleteLater()
        self._shortcuts.clear()
        for source in self._sources:
            self._commands.unregister_source(source)
            self._panels.unregister_source(source)
        self._sources.clear()

    def _register(self, record: PluginRecord) -> None:
        manifest = record.manifest
        plugin_id = manifest.plugin_id
        commands = []
        for item in manifest.contributions.commands:
            def run(command_id: str = item.contribution_id) -> None:
                self.invoke(plugin_id, command_id)

            commands.append(Command(
                f"{plugin_id}.{item.contribution_id}", item.title, run, item.description,
                (manifest.name, "extension"), self._bind_shortcut(item.shortcut, run), plugin_id,
            ))
        for item in manifest.contributions.side_panels:
            panel = AxiomPluginPanel(self._manager, plugin_id, item.contribution_id)
            panel.link_requested.connect(self.link_requested)
            self._panels.register_panel(PanelContribution(
                f"{plugin_id}.{item.contribution_id}", item.title, panel, plugin_id
            ))

            def show(panel_id: str = item.contribution_id) -> None:
                self.show_panel(plugin_id, panel_id)

            commands.append(Command(
                f"{plugin_id}.panel.{item.contribution_id}", f"Open {item.title}", show,
                f"Open the {manifest.name} side panel",
                (manifest.name, "extension", "panel"), source=plugin_id,
            ))
        self._commands.register_many(commands)

    def _bind_shortcut(self, text: str, run: Callable[[], None]) -> str:
        """Bind an extension's keys unless something else already uses them."""
        keys = QKeySequence(text).toString()
        taken = {
            shortcut.key().toString()
            for shortcut in self._window.findChildren(QShortcut) if shortcut.isEnabled()
        }
        if not keys.startswith(("Ctrl+", "Alt+")) or keys in _EDITING_KEYS or keys in taken:
            return ""
        shortcut = QShortcut(QKeySequence(keys), self._window)
        shortcut.activated.connect(run)
        self._shortcuts.append(shortcut)
        return keys

    def show_panel(self, plugin_id: str, panel_id: str) -> None:
        self._panels.show_panel(f"{plugin_id}.{panel_id}")

    def show_menu(self, button: QWidget, open_page: Callable[[], None]) -> None:
        """List what enabled extensions can do; without any, open their page."""
        groups = [
            (record.manifest.name, commands)
            for record in self._manager.records()
            if (commands := self._commands.by_source(record.manifest.plugin_id))
        ]
        if not groups:
            open_page()
            return
        menu = ShellMenu(button)
        menu.setAccessibleName("Extensions")
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        for name, commands in groups:
            menu.addAction(name).setEnabled(False)
            for command in commands:
                label = command.title.replace("&", "&&")
                text = f"{label}\t{command.shortcut}" if command.shortcut else label
                menu.addAction(text).triggered.connect(
                    lambda _checked=False, run=command.handler: run()
                )
            menu.addSeparator()
        menu.addAction("Manage extensions").triggered.connect(lambda _checked=False: open_page())
        menu.open_below(button)

    def invoke(self, plugin_id: str, command_id: str) -> None:
        allowed = self._manager.permissions.allows(plugin_id, "tabs.read")
        url, title = self._active_page() if allowed else ("", "")
        payload = {"command_id": command_id, "tab": {"url": url, "title": title} if url else {}}
        try:
            result = self._manager.invoke(plugin_id, "command", payload)
            if isinstance(result, dict) and isinstance(result.get("prompt"), str):
                text, accepted = QInputDialog.getMultiLineText(
                    self._window, result["prompt"], str(result.get("label", "Text")),
                    str(result.get("default", "")),
                )
                if not accepted:
                    return
                result = self._manager.invoke(
                    plugin_id, "command.submit", {**payload, "value": text}
                )
        except PluginRuntimeError as exc:
            self._notify(f"Extension error: {exc}")
            self.reload()
            return
        if isinstance(result, dict) and result.get("message"):
            self._notify(str(result["message"]))
        self._panels.refresh_source(plugin_id)
