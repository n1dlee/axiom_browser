"""Plugin Center for install, permissions, lifecycle, and diagnostics."""

from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QApplication, QFileDialog, QLabel, QMessageBox

from plugins.manager import PluginManager, PluginRecord
from plugins.manifest import PluginManifest, load_manifest
from plugins.runtime import PluginRuntimeError
from ui.controls import ToggleSwitch, confirm, retint
from ui.library_page import LibraryPage
from ui.rows import SettingRow
from ui.settings_section import action_button

_BUNDLED = Path(__file__).parent.parent / "examples" / "plugins"


def bundled_packages() -> list[tuple[PluginManifest, Path]]:
    """The extensions that ship with ONCA."""
    return [
        (load_manifest(path), path.parent) for path in sorted(_BUNDLED.glob("*/manifest.json"))
    ]


class AxiomPluginCenter(LibraryPage):
    contributions_changed = pyqtSignal()
    panel_requested = pyqtSignal(str, str)  # plugin id, panel id

    def __init__(self, manager: PluginManager, parent=None) -> None:
        super().__init__("Extensions", parent)
        self._manager = manager
        install = action_button("Install from folder…", self._install, "primary-btn")
        install.setAccessibleName("Install extension from folder")
        self.add_header_widget(install)
        self.add_intro(
            "Extensions made for ONCA add commands and side panels. Each one runs in its own "
            "process and names its permissions before it is installed. Extensions from the "
            "Chrome Web Store are not supported."
        )
        self.refresh()

    def refresh(self) -> None:
        records = self._manager.records()
        installed = {record.manifest.plugin_id for record in records}
        available = [
            self._available_row(manifest, path)
            for manifest, path in bundled_packages() if manifest.plugin_id not in installed
        ]
        self.show_groups(
            [
                ("Installed", [self._row(record) for record in records]),
                ("Included with ONCA", available),
            ],
            "No extensions installed yet.",
        )
        retint(self, self._theme_name)

    def _row(self, record: PluginRecord) -> SettingRow:
        manifest = record.manifest
        plugin_id = manifest.plugin_id
        lines = [manifest.description or plugin_id]
        commands = ", ".join(item.title for item in manifest.contributions.commands)
        if commands:
            lines.append(f"Commands: {commands}")
        lines.append(f"Permissions: {', '.join(manifest.permissions) or 'none required'}")
        if record.enabled:
            lines.append("Use it from the Extensions button in the toolbar.")
        if record.error:
            lines.append(f"Error: {record.error}")
        row = SettingRow("extensions", manifest.name)
        row.set_description("\n".join(lines), "danger" if record.error else "")
        version = QLabel(manifest.version)
        version.setObjectName("badge")
        row.add_control(version)
        if record.enabled:
            for panel in manifest.contributions.side_panels:
                button = action_button(
                    "Open panel",
                    lambda panel_id=panel.contribution_id:
                    self.panel_requested.emit(plugin_id, panel_id),
                )
                button.setAccessibleName(f"Open {panel.title}")
                button.setToolTip(f"Open {panel.title}")
                row.add_control(button)
        remove = action_button("Remove", lambda: self._remove(plugin_id), "danger-btn")
        remove.setAccessibleName(f"Remove {manifest.name}")
        row.add_control(remove)
        toggle = ToggleSwitch(f"Enable {manifest.name}", record.enabled)
        toggle.toggled.connect(lambda _on: self._toggle(plugin_id))
        row.add_control(toggle)
        return row

    def _available_row(self, manifest: PluginManifest, path: Path) -> SettingRow:
        row = SettingRow("extensions", manifest.name, manifest.description)
        button = action_button("Install", lambda: self._install_from(path))
        button.setAccessibleName(f"Install {manifest.name}")
        row.add_control(button)
        return row

    def _install(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Select ONCA extension folder")
        if path:
            self._install_from(Path(path))

    def _install_from(self, path: Path) -> None:
        if not (path / "manifest.json").is_file():
            self._show_error(
                "Extension installation failed",
                "This folder has no manifest.json. Choose the folder of an ONCA extension.",
            )
            return
        try:
            manifest = load_manifest(path / "manifest.json")
        except (OSError, ValueError) as exc:
            self._show_error("Extension installation failed", f"manifest.json is not valid: {exc}")
            return
        message = f"Install {manifest.name} {manifest.version}?"
        if manifest.permissions:
            message += "\n\nRequired permissions:\n"
            message += "\n".join(f"• {value}" for value in manifest.permissions)
        if not confirm(self, "Install extension", message):
            return
        plugin_id = manifest.plugin_id
        permissions = self._manager.permissions
        added = set(manifest.permissions) - permissions.granted(plugin_id)
        # Granted first: an update starts the new version straight away.
        permissions.grant(plugin_id, added)
        try:
            if self._manager.get(plugin_id) is None:
                self._manager.install(path)
                self._run("Extension could not start", lambda: self._manager.enable(plugin_id))
            else:
                self._run("Extension could not start", lambda: self._manager.update(path))
        except (OSError, ValueError) as exc:
            permissions.revoke(plugin_id, added)
            self._show_error("Extension installation failed", str(exc))
        self._publish()

    def _toggle(self, plugin_id: str) -> None:
        record = self._manager.get(plugin_id)
        if record is None:
            return
        if record.enabled:
            self._manager.disable(plugin_id)
        elif self._grant_missing(record):
            self._run("Extension error", lambda: self._manager.enable(plugin_id))
        self._publish()

    def _grant_missing(self, record: PluginRecord) -> bool:
        plugin_id = record.manifest.plugin_id
        missing = set(record.manifest.permissions) - self._manager.permissions.granted(plugin_id)
        if missing:
            message = "Grant required permissions?\n\n" + "\n".join(sorted(missing))
            if not confirm(self, "Extension permissions", message):
                return False
            self._manager.permissions.grant(plugin_id, missing)
        return True

    def _remove(self, plugin_id: str) -> None:
        record = self._manager.get(plugin_id)
        if record is None:
            return
        name = record.manifest.name
        if not confirm(self, "Remove extension", f"Remove {name} and its local data?"):
            return
        try:
            self._manager.uninstall(plugin_id)
        except (OSError, ValueError) as exc:
            self._show_error("Extension could not be removed", str(exc))
        self._publish()

    def _publish(self) -> None:
        self.contributions_changed.emit()
        self.refresh()

    def _run(self, title: str, action: Callable[[], object]) -> None:
        """Start an extension; a failure is shown and also stays in its row."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        error = ""
        try:
            action()
        except PluginRuntimeError as exc:
            error = str(exc)
        finally:
            QApplication.restoreOverrideCursor()
        if error:
            self._show_error(title, error)

    def _show_error(self, title: str, text: str) -> None:
        QMessageBox.critical(self, title, text)
