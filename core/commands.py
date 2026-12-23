"""Versioned command contribution registry shared by native and plugin features."""

from dataclasses import dataclass, field
import re
from typing import Callable, Iterable


_COMMAND_ID = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")


@dataclass(frozen=True)
class Command:
    command_id: str
    title: str
    handler: Callable[[], None] = field(compare=False, repr=False)
    description: str = ""
    keywords: tuple[str, ...] = ()
    shortcut: str = ""
    source: str = "axiom"


class CommandRegistry:
    def __init__(self) -> None:
        self._commands: dict[str, Command] = {}

    def register(self, command: Command) -> None:
        if not _COMMAND_ID.fullmatch(command.command_id):
            raise ValueError(f"Invalid command id: {command.command_id!r}")
        if not command.title.strip():
            raise ValueError("Command title cannot be empty")
        if command.command_id in self._commands:
            raise ValueError(f"Duplicate command id: {command.command_id}")
        self._commands[command.command_id] = command

    def register_many(self, commands: Iterable[Command]) -> None:
        pending = list(commands)
        ids = [command.command_id for command in pending]
        if len(ids) != len(set(ids)) or any(command_id in self._commands for command_id in ids):
            raise ValueError("Duplicate command id in contribution batch")
        for command in pending:
            if not _COMMAND_ID.fullmatch(command.command_id) or not command.title.strip():
                raise ValueError(f"Invalid command contribution: {command.command_id!r}")
        self._commands.update({command.command_id: command for command in pending})

    def unregister_source(self, source: str) -> int:
        ids = [key for key, value in self._commands.items() if value.source == source]
        for command_id in ids:
            del self._commands[command_id]
        return len(ids)

    def by_source(self, source: str) -> list[Command]:
        """Commands of one source in the order they were registered."""
        return [command for command in self._commands.values() if command.source == source]

    def get(self, command_id: str) -> Command | None:
        return self._commands.get(command_id)

    def all(self) -> list[Command]:
        return sorted(self._commands.values(), key=lambda command: command.title.casefold())

    def search(self, query: str, limit: int = 20) -> list[Command]:
        needle = query.strip().casefold()
        if not needle:
            return self.all()[:limit]

        def score(command: Command) -> tuple[int, str] | None:
            title = command.title.casefold()
            command_id = command.command_id.casefold()
            keywords = " ".join(command.keywords).casefold()
            if title.startswith(needle):
                rank = 0
            elif needle in title:
                rank = 1
            elif needle in keywords:
                rank = 2
            elif needle in command_id:
                rank = 3
            else:
                return None
            return rank, title

        ranked = [(value, command) for command in self._commands.values() if (value := score(command))]
        ranked.sort(key=lambda item: item[0])
        return [command for _, command in ranked[:limit]]

    def execute(self, command_id: str) -> bool:
        command = self._commands.get(command_id)
        if command is None:
            return False
        command.handler()
        return True

