"""Devices that sync at the same moment must never lose each other's data."""

import json
import random
import time

import pytest

from syncing.drive import LEGACY_FILENAME
from syncing.engine import (
    SyncEngine, SyncStateStore, combine_versions, empty_document,
)
from syncing.versions import RETENTION_SECONDS, find_heads
from tests.fake_drive import FakeTransport


class _MemoryState(SyncStateStore):
    """State without a disk; files are covered by the other sync tests."""

    def __init__(self) -> None:
        super().__init__("unused")
        self._text = "{}"

    def load(self) -> dict:
        return json.loads(self._text)

    def save(self, value: dict) -> None:
        self._text = json.dumps(value)


class _Device:
    """A minimal browser that holds only root bookmarks."""

    def __init__(self, name, transport) -> None:
        self.name = name
        self.urls: set[str] = set()
        self.engine = SyncEngine(_MemoryState(), transport)

    def document(self) -> dict:
        return {**empty_document(), "bookmarks": [
            {"type": "url", "url": url, "title": ""} for url in sorted(self.urls)
        ], "devices": {self.engine.state.device_id(): {
            "name": self.name, "last_seen": 1.0, "tabs": [],
        }}}

    def sync(self, applied: bool = True) -> dict:
        outcome = self.engine.sync(self.document())
        if applied:
            self.urls = {item["url"] for item in outcome.document["bookmarks"]}
            self.engine.commit(outcome)
        return outcome.document


@pytest.fixture(autouse=True)
def stopped_clock(monkeypatch):
    """The system clock may stand still or go back; write numbers must not."""
    monkeypatch.setattr(time, "time_ns", lambda: 1_790_000_000_000_000_000)


@pytest.fixture
def transport():
    return FakeTransport()


@pytest.fixture
def devices(transport):
    return [_Device(name, transport) for name in ("a", "b", "c")]


def _sync_together(transport, first, second) -> None:
    """Let *second* finish a whole sync between the read and write of *first*."""
    transport.drive.before_create = second.sync
    first.sync()


def test_simultaneous_syncs_keep_changes_from_both_devices(transport, devices) -> None:
    first, second, _ = devices
    first.urls = {"https://shared.example", "https://old.example"}
    first.sync()
    second.sync()

    first.urls = {"https://shared.example", "https://first.example"}
    second.urls |= {"https://second.example"}
    _sync_together(transport, first, second)
    assert len(find_heads(transport.list_versions())) == 2

    second.sync()
    document = first.sync()

    expected = {
        "https://shared.example", "https://first.example", "https://second.example",
    }
    assert first.urls == second.urls == expected
    assert {item["name"] for item in document["devices"].values()} == {"a", "b"}
    assert len(find_heads(transport.list_versions())) == 1


def test_two_devices_may_run_their_very_first_sync_together(transport, devices) -> None:
    first, second, _ = devices
    first.urls = {"https://first.example"}
    second.urls = {"https://second.example"}
    _sync_together(transport, first, second)
    second.sync()
    first.sync()

    assert first.urls == second.urls == {"https://first.example", "https://second.example"}


def test_other_device_repairs_a_conflict_if_the_writer_disappears(
    transport, devices,
) -> None:
    first, second, _ = devices
    second.urls = {"https://second.example"}
    transport.drive.before_create = second.sync
    first.urls = {"https://first.example"}
    first.sync(applied=False)

    second.sync()

    assert second.urls == {"https://first.example", "https://second.example"}


def test_own_write_missing_from_the_file_list_is_not_a_deletion(
    transport, devices,
) -> None:
    first, _, _ = devices
    first.sync()
    first.urls = {"https://new.example"}
    first.sync()
    newest = list(transport.drive.files)[-1]
    transport.drive.unlisted.add(newest)

    first.sync()
    assert first.urls == {"https://new.example"}

    transport.drive.unlisted.clear()
    first.sync()
    assert first.urls == {"https://new.example"}


def test_old_versions_are_removed_after_the_retention_time(transport, devices) -> None:
    first, second, _ = devices
    first.urls = {"https://kept.example"}
    for _ in range(10):
        first.sync()
        second.sync()
    assert len(transport.drive.files) == 20

    transport.drive.now += RETENTION_SECONDS
    first.sync()
    first.sync()

    assert len(transport.drive.files) <= 3
    assert second.sync()["bookmarks"][0]["url"] == "https://kept.example"


def test_document_from_an_earlier_build_is_read(transport, devices) -> None:
    legacy = {**empty_document(), "bookmarks": [
        {"type": "url", "url": "https://legacy.example", "title": ""},
    ]}
    del legacy["clock"]
    transport.drive.add(json.dumps(legacy).encode(), name=LEGACY_FILENAME)
    first, _, _ = devices
    first.urls = {"https://first.example"}
    first.sync()

    assert first.urls == {"https://legacy.example", "https://first.example"}


def test_combining_versions_keeps_the_fresh_entry_of_each_device() -> None:
    def document(**tabs):
        return {**empty_document(), "devices": {
            name: {"name": name, "last_seen": seen, "tabs": []}
            for name, seen in tabs.items()
        }}

    combined = combine_versions(
        document(a=1.0, b=1.0), document(a=2.0, b=1.0), document(a=1.0, b=3.0, c=4.0),
    )

    assert {name: item["last_seen"] for name, item in combined["devices"].items()} == {
        "a": 2.0, "b": 3.0, "c": 4.0,
    }


@pytest.mark.parametrize("seed", range(40))
def test_random_schedules_converge_without_losing_bookmarks(
    seed, transport, devices,
) -> None:
    rng = random.Random(seed)
    drive = transport.drive
    deleted: set[str] = set()
    added: set[str] = set()

    for step in range(40):
        device = rng.choice(devices)
        if rng.random() < 0.5:
            url = f"https://{device.name}{step}.example"
            device.urls.add(url)
            added.add(url)
        elif device.urls and rng.random() < 0.4:
            url = rng.choice(sorted(device.urls))
            device.urls.discard(url)
            deleted.add(url)
        if rng.random() < 0.5:
            other = rng.choice([item for item in devices if item is not device])
            drive.before_create = other.sync
        drive.unlisted = {
            file_id for file_id in list(drive.files)[-2:] if rng.random() < 0.2
        }
        drive.now += rng.choice([1, 60, RETENTION_SECONDS])
        device.sync(applied=rng.random() < 0.85)

    drive.unlisted.clear()
    for device in devices * 2:
        device.sync()

    assert devices[0].urls == devices[1].urls == devices[2].urls
    assert added - deleted <= devices[0].urls
