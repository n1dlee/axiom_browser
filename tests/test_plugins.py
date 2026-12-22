import json
from pathlib import Path
import shutil

import pytest

from plugins.manager import PluginManager
from plugins.manifest import parse_manifest
from plugins.permissions import PermissionBroker
from plugins.runtime import PluginRuntime, PluginRuntimeError


ROOT = Path(__file__).parent.parent


def _manifest(**overrides):
    value = {
        "manifest_version": 1,
        "id": "com.example.demo",
        "name": "Demo",
        "version": "1.0.0",
        "entrypoint": "background.py",
        "permissions": ["storage.local"],
        "contributes": {"commands": [{"id": "run", "title": "Run demo"}]},
    }
    value.update(overrides)
    return value


def test_manifest_validation_rejects_paths_permissions_and_duplicates() -> None:
    assert parse_manifest(_manifest()).plugin_id == "com.example.demo"
    with pytest.raises(ValueError):
        parse_manifest(_manifest(entrypoint="../escape.py"))
    with pytest.raises(ValueError):
        parse_manifest(_manifest(permissions=["filesystem.everything"]))
    with pytest.raises(ValueError):
        parse_manifest(_manifest(contributes={"commands": [
            {"id": "same", "title": "One"}, {"id": "same", "title": "Two"},
        ]}))


def test_permission_broker_persists_and_revokes(tmp_path) -> None:
    path = tmp_path / "permissions.json"
    broker = PermissionBroker(path)
    broker.grant("com.example.demo", {"storage.local", "tabs.read"})
    assert PermissionBroker(path).allows("com.example.demo", "tabs.read")
    broker.revoke("com.example.demo", {"tabs.read"})
    assert not PermissionBroker(path).allows("com.example.demo", "tabs.read")


def test_plugin_lifecycle_runs_in_subprocess(tmp_path) -> None:
    manager = PluginManager(tmp_path / "host")
    source = ROOT / "examples" / "plugins" / "reading-list"
    record = manager.install(source)
    with pytest.raises(PermissionError):
        manager.enable(record.manifest.plugin_id)

    manager.permissions.grant(record.manifest.plugin_id, set(record.manifest.permissions))
    manager.enable(record.manifest.plugin_id)
    assert manager.invoke(record.manifest.plugin_id, "command", {
        "command_id": "save-page",
        "tab": {"url": "https://example.com", "title": "Example"},
    })["message"] == "Page saved to Reading List."
    assert manager.invoke(record.manifest.plugin_id, "panel.open", {
        "panel_id": "reading-list"
    }) == [{"title": "Example", "url": "https://example.com"}]

    manager.disable(record.manifest.plugin_id)
    with pytest.raises(PluginRuntimeError):
        manager.invoke(record.manifest.plugin_id, "panel.open")
    manager.uninstall(record.manifest.plugin_id)
    assert manager.records() == []


def test_plugin_install_rejects_missing_entrypoint(tmp_path) -> None:
    source = tmp_path / "bad"
    source.mkdir()
    (source / "manifest.json").write_text(json.dumps(_manifest()), encoding="utf-8")
    manager = PluginManager(tmp_path / "host")
    with pytest.raises(ValueError):
        manager.install(source)


def test_enabled_plugin_restores_and_update_preserves_data(tmp_path) -> None:
    host = tmp_path / "host"
    source = tmp_path / "source"
    shutil.copytree(ROOT / "examples" / "plugins" / "reading-list", source)
    manager = PluginManager(host)
    record = manager.install(source)
    manager.permissions.grant(record.manifest.plugin_id, set(record.manifest.permissions))
    manager.enable(record.manifest.plugin_id)
    manager.invoke(record.manifest.plugin_id, "command", {
        "command_id": "save-page",
        "tab": {"url": "https://persist.example", "title": "Persist"},
    })
    manager.shutdown()

    restored = PluginManager(host)
    restored.restore_enabled()
    assert restored.get(record.manifest.plugin_id).enabled is True
    assert restored.invoke(record.manifest.plugin_id, "panel.open", {})[0]["url"] == "https://persist.example"
    restored.shutdown()

    manifest_path = source / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["version"] = "1.1.0"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    updated = PluginManager(host)
    result = updated.update(source)
    assert result.manifest.version == "1.1.0"
    updated.enable(record.manifest.plugin_id)
    assert updated.invoke(record.manifest.plugin_id, "panel.open", {})[0]["url"] == "https://persist.example"
    updated.shutdown()


def test_plugin_crash_loop_disables_only_offending_plugin(tmp_path) -> None:
    source = tmp_path / "crasher"
    source.mkdir()
    manifest = _manifest(id="com.example.crasher", permissions=[])
    (source / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (source / "background.py").write_text(
        "def handle(event, payload, state):\n"
        "    if event == 'activate' or event == 'deactivate': return {}\n"
        "    raise RuntimeError('boom')\n",
        encoding="utf-8",
    )
    manager = PluginManager(tmp_path / "host")
    record = manager.install(source)
    manager.enable(record.manifest.plugin_id)
    for _ in range(3):
        with pytest.raises(PluginRuntimeError):
            manager.invoke(record.manifest.plugin_id, "command", {})
    assert manager.get(record.manifest.plugin_id).enabled is False
    assert manager.get(record.manifest.plugin_id).crash_count == 3


def test_plugin_requiring_future_axiom_is_rejected(tmp_path) -> None:
    source = tmp_path / "future"
    source.mkdir()
    manifest = _manifest(minimum_axiom_version="99.0.0")
    (source / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (source / "background.py").write_text(
        "def handle(event, payload, state): return {}\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="newer ONCA"):
        PluginManager(tmp_path / "host").install(source)


def _runtime(tmp_path, code):
    (tmp_path / "background.py").write_text(code, encoding="utf-8")
    return PluginRuntime(tmp_path, "background.py")


def test_plugin_receives_and_returns_cyrillic_text(tmp_path) -> None:
    runtime = _runtime(
        tmp_path, "def handle(event, payload, state): return [payload['t'], len(payload['t'])]\n",
    )
    try:
        assert runtime.call("command", {"t": "История"}, timeout=10) == ["История", 7]
    finally:
        runtime.stop()


def test_plugin_may_print_more_than_a_pipe_holds(tmp_path) -> None:
    runtime = _runtime(
        tmp_path,
        "print('loading')\n"
        "def handle(event, payload, state):\n"
        "    for _ in range(4000): print('x' * 100)\n"
        "    return 'done'\n",
    )
    try:
        assert runtime.call("command", timeout=10) == "done"
    finally:
        runtime.stop()


def test_corrupt_plugin_output_is_reported_as_a_plugin_error(tmp_path) -> None:
    runtime = _runtime(
        tmp_path,
        "import os\n"
        "def handle(event, payload, state): os.write(1, b'garbage\\n')\n",
    )
    with pytest.raises(PluginRuntimeError, match="invalid response"):
        runtime.call("command", timeout=10)
    assert runtime.running is False
