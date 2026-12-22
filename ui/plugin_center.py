"""Plugin Center for install, permissions, lifecycle, and diagnostics."""

from pathlib import Path

from PyQt6.QtCore import pyqtSignal, Qt
from PyQt6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from plugins.manager import PluginManager, PluginRecord
from plugins.manifest import load_manifest
from plugins.runtime import PluginRuntimeError
from ui.brand_surface import OncaContourOverlay


class AxiomPluginCenter(QWidget):
    contributions_changed = pyqtSignal()

    def __init__(self, manager: PluginManager, parent=None) -> None:
        super().__init__(parent)
        self._manager = manager
        self.setObjectName("extensions-page")
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 28)
        root.setSpacing(16)
        header = QHBoxLayout()
        title = QLabel("Extensions & plugins")
        title.setObjectName("page-title")
        install = QPushButton("Install package…")
        install.setObjectName("primary-btn")
        install.setAccessibleName("Install extension from folder")
        install.clicked.connect(self._install)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(install)
        root.addLayout(header)
        intro = QLabel(
            "Add capabilities without bloating the browser. Every package runs in an "
            "isolated process and declares its permissions before installation."
        )
        intro.setWordWrap(True)
        intro.setObjectName("page-subtitle")
        root.addWidget(intro)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._list = QWidget()
        self._list_layout = QVBoxLayout(self._list)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(10)
        scroll.setWidget(self._list)
        root.addWidget(scroll, 1)
        self.refresh()
        self._contours = OncaContourOverlay(self)

    def apply_theme(self, theme_name: str) -> None:
        self._contours.apply_theme(theme_name)

    def refresh(self) -> None:
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        records = self._manager.records()
        if not records:
            empty = QLabel(
                "No extensions installed yet.\n\n"
                "Install a local ONCA Plugin API v1 package to add commands, panels, "
                "or browser actions."
            )
            empty.setObjectName("empty-state")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._list_layout.addWidget(empty)
        for record in records:
            self._list_layout.addWidget(self._card(record))
        self._list_layout.addStretch(1)

    def _card(self, record: PluginRecord) -> QFrame:
        card = QFrame()
        card.setObjectName("extension-card")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(16, 14, 14, 14)
        text = QVBoxLayout()
        name = QLabel(f"{record.manifest.name}  {record.manifest.version}")
        name.setObjectName("extension-name")
        description = QLabel(record.manifest.description or record.manifest.plugin_id)
        description.setWordWrap(True)
        description.setObjectName("extension-description")
        permissions = ", ".join(record.manifest.permissions) or "No required permissions"
        details = QLabel(f"Permissions: {permissions}")
        details.setWordWrap(True)
        details.setObjectName("extension-permissions")
        text.addWidget(name)
        text.addWidget(description)
        text.addWidget(details)
        status = QLabel("Enabled" if record.enabled else "Disabled")
        status.setObjectName("extension-status-on" if record.enabled else "extension-status-off")
        text.addWidget(status)
        if record.error:
            error = QLabel(f"Error: {record.error}")
            error.setObjectName("extension-error")
            error.setWordWrap(True)
            text.addWidget(error)
        actions = QVBoxLayout()
        toggle = QPushButton("Disable" if record.enabled else "Enable")
        toggle.setObjectName("action-btn")
        toggle.setAccessibleName(f"{'Disable' if record.enabled else 'Enable'} {record.manifest.name}")
        toggle.clicked.connect(lambda _checked=False, pid=record.manifest.plugin_id: self._toggle(pid))
        remove = QPushButton("Remove")
        remove.setObjectName("danger-btn")
        remove.setAccessibleName(f"Remove {record.manifest.name}")
        remove.clicked.connect(lambda _checked=False, pid=record.manifest.plugin_id: self._remove(pid))
        actions.addWidget(toggle)
        actions.addWidget(remove)
        actions.addStretch(1)
        layout.addLayout(text, 1)
        layout.addLayout(actions)
        return card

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
