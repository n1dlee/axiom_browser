"""Keep the test suite away from the developer's real browser profile."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def isolated_profile(tmp_path_factory, monkeypatch):
    root = tmp_path_factory.mktemp("profile")
    monkeypatch.setenv("APPDATA", str(root / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(root / "local"))
