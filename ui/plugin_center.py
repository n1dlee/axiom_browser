"""Plugin Center for install, permissions, lifecycle, and diagnostics."""

from pathlib import Path

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QFileDialog, QLabel, QMessageBox, QPushButton

from plugins.manager import PluginManager, PluginRecord
from plugins.manifest import load_manifest
from plugins.runtime import PluginRuntimeError
from ui.controls import ToggleSwitch, retint
from ui.rows import SettingRow
from ui.library_page import LibraryPage


class AxiomPluginCenter(LibraryPage):
    contributions_changed = pyqtSignal()

    def __init__(self, manager: PluginManager, parent=None) -> None:
        super().__init__("Extensions", parent)
        self._manager = manager
        install = QPushButton("Install package…")
        install.setObjectName("primary-btn")
        install.setAccessibleName("Install extension from folder")
        install.clicked.connect(self._install)
        self.add_header_widget(install)
        self.add_intro(
            "Every package runs in its own process and declares its permissions "
            "before installation."
        )
        self.refresh()

    def refresh(self) -> None:
        rows = [self._row(record) for record in self._manager.records()]
        self.show_groups(
            [("", rows)],
            "No extensions installed yet.\n\nInstall a local ONCA Plugin API v1 package "
            "to add commands, panels, or browser actions.",
        )
        retint(self, self._theme_name)

    def _row(self, record: PluginRecord) -> SettingRow:
        manifest = record.manifest
        permissions = ", ".join(manifest.permissions) or "none required"
        lines = [manifest.description or manifest.plugin_id, f"Permissions: {permissions}"]
        if record.error:
            lines.append(f"Error: {record.error}")
        row = SettingRow("extensions", manifest.name)
        row.set_description("\n".join(lines), "danger" if record.error else "")
        version = QLabel(manifest.version)
        version.setObjectName("badge")
        remove = QPushButton("Remove")
        remove.setObjectName("danger-btn")
        remove.setAccessibleName(f"Remove {manifest.name}")
        remove.clicked.connect(lambda: self._remove(manifest.plugin_id))
        toggle = ToggleSwitch(f"Enable {manifest.name}", record.enabled)
        toggle.toggled.connect(lambda _on: self._toggle(manifest.plugin_id))
        for control in (version, remove, toggle):
            row.add_control(control)
        return row

    def _install(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Select ONCA extension folder")
        if not path:
            return
        try:
            manifest = load_manifest(Path(path) / "manifest.json")
            permissions = "\n".join(f"• {value}" for value in manifest.permissions)
            message = f"Install {manifest.name}?"
            if permissions:
                message += f"\n\nRequired permissions:\n{permissions}"
            answer = QMessageBox.question(self, "Install extension", message)
            if answer != QMessageBox.StandardButton.Yes:
                return
            installed = self._manager.get(manifest.plugin_id)
            record = (
                self._manager.update(path)
                if installed is not None
                else self._manager.install(path)
            )
            self._manager.permissions.grant(record.manifest.plugin_id, set(record.manifest.permissions))
            self.refresh()
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Extension installation failed", str(exc))

    def _toggle(self, plugin_id: str) -> None:
        record = self._manager.get(plugin_id)
        if record is None:
            return
        try:
            if record.enabled:
                self._manager.disable(plugin_id)
            else:
                missing = set(record.manifest.permissions) - self._manager.permissions.granted(plugin_id)
                if missing:
                    message = "Grant required permissions?\n\n" + "\n".join(sorted(missing))
                    if QMessageBox.question(self, "Extension permissions", message) != QMessageBox.StandardButton.Yes:
                        self.refresh()
                        return
                    self._manager.permissions.grant(plugin_id, missing)
                self._manager.enable(plugin_id)
            self.contributions_changed.emit()
        except (PermissionError, PluginRuntimeError) as exc:
            QMessageBox.critical(self, "Extension error", str(exc))
        self.refresh()

    def _remove(self, plugin_id: str) -> None:
        record = self._manager.get(plugin_id)
        if record is None:
            return
        answer = QMessageBox.warning(
            self,
            "Remove extension",
            f"Remove {record.manifest.name} and its local data?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._manager.uninstall(plugin_id)
        self.contributions_changed.emit()
        self.refresh()
