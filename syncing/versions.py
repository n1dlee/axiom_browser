"""Ancestry of the immutable sync files kept in Google Drive.

Drive offers no conditional update, so two devices writing one file could
silently overwrite each other. Every sync therefore creates a new file that
names the versions it was built from. Simultaneous syncs leave several heads
side by side, and the next sync merges them.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

# How long a superseded version stays available as a common ancestor for a
# device that was still syncing when the newer version appeared.
RETENTION_SECONDS = 15 * 60


@dataclass(frozen=True)
class Version:
    file_id: str
    created_at: float
    parents: tuple[str, ...] = ()


def find_heads(versions: Iterable[Version]) -> list[Version]:
    """Return versions nothing was built on yet, oldest first."""
    known = list(versions)
    superseded = {parent for version in known for parent in version.parents}
    return sorted(
        (version for version in known if version.file_id not in superseded),
        key=lambda version: (version.created_at, version.file_id),
    )


def common_ancestor(
    versions: Iterable[Version], heads: Iterable[Version],
) -> Version | None:
    """Return the newest listed version that every head descends from."""
    by_id = {version.file_id: version for version in versions}
    shared = set(by_id)
    for head in heads:
        shared &= _ancestors(by_id, head)
    return max(
        (by_id[file_id] for file_id in shared),
        key=lambda version: (version.created_at, version.file_id),
        default=None,
    )


def _ancestors(by_id: dict[str, Version], head: Version) -> set[str]:
    found: set[str] = set()
    pending = list(head.parents)
    while pending:
        file_id = pending.pop()
        if file_id in by_id and file_id not in found:
            found.add(file_id)
            pending.extend(by_id[file_id].parents)
    return found


def outdated_versions(versions: Iterable[Version]) -> list[str]:
    """Return removable file ids, ancestors first.

    The order matters: a version whose successor disappeared before it would
    look like a head again. Age is measured with Drive's own clock.
    """
    known = sorted(versions, key=lambda version: (version.created_at, version.file_id))
    if not known:
        return []
    superseded_at: dict[str, float] = {}
    for version in known:
        for parent in version.parents:
            superseded_at.setdefault(parent, version.created_at)
    deadline = known[-1].created_at - RETENTION_SECONDS
    return [
        version.file_id for version in known
        if superseded_at.get(version.file_id, float("inf")) <= deadline
    ]
