"""Transactional installation and lifecycle management for ONCA plugins."""

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import shutil
import tempfile

from plugins.manifest import PluginManifest, load_manifest
from plugins.permissions import PermissionBroker
from plugins.runtime import PluginRuntime, PluginRuntimeError
from system.version import AXIOM_VERSION

_log = logging.getLogger(__name__)

# Covers starting the process and the plugin's own imports, not only the call.
_START_TIMEOUT = 10.0


@dataclass
class PluginRecord:
    manifest: PluginManifest
    path: Path
    enabled: bool = False
    error: str = ""
    crash_count: int = 0


class PluginManager:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.installed_dir = self.root / "installed"
        self.state_path = self.root / "state.json"
        self.permissions = PermissionBroker(self.root / "permissions.json")
        self._records: dict[str, PluginRecord] = {}
        self._runtimes: dict[str, PluginRuntime] = {}
        self._restore_ids: set[str] = set()
        self.discover()

    def discover(self) -> list[PluginRecord]:
        self._records = {}
        states = self._load_states()
        if self.installed_dir.exists():
            for path in sorted(self.installed_dir.iterdir()):
                if not path.is_dir() or not (path / "manifest.json").is_file():
                    continue
                try:
                    manifest = load_manifest(path / "manifest.json")
                    if self._version_key(manifest.minimum_axiom_version) > self._version_key(AXIOM_VERSION):
                        raise ValueError("Plugin requires a newer ONCA version")
                    if manifest.plugin_id != path.name:
                        raise ValueError("Plugin folder must match manifest id")
                    state = states.get(manifest.plugin_id, {})
                    if bool(state.get("enabled", False)):
                        self._restore_ids.add(manifest.plugin_id)
                    self._records[manifest.plugin_id] = PluginRecord(
                        manifest, path, False,
                        str(state.get("error", "")), int(state.get("crash_count", 0)),
                    )
                except (OSError, ValueError, json.JSONDecodeError):
                    continue
        return self.records()

    def restore_enabled(self) -> None:
        """Start every extension that was on, one after another."""
        for plugin_id in self.pending_restore():
            runtime, error = None, ""
            try:
                runtime = self.launch(plugin_id)
            except (PermissionError, PluginRuntimeError) as exc:
                error = str(exc)
            self.adopt(plugin_id, runtime, error)

    def pending_restore(self) -> tuple[str, ...]:
        """Extensions that were on last time and have not been started yet."""
        return tuple(sorted(self._restore_ids))

    def launch(self, plugin_id: str) -> PluginRuntime:
        """Start and activate a process; safe to call from a worker thread."""
        record = self._require(plugin_id)
        missing = set(record.manifest.permissions) - self.permissions.granted(plugin_id)
        if missing:
            raise PermissionError(f"Permissions not granted: {', '.join(sorted(missing))}")
        runtime = PluginRuntime(
            record.path, record.manifest.entrypoint, self.root / "data" / plugin_id,
        )
        try:
            self._activate(runtime, plugin_id)
        except PluginRuntimeError:
            runtime.stop()
            raise
        return runtime

    def adopt(self, plugin_id: str, runtime: PluginRuntime | None, error: str = "") -> None:
        """Record the outcome of a restoring launch()."""
        if plugin_id not in self._restore_ids or plugin_id not in self._records:
            # Switched by hand or removed while it was starting.
            if runtime is not None:
                runtime.stop()
            return
        self._settle(plugin_id, runtime, error)

    @staticmethod
    def _stop(plugin_id: str, runtime: PluginRuntime) -> None:
        try:
            runtime.call("deactivate", {}, timeout=0.5)
        except PluginRuntimeError as exc:
            _log.info("%s did not deactivate cleanly: %s", plugin_id, exc)
        runtime.stop()

    @staticmethod
    def _activate(runtime: PluginRuntime, plugin_id: str) -> None:
        runtime.call("activate", {"plugin_id": plugin_id}, timeout=_START_TIMEOUT)

    def _settle(self, plugin_id: str, runtime: PluginRuntime | None, error: str) -> None:
        record = self._require(plugin_id)
        self._restore_ids.discard(plugin_id)
        record.enabled = runtime is not None
        record.error = error
        if runtime is not None:
            self._runtimes[plugin_id] = runtime
            record.crash_count = 0
        self._save_states()

    def records(self) -> list[PluginRecord]:
        return sorted(self._records.values(), key=lambda record: record.manifest.name.casefold())

    def export_sync_data(self) -> list[dict]:
        """Sync metadata only; extension code is never uploaded or auto-installed."""
        return [
            {
                "id": record.manifest.plugin_id,
                "name": record.manifest.name,
                "version": record.manifest.version,
                "enabled": self._is_on(record),
            }
            for record in self.records()
        ]

    def get(self, plugin_id: str) -> PluginRecord | None:
        return self._records.get(plugin_id)

    def install(self, source: str | Path) -> PluginRecord:
        source_path = Path(source).resolve()
        for candidate in source_path.rglob("*"):
            if candidate.is_symlink():
                raise ValueError("Plugin packages cannot contain symlinks")
        manifest = load_manifest(source_path / "manifest.json")
        if self._version_key(manifest.minimum_axiom_version) > self._version_key(AXIOM_VERSION):
            raise ValueError("Plugin requires a newer ONCA version")
        entrypoint = (source_path / manifest.entrypoint).resolve()
        if source_path not in entrypoint.parents or not entrypoint.is_file():
            raise ValueError("Plugin entrypoint does not exist")
        if manifest.plugin_id in self._records:
            raise ValueError(f"Plugin already installed: {manifest.plugin_id}")
        self.installed_dir.mkdir(parents=True, exist_ok=True)
        target = self.installed_dir / manifest.plugin_id
        staging = Path(tempfile.mkdtemp(prefix=f".{manifest.plugin_id}-", dir=self.installed_dir))
        try:
            for item in source_path.iterdir():
                destination = staging / item.name
                if item.is_dir():
                    shutil.copytree(item, destination, symlinks=False)
                else:
                    shutil.copy2(item, destination)
            os.replace(staging, target)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        record = PluginRecord(manifest, target)
        self._records[manifest.plugin_id] = record
        self._save_states()
        return record

    def update(self, source: str | Path) -> PluginRecord:
        source_path = Path(source).resolve()
        manifest = load_manifest(source_path / "manifest.json")
        if self._version_key(manifest.minimum_axiom_version) > self._version_key(AXIOM_VERSION):
            raise ValueError("Plugin requires a newer ONCA version")
        current = self._require(manifest.plugin_id)
        if self._version_key(manifest.version) <= self._version_key(current.manifest.version):
            raise ValueError("Plugin update version must be newer")
        for candidate in source_path.rglob("*"):
            if candidate.is_symlink():
                raise ValueError("Plugin packages cannot contain symlinks")
        entrypoint = (source_path / manifest.entrypoint).resolve()
        if source_path not in entrypoint.parents or not entrypoint.is_file():
            raise ValueError("Plugin entrypoint does not exist")
        was_enabled = self._is_on(current)
        if was_enabled:
            self.disable(manifest.plugin_id)
        staging = Path(tempfile.mkdtemp(prefix=f".{manifest.plugin_id}-update-", dir=self.installed_dir))
        backup = self.installed_dir / f".{manifest.plugin_id}.backup"
        try:
            for item in source_path.iterdir():
                destination = staging / item.name
                if item.is_dir():
                    shutil.copytree(item, destination, symlinks=False)
                else:
                    shutil.copy2(item, destination)
            os.replace(current.path, backup)
            try:
                os.replace(staging, current.path)
            except Exception:
                os.replace(backup, current.path)
                raise
            shutil.rmtree(backup, ignore_errors=True)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        record = PluginRecord(manifest, current.path)
        self._records[manifest.plugin_id] = record
        self._save_states()
        if was_enabled:
            self.enable(manifest.plugin_id)
        return record

    def enable(self, plugin_id: str) -> PluginRecord:
        record = self._require(plugin_id)
        if record.enabled and plugin_id in self._runtimes:
            return record
        try:
            runtime = self.launch(plugin_id)
        except PluginRuntimeError as exc:
            self._settle(plugin_id, None, str(exc))
            raise
        self._settle(plugin_id, runtime, "")
        return record

    def disable(self, plugin_id: str) -> PluginRecord:
        record = self._require(plugin_id)
        runtime = self._runtimes.pop(plugin_id, None)
        if runtime:
            self._stop(plugin_id, runtime)
        self._restore_ids.discard(plugin_id)
        record.enabled = False
        self._save_states()
        return record

    def invoke(self, plugin_id: str, event: str, payload: dict | None = None):
        record = self._require(plugin_id)
        if not record.enabled:
            raise PluginRuntimeError("Plugin is disabled")
        runtime = self._runtimes.get(plugin_id)
        if runtime is None:
            raise PluginRuntimeError("Plugin runtime is unavailable")
        try:
            if not runtime.running:
                self._activate(runtime, plugin_id)
            result = runtime.call(event, payload)
        except PluginRuntimeError as exc:
            record.error = str(exc)
            record.crash_count += 1
            if record.crash_count >= 3:
                self.disable(plugin_id)
            self._save_states()
            raise
        # Only failures in a row count as a crash loop.
        if record.crash_count or record.error:
            record.crash_count = 0
            record.error = ""
            self._save_states()
        return result

    def uninstall(self, plugin_id: str) -> None:
        record = self._require(plugin_id)
        self.disable(plugin_id)
        resolved = record.path.resolve()
        installed = self.installed_dir.resolve()
        if installed not in resolved.parents or resolved.name != plugin_id:
            raise ValueError("Unsafe plugin removal target")
        shutil.rmtree(resolved)
        data_path = (self.root / "data" / plugin_id).resolve()
        data_root = (self.root / "data").resolve()
        if data_root in data_path.parents and data_path.name == plugin_id:
            shutil.rmtree(data_path, ignore_errors=True)
        self.permissions.revoke(plugin_id)
        del self._records[plugin_id]
        self._save_states()

    def shutdown(self) -> None:
        # Preserve enabled state for the next launch while still terminating
        # every worker process cleanly.
        for plugin_id, runtime in list(self._runtimes.items()):
            self._stop(plugin_id, runtime)
            del self._runtimes[plugin_id]
        self._save_states()
        self._restore_ids.clear()

    def _is_on(self, record: PluginRecord) -> bool:
        """Whether the user has it on, even while it is still starting."""
        return record.enabled or record.manifest.plugin_id in self._restore_ids

    def _require(self, plugin_id: str) -> PluginRecord:
        record = self._records.get(plugin_id)
        if record is None:
            raise KeyError(plugin_id)
        return record

    @staticmethod
    def _version_key(version: str) -> tuple[int, int, int]:
        base = version.split("-", 1)[0]
        return tuple(int(part) for part in base.split("."))

    def _load_states(self) -> dict:
        try:
            value = json.loads(self.state_path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_states(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        state = {
            plugin_id: {
                "enabled": self._is_on(record),
                "error": record.error,
                "crash_count": record.crash_count,
            }
            for plugin_id, record in self._records.items()
        }
        temporary = self.state_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(state, indent=2), encoding="utf-8")
        os.replace(temporary, self.state_path)
