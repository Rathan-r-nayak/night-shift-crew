"""Unit tests for crash-proof atomic state checkpointing."""

import json
import os
from pathlib import Path

import pytest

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
    assert records[0]["input_tokens"] == 0
    assert records[0]["output_tokens"] == 0
    assert records[0]["tool_calls"] == 0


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
    assert not restarted.is_processed("k2")
    assert not restarted.is_processed("k3")
    assert [r["key"] for r in restarted.all_records()] == ["k1", "k2"]


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("FIXED", True),
        ("TIMED_OUT", False),
        ("FAILED", False),
        ("NO_CHANGES", False),
        ("GUARDRAIL_REJECTED", False),
    ],
)
def test_is_processed_only_true_for_fixed(
    tmp_path: Path, status: str, expected: bool
) -> None:
    store = StateStore(tmp_path / "night_shift_state.json")
    store.record(
        IssueRecord(
            key="issue_x",
            rule="python:S100",
            file_path="pkg/mod.py",
            line=10,
            status=status,
            branch="night-shift/python-S100-issue_x",
            attempts=1,
            duration_sec=1.5,
        )
    )

    assert store.is_processed("issue_x") is expected
    assert len(store.all_records()) == 1


def test_fixed_record_overwrites_earlier_timed_out_record(tmp_path: Path) -> None:
    state_path = tmp_path / "night_shift_state.json"
    store = StateStore(state_path)

    store.record(
        IssueRecord(
            key="retry_key",
            rule="python:S100",
            file_path="pkg/mod.py",
            line=12,
            status="TIMED_OUT",
            branch="night-shift/python-S100-retry_key",
            attempts=2,
            duration_sec=180.0,
            error="Tirion timed out after 180s.",
        )
    )
    assert not store.is_processed("retry_key")

    store.record(
        IssueRecord(
            key="retry_key",
            rule="python:S100",
            file_path="pkg/mod.py",
            line=12,
            status="FIXED",
            branch="night-shift/python-S100-retry_key",
            attempts=1,
            duration_sec=12.4,
            diff="--- a/pkg/mod.py\n+++ b/pkg/mod.py\n",
        )
    )

    restarted = StateStore(state_path)
    records = restarted.all_records()
    assert restarted.is_processed("retry_key")
    assert len(records) == 1
    assert records[0]["status"] == "FIXED"
    assert records[0]["error"] == ""
    assert records[0]["attempts"] == 1
    assert records[0]["diff"] == "--- a/pkg/mod.py\n+++ b/pkg/mod.py\n"
