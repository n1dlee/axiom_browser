import pytest
import time

from core.commands import Command, CommandRegistry


def test_command_registry_search_and_execute() -> None:
    called: list[str] = []
    registry = CommandRegistry()
    registry.register(Command("tabs.new", "New tab", lambda: called.append("new"), keywords=("open",)))
    registry.register(Command("history.open", "Show history", lambda: None))

    assert [command.command_id for command in registry.search("new")] == ["tabs.new"]
    assert [command.command_id for command in registry.search("open")] == [
        "tabs.new",
        "history.open",
    ]
    assert registry.execute("tabs.new") is True
    assert called == ["new"]
    assert registry.execute("missing") is False


def test_command_registry_rejects_invalid_and_duplicate_ids() -> None:
    registry = CommandRegistry()
    registry.register(Command("tabs.new", "New tab", lambda: None))
    with pytest.raises(ValueError):
        registry.register(Command("tabs.new", "Duplicate", lambda: None))
    with pytest.raises(ValueError):
        registry.register(Command("Invalid ID", "Invalid", lambda: None))


def test_unregister_source_removes_only_its_commands() -> None:
    registry = CommandRegistry()
    registry.register(Command("native.one", "Native", lambda: None))
    registry.register(Command("plugin.one", "Plugin", lambda: None, source="plugin.demo"))
    assert registry.unregister_source("plugin.demo") == 1
    assert registry.get("native.one") is not None
    assert registry.get("plugin.one") is None


def test_command_search_remains_responsive_with_plugin_scale() -> None:
    registry = CommandRegistry()
    registry.register_many(
        Command(f"plugin.command-{index}", f"Plugin command {index}", lambda: None)
        for index in range(2000)
    )
    started = time.perf_counter()
    result = registry.search("command 1999")
    elapsed = time.perf_counter() - started
    assert result[0].command_id == "plugin.command-1999"
    assert elapsed < 0.5
