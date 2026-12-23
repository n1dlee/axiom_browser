import json
import logging
import os
from copy import deepcopy
from typing import Any, Optional

from system.brand import LEGACY_DATA_DIR

_log = logging.getLogger(__name__)

DEFAULT_SETTINGS: dict = {
    "window": {
        "width": 1280,
        "height": 820,
        "min_width": 960,
        "min_height": 640,
    },
    "startup": {
        "restore_session": True,
        "home_url": "",          # empty = the new tab page
    },
    "search": {
        "engine_url": "https://www.google.com/search?q={}",
    },
    "performance": {
        "suspend_idle_seconds": 300,
        "memory_threshold_percent": 80,
        "max_cache_mb": 256,
    },
    "downloads": {
        "save_directory": "",
    },
    "bookmarks_bar_visible": False,
    "adblock_enabled": True,
    "theme": {
        "background_path": "",   # absolute path to a user-chosen image, empty = default gradient
    },
    "zoom": {
        "default_factor": 1.0,
        "per_host": {},
    },
    "newtab": {
        "show_recent": True,
    },
    "ui": {
        "chrome_theme": "Periwinkle",
        "design_version": 4,
    },
    "sync": {
        "enabled": False,
        "auto_sync": True,
        "include_bookmarks": True,
        "include_settings": True,
        "include_tabs": True,
        "include_history": False,
        "include_extensions": True,
    },
}

# Saved by earlier versions as the default, not chosen by the user. An address
# the user enters always gets a path, so it never looks like this one.
_OLD_DEFAULT_HOME = "https://www.google.com"

_SYNC_SETTING_PATHS = (
    "startup.restore_session",
    "startup.home_url",
    "search.engine_url",
    "bookmarks_bar_visible",
    "adblock_enabled",
    "newtab.show_recent",
    "zoom.default_factor",
    "zoom.per_host",
    "ui.chrome_theme",
)


def _default_settings_path() -> str:
    if os.name == "nt":
        base = os.environ.get("APPDATA", os.path.expanduser("~"))
    else:
        base = os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, LEGACY_DATA_DIR, "settings.json")


class SettingsManager:
    def __init__(self, settings_path: Optional[str] = None) -> None:
        self._path = settings_path or _default_settings_path()
        self._data: dict = deepcopy(DEFAULT_SETTINGS)

    def load(self) -> None:
        if not os.path.exists(self._path):
            return
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if not isinstance(saved, dict):
                _log.warning(
                    "Settings file %s must contain a JSON object — using defaults.",
                    self._path,
                )
                return
            self._migrate_design(saved)
            self._deep_merge(self._data, saved)
        except json.JSONDecodeError as exc:
            _log.warning(
                "Settings file %s is corrupted (JSON error: %s) — using defaults.",
                self._path, exc,
            )
        except OSError as exc:
            _log.warning(
                "Could not read settings from %s: %s — using defaults.",
                self._path, exc,
            )

    def home_url(self) -> str:
        """The page to open at startup, or '' for the new tab page."""
        url = self.get("startup.home_url", "")
        return "" if not isinstance(url, str) or url == _OLD_DEFAULT_HOME else url

    def save(self) -> None:
        parent = os.path.dirname(self._path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp_path = self._path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2)
        os.replace(tmp_path, self._path)

    def get(self, key_path: str, default: Any = None) -> Any:
        keys = key_path.split(".")
        node = self._data
        for key in keys:
            if not isinstance(node, dict) or key not in node:
                return default
            node = node[key]
        return node

    def set(self, key_path: str, value: Any) -> None:
        keys = key_path.split(".")
        node = self._data
        for key in keys[:-1]:
            child = node.get(key)
            if not isinstance(child, dict):
                child = {}
                node[key] = child
            node = child
        node[keys[-1]] = value

    def export_sync_data(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for path in _SYNC_SETTING_PATHS:
            value = deepcopy(self.get(path))
            node = result
            parts = path.split(".")
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = value
        return result

    def apply_sync_data(self, value: object) -> int:
        if not isinstance(value, dict):
            return 0
        changed = 0
        for path in _SYNC_SETTING_PATHS:
            node: object = value
            for part in path.split("."):
                if not isinstance(node, dict) or part not in node:
                    node = None
                    break
                node = node[part]
            default = self._default_for_path(path)
            if node is None or not self._compatible_sync_value(default, node):
                continue
            if self.get(path) != node:
                self.set(path, deepcopy(node))
                changed += 1
        return changed

    @staticmethod
    def _default_for_path(path: str) -> Any:
        node: Any = DEFAULT_SETTINGS
        for part in path.split("."):
            node = node[part]
        return node

    @classmethod
    def _compatible_sync_value(cls, default: Any, value: Any) -> bool:
        if isinstance(default, dict):
            return isinstance(value, dict)
        return cls._compatible_scalar_type(default, value)

    def _deep_merge(self, base: dict, override: dict) -> None:
        for key, value in override.items():
            current = base.get(key)
            if isinstance(current, dict):
                if isinstance(value, dict):
                    self._deep_merge(current, value)
                else:
                    _log.warning(
                        "Ignoring invalid scalar value for settings section %s.", key
                    )
            elif key in base and isinstance(value, dict):
                _log.warning("Ignoring invalid object value for setting %s.", key)
            elif key in base and not self._compatible_scalar_type(current, value):
                _log.warning("Ignoring invalid value type for setting %s.", key)
            else:
                base[key] = value

    @staticmethod
    def _migrate_design(saved: dict) -> None:
        """Bring profiles from earlier designs to ONCA Midnight once.

        Background images and functional preferences stay untouched.  A colour
        theme chosen after the migration is respected.
        """
        ui = saved.get("ui")
        if not isinstance(ui, dict):
            ui = {}
            saved["ui"] = ui
        version = ui.get("design_version", 1)
        if isinstance(version, int) and version >= 4:
            return
        ui["chrome_theme"] = "Periwinkle"
        ui["design_version"] = 4
        # These belonged to the old sidebar and new-tab presets.
        ui.pop("sidebar_collapsed", None)
        theme = saved.get("theme")
        if isinstance(theme, dict):
            theme.pop("preset", None)

    @staticmethod
    def _compatible_scalar_type(current: Any, value: Any) -> bool:
        """Keep known settings aligned with the type of their default value."""
        if isinstance(current, bool):
            return isinstance(value, bool)
        if isinstance(current, (int, float)) and not isinstance(current, bool):
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        return isinstance(value, type(current))
