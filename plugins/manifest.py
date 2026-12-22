"""Strict parser for ONCA plugin manifests."""

from dataclasses import dataclass
import json
from pathlib import Path
import re


PLUGIN_ID_RE = re.compile(r"^[a-z][a-z0-9]*(?:\.[a-z][a-z0-9-]*){1,}$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
CONTRIBUTION_ID_RE = re.compile(r"^[a-z][a-z0-9-]*$")
ALLOWED_PERMISSIONS = frozenset({
    "tabs.read", "tabs.write", "history.read", "history.write",
    "bookmarks.read", "bookmarks.write", "downloads.read", "downloads.start",
    "storage.local", "network.hosts", "page.content",
})
MAX_MANIFEST_BYTES = 256_000


@dataclass(frozen=True)
class CommandContribution:
    contribution_id: str
    title: str
    description: str = ""
    shortcut: str = ""


@dataclass(frozen=True)
class PanelContribution:
    contribution_id: str
    title: str


@dataclass(frozen=True)
class PluginContributions:
    commands: tuple[CommandContribution, ...] = ()
    side_panels: tuple[PanelContribution, ...] = ()


@dataclass(frozen=True)
class PluginManifest:
    manifest_version: int
    plugin_id: str
    name: str
    version: str
    description: str
    entrypoint: str
    minimum_axiom_version: str
    permissions: tuple[str, ...]
    optional_permissions: tuple[str, ...]
    contributions: PluginContributions


def _required_text(data: dict, key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Manifest field {key!r} must be non-empty text")
    return value.strip()


def _permissions(data: dict, key: str) -> tuple[str, ...]:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"Manifest field {key!r} must be a string array")
    result = tuple(dict.fromkeys(value))
    unknown = set(result) - ALLOWED_PERMISSIONS
    if unknown:
        raise ValueError(f"Unknown permissions: {', '.join(sorted(unknown))}")
    return result


def _contributions(data: dict) -> PluginContributions:
    raw = data.get("contributes", {})
    if not isinstance(raw, dict):
        raise ValueError("Manifest 'contributes' must be an object")

    def parse_commands() -> tuple[CommandContribution, ...]:
        values = raw.get("commands", [])
        if not isinstance(values, list):
            raise ValueError("contributes.commands must be an array")
        result: list[CommandContribution] = []
        for item in values:
            if not isinstance(item, dict):
                raise ValueError("Command contributions must be objects")
            contribution_id = _required_text(item, "id")
            if not CONTRIBUTION_ID_RE.fullmatch(contribution_id):
                raise ValueError(f"Invalid command contribution id: {contribution_id}")
            result.append(CommandContribution(
                contribution_id,
                _required_text(item, "title"),
                item.get("description", "") if isinstance(item.get("description", ""), str) else "",
                item.get("shortcut", "") if isinstance(item.get("shortcut", ""), str) else "",
            ))
        return tuple(result)

    def parse_panels() -> tuple[PanelContribution, ...]:
        values = raw.get("side_panels", [])
        if not isinstance(values, list):
            raise ValueError("contributes.side_panels must be an array")
        result: list[PanelContribution] = []
        for item in values:
            if not isinstance(item, dict):
                raise ValueError("Panel contributions must be objects")
            contribution_id = _required_text(item, "id")
            if not CONTRIBUTION_ID_RE.fullmatch(contribution_id):
                raise ValueError(f"Invalid panel contribution id: {contribution_id}")
            result.append(PanelContribution(contribution_id, _required_text(item, "title")))
        return tuple(result)

    commands = parse_commands()
    panels = parse_panels()
    ids = [item.contribution_id for item in (*commands, *panels)]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate contribution id")
    return PluginContributions(commands, panels)


def parse_manifest(data: object) -> PluginManifest:
    if not isinstance(data, dict):
        raise ValueError("Plugin manifest root must be an object")
    if data.get("manifest_version") != 1:
        raise ValueError("Only manifest_version 1 is supported")
    plugin_id = _required_text(data, "id")
    if not PLUGIN_ID_RE.fullmatch(plugin_id):
        raise ValueError(f"Invalid plugin id: {plugin_id}")
    version = _required_text(data, "version")
    if not VERSION_RE.fullmatch(version):
        raise ValueError(f"Invalid plugin version: {version}")
    minimum = data.get("minimum_axiom_version", "0.1.0")
    if not isinstance(minimum, str) or not VERSION_RE.fullmatch(minimum):
        raise ValueError("Invalid minimum_axiom_version")
    entrypoint = _required_text(data, "entrypoint")
    entry_path = Path(entrypoint)
    if entry_path.is_absolute() or ".." in entry_path.parts or entry_path.suffix != ".py":
        raise ValueError("Plugin entrypoint must be a relative Python file")
    required = _permissions(data, "permissions")
    optional = _permissions(data, "optional_permissions")
    if set(required) & set(optional):
        raise ValueError("A permission cannot be both required and optional")
    return PluginManifest(
        1, plugin_id, _required_text(data, "name"), version,
        data.get("description", "") if isinstance(data.get("description", ""), str) else "",
        entrypoint, minimum, required, optional, _contributions(data),
    )


def load_manifest(path: str | Path) -> PluginManifest:
    manifest_path = Path(path)
    if manifest_path.stat().st_size > MAX_MANIFEST_BYTES:
        raise ValueError("Plugin manifest exceeds size limit")
    with manifest_path.open("r", encoding="utf-8") as handle:
        return parse_manifest(json.load(handle))
