"""Unit tests for crash-proof atomic state checkpointing."""

import json
import os
from pathlib import Path

from night_shift_crew.state import IssueRecord, StateStore


def test_atomic_save_uses_tmp_fsync_and_replace(tmp_path: Path, monkeypatch) -> None:
    state_path = tmp_path / "night_shift_state.json"
    store = StateStore(state_path)

    fsync_calls: list[int] = []
    replace_calls: list[tuple[str, str]] = []
    real_fsync = os.fsync
    real_replace = os.replace

    def spy_fsync(fd: int) -> None:
        fsync_calls.append(fd)
        real_fsync(fd)

    def spy_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        replace_calls.append((Path(src).name, Path(dst).name))
        real_replace(src, dst)

    monkeypatch.setattr("night_shift_crew.state.os.fsync", spy_fsync)
    monkeypatch.setattr("night_shift_crew.state.os.replace", spy_replace)

    store.record(
        IssueRecord(
            key="issue_1",
            rule="python:S100",
            file_path="pkg/mod.py",
            line=10,
            status="FIXED",
            branch="night-shift/python-S100-issue_1",
            attempts=1,
            duration_sec=2.5,
            diff="--- a/pkg/mod.py\n+++ b/pkg/mod.py\n@@ -1 +1 @@\n-a = 1\n+a = 2\n",
            test_runner="pytest -q",
        )
    )

    assert len(fsync_calls) == 1
    assert replace_calls == [("night_shift_state.json.tmp", "night_shift_state.json")]
    assert state_path.exists()
    assert not (tmp_path / "night_shift_state.json.tmp").exists()


def test_load_legacy_records_defaults_optional_fields(tmp_path: Path) -> None:
    state_path = tmp_path / "night_shift_state.json"
    legacy_payload = {
        "legacy_1": {
            "key": "legacy_1",
            "rule": "python:S5779",
            "file_path": "pkg/old.py",
            "line": 42,
            "status": "FIXED",
            "branch": "night-shift/python-S5779-legacy_1",
            "attempts": 1,
            "duration_sec": 7.1,
            "error": "",
            "pr_url": "",
            "timestamp": "2026-12-19T03:00:00+05:30",
        }
    }
    state_path.write_text(json.dumps(legacy_payload), encoding="utf-8")

    store = StateStore(state_path)
    records = store.all_records()

    assert len(records) == 1
    assert records[0]["key"] == "legacy_1"
    assert records[0]["diff"] == ""
    assert records[0]["test_runner"] == ""


def test_persistence_across_restarts(tmp_path: Path) -> None:
    state_path = tmp_path / "night_shift_state.json"
    first = StateStore(state_path)
    assert not first.is_processed("k1")
    assert first.all_records() == []

    first.record(
        IssueRecord(
            key="k1",
            rule="python:S100",
            file_path="a.py",
            line=1,
            status="FIXED",
            branch="night-shift/python-S100-k1",
            attempts=1,
            duration_sec=1.2,
        )
    )
    first.record(
        IssueRecord(
            key="k2",
            rule="python:S200",
            file_path="b.py",
            line=2,
            status="GUARDRAIL_REJECTED",
            branch="night-shift/python-S200-k2",
            attempts=2,
            duration_sec=3.4,
            error="Blast-radius violation",
        )
    )

    restarted = StateStore(state_path)
    assert restarted.is_processed("k1")
    assert restarted.is_processed("k2")
    assert not restarted.is_processed("k3")
    assert [r["key"] for r in restarted.all_records()] == ["k1", "k2"]
