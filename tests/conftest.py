import sys
from pathlib import Path

# Make the package importable without installing it.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


import pytest


@pytest.fixture(autouse=True)
def _no_link_backfill(monkeypatch):
    """The one-time link catch-up makes extra odds calls; tests that want it switch it on."""
    from nba_tracker import props
    pass


@pytest.fixture(autouse=True)
def _own_request_count(tmp_path_factory, monkeypatch):
    """Tests never touch the real request count, and never leave an answer a real data step could pick up."""
    from nba_tracker import bulk
    monkeypatch.setattr(bulk, "USAGE", tmp_path_factory.mktemp("usage") / "usage.json")
    monkeypatch.delenv("DIME_BULK_CACHE", raising=False)
