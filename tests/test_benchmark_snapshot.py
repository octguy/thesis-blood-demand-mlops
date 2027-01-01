import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import benchmark_snapshot as bench  # noqa: E402


def test_isolated_snapshot_and_wrong_content(monkeypatch):
    monkeypatch.setenv("BLOODCAST_STORE_URL", "must-be-ignored")
    monkeypatch.setenv("BLOODCAST_DB", "must-be-ignored")
    monkeypatch.setattr(bench.api, "_SNAPSHOT_CACHE", {("prod", 1): "untouched"})
    result = asyncio.run(bench.measure(bench.SNAPSHOT_DAYS + 1, 2, 4))
    assert result["attempts"] == 4 and result["errors"] == 0
    assert result["first_ms"] > 0 and result["ok_per_s"] > 0
    assert 0 < result["median_ms"] <= result["p95_ms"]
    assert os.environ["BLOODCAST_STORE_URL"] == os.environ["BLOODCAST_DB"] == "must-be-ignored"
    assert bench.api._SNAPSHOT_CACHE == {("prod", 1): "untouched"}

    original = bench.api._issued_snapshot

    def wrong(*args):
        return {**original(*args), "n_scored": -1}

    monkeypatch.setattr(bench.api, "_issued_snapshot", wrong)
    bad = asyncio.run(bench.measure(2, 1, 2))
    assert bad["first_ms"] is None and bad["errors"] == 2 and bad["ok_per_s"] == 0
