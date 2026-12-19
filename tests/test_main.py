"""Unit tests for main CLI helpers and run-ID resolution."""

import importlib
from pathlib import Path

import pytest

main_mod = importlib.import_module("night_shift_crew.main")


@pytest.mark.parametrize("run_id", ["20261219_220000", "demo-run_1", "A1"])
def test_validate_run_id_accepts_safe_ids(run_id: str) -> None:
    assert main_mod.validate_run_id(run_id) == run_id


@pytest.mark.parametrize(
    "run_id",
    [
        "",
        "   ",
        "../evil",
        "runs/sub",
        "bad\nid",
        "bad\rid",
        ".hidden",
        "with space",
    ],
)
def test_validate_run_id_rejects_unsafe_ids(run_id: str) -> None:
    with pytest.raises(ValueError):
        main_mod.validate_run_id(run_id)


def test_sanitize_log_strips_newlines() -> None:
    assert main_mod.sanitize_log("ok\r\nforged entry\nnext") == "okforged entrynext"


def test_resolve_run_id_new_mode_creates_active_run_file(tmp_path: Path) -> None:
    active_file = tmp_path / "state" / "active_run.txt"

    run_id, mode = main_mod.resolve_run_id(None, active_file)

    assert mode == "new"
    assert main_mod.validate_run_id(run_id) == run_id
    assert active_file.read_text(encoding="utf-8").strip() == run_id


def test_resolve_run_id_resumed_mode_reads_active_run_file(tmp_path: Path) -> None:
    active_file = tmp_path / "state" / "active_run.txt"
    active_file.parent.mkdir(parents=True)
    active_file.write_text("20261219_031437\n", encoding="utf-8")

    run_id, mode = main_mod.resolve_run_id(None, active_file)

    assert (run_id, mode) == ("20261219_031437", "resumed")


def test_resolve_run_id_explicit_mode_overrides_active_run_file(tmp_path: Path) -> None:
    active_file = tmp_path / "state" / "active_run.txt"
    active_file.parent.mkdir(parents=True)
    active_file.write_text("existing_run", encoding="utf-8")

    run_id, mode = main_mod.resolve_run_id("custom-run_9", active_file)

    assert (run_id, mode) == ("custom-run_9", "explicit")
    assert active_file.read_text(encoding="utf-8") == "existing_run"
