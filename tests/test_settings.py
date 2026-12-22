import json

from system.settings_manager import DEFAULT_SETTINGS, SettingsManager
from system.window_chrome import _colorref


def test_non_object_settings_file_uses_defaults(tmp_path) -> None:
    path = tmp_path / "settings.json"
    path.write_text("[]", encoding="utf-8")
    manager = SettingsManager(str(path))
    manager.load()
    assert manager.get("startup.home_url") == DEFAULT_SETTINGS["startup"]["home_url"]


def test_invalid_section_type_is_ignored(tmp_path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"theme": "broken"}), encoding="utf-8")
    manager = SettingsManager(str(path))
    manager.load()
    assert manager.get("theme") == DEFAULT_SETTINGS["theme"]


def test_invalid_scalar_type_is_ignored(tmp_path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"window": {"width": "huge"}}), encoding="utf-8")
    manager = SettingsManager(str(path))
    manager.load()
    assert manager.get("window.width") == DEFAULT_SETTINGS["window"]["width"]


def test_settings_save_is_atomic_and_supports_bare_filename(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    manager = SettingsManager("settings.json")
    manager.set("ui.chrome_theme", "Emerald")
    manager.save()

    assert not (tmp_path / "settings.json.tmp").exists()
    reloaded = SettingsManager("settings.json")
    reloaded.load()
    assert reloaded.get("ui.chrome_theme") == "Emerald"


def test_older_design_moves_to_midnight_once(tmp_path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps({
            "bookmarks_bar_visible": True,
            "theme": {"preset": "Neo Noir", "background_path": "kept.png"},
            "ui": {
                "design_version": 3, "chrome_theme": "Crimson Red",
                "sidebar_collapsed": True,
            },
        }),
        encoding="utf-8",
    )
    manager = SettingsManager(str(path))
    manager.load()

    assert manager.get("ui.design_version") == 4
    assert manager.get("ui.chrome_theme") == "Periwinkle"
    assert manager.get("ui.sidebar_collapsed") is None
    assert manager.get("theme.preset") is None
    assert manager.get("bookmarks_bar_visible") is True
    assert manager.get("theme.background_path") == "kept.png"

    manager.set("ui.chrome_theme", "Crimson Red")
    manager.save()
    manager.load()
    assert manager.get("ui.chrome_theme") == "Crimson Red"


def test_native_chrome_colorref_uses_windows_byte_order() -> None:
    assert _colorref("#112233") == 0x332211


def test_zoom_settings_have_safe_defaults(tmp_path) -> None:
    manager = SettingsManager(str(tmp_path / "settings.json"))
    manager.load()

    assert manager.get("zoom.default_factor") == 1.0
    assert manager.get("zoom.per_host") == {}
