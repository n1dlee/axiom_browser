"""Persistent, revocable permission grants for plugins."""

import json
import os
from pathlib import Path

from plugins.manifest import ALLOWED_PERMISSIONS


class PermissionBroker:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._grants: dict[str, set[str]] = {}
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError
            self._grants = {
                plugin_id: set(values) & ALLOWED_PERMISSIONS
                for plugin_id, values in raw.items()
                if isinstance(plugin_id, str) and isinstance(values, list)
                and all(isinstance(value, str) for value in values)
            }
        except (OSError, json.JSONDecodeError, ValueError):
            self._grants = {}

    def grant(self, plugin_id: str, permissions: set[str]) -> None:
        unknown = permissions - ALLOWED_PERMISSIONS
        if unknown:
            raise ValueError(f"Unknown permissions: {unknown}")
        self._grants.setdefault(plugin_id, set()).update(permissions)
        self._save()

    def revoke(self, plugin_id: str, permissions: set[str] | None = None) -> None:
        if permissions is None:
            self._grants.pop(plugin_id, None)
        else:
            self._grants.setdefault(plugin_id, set()).difference_update(permissions)
        self._save()

    def granted(self, plugin_id: str) -> frozenset[str]:
        return frozenset(self._grants.get(plugin_id, set()))

    def allows(self, plugin_id: str, permission: str) -> bool:
        return permission in self._grants.get(plugin_id, set())

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(self._path.suffix + ".tmp")
        temporary.write_text(
            json.dumps({key: sorted(value) for key, value in self._grants.items()}, indent=2),
            encoding="utf-8",
        )
        os.replace(temporary, self._path)

