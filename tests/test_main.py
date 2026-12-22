"""Unit tests for main CLI helpers and run-ID resolution."""

import importlib
import json
import logging
from pathlib import Path
import subprocess
import sys

import pytest

from night_shift_crew.agents.scanner_agent import SonarIssue
from night_shift_crew.agents.verifier_agent import recover_and_prepare_repo
from night_shift_crew.state import IssueRecord, StateStore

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


def test_resolve_run_id_new_run_ignores_and_overwrites_stale_active_run_file(tmp_path: Path) -> None:
    active_file = tmp_path / "state" / "active_run.txt"
    active_file.parent.mkdir(parents=True)
    active_file.write_text("20261219_031437\n", encoding="utf-8")

    run_id, mode = main_mod.resolve_run_id(None, active_file, new_run=True)

    assert mode == "new"
    assert run_id != "20261219_031437"
    assert main_mod.validate_run_id(run_id) == run_id
    assert active_file.read_text(encoding="utf-8").strip() == run_id


@pytest.mark.parametrize(
    ("explicit_run_id", "resume_run_id"),
    [
        ("custom-run_1", None),
        (None, "custom-run_2"),
    ],
)
def test_resolve_run_id_new_run_rejects_explicit_or_resume(
    tmp_path: Path,
    explicit_run_id: str | None,
    resume_run_id: str | None,
) -> None:
    active_file = tmp_path / "state" / "active_run.txt"
    with pytest.raises(ValueError, match="cannot be combined"):
        main_mod.resolve_run_id(
            explicit_run_id,
            active_file,
            resume_run_id=resume_run_id,
            new_run=True,
        )


def _setup_polling_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: list[str]) -> dict:
    target = tmp_path / "target"
    (target / ".git").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["night-shift-crew", "--target", str(target), *args])
    monkeypatch.setattr(main_mod, "load_dotenv", lambda: None)
    monkeypatch.setattr(main_mod, "configure_logging", lambda _path: None)
    monkeypatch.setattr(main_mod, "recover_and_prepare_repo", lambda _repo, branch, **_kw: branch)
    monkeypatch.setattr(main_mod, "send_slack_summary", lambda *a, **kw: False)
    monkeypatch.setattr(main_mod, "write_morning_report", lambda *a, **kw: None)

    clock = {"now": 0.0}
    sleeps: list[int] = []

    def fake_monotonic() -> float:
        return clock["now"]

    def fake_sleep(seconds: float) -> None:
        sleeps.append(int(seconds))
        clock["now"] += seconds

    monkeypatch.setattr(main_mod.time, "monotonic", fake_monotonic)
    monkeypatch.setattr(main_mod.time, "sleep", fake_sleep)
    return {"clock": clock, "sleeps": sleeps}


def test_polling_fetch_failure_logs_warning_sleeps_and_continues(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    env = _setup_polling_env(
        tmp_path,
        monkeypatch,
        ["--max-hours", "0.05", "--poll-interval", "60", "--max-issues", "5"],
    )
    fetch_calls = 0

    def flaky_fetch(_project: str, limit: int = 50) -> list[SonarIssue]:
        nonlocal fetch_calls
        fetch_calls += 1
        if fetch_calls == 1:
            raise ConnectionError("wifi outage")
        return []

    monkeypatch.setattr(main_mod, "fetch_open_python_issues", flaky_fetch)

    with caplog.at_level(logging.INFO, logger=main_mod.__name__):
        main_mod.main()

    # max_hours=0.05 -> 180s deadline; poll_interval=60s -> 3 polls at t=0, 60, 120
    assert fetch_calls == 3
    assert env["sleeps"] == [60, 60, 60]
    assert any(
        r.levelno == logging.WARNING and "wifi outage" in r.getMessage()
        for r in caplog.records
    )


def test_polling_empty_pending_logs_standby_heartbeat_until_deadline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    env = _setup_polling_env(
        tmp_path,
        monkeypatch,
        ["--max-hours", "0.05", "--poll-interval", "70", "--max-issues", "5"],
    )
    fetch_calls = 0

    def empty_fetch(_project: str, limit: int = 50) -> list[SonarIssue]:
        nonlocal fetch_calls
        fetch_calls += 1
        return []

    monkeypatch.setattr(main_mod, "fetch_open_python_issues", empty_fetch)

    with caplog.at_level(logging.INFO, logger=main_mod.__name__):
        main_mod.main()

    # max_hours=0.05 -> 180s deadline; sleeps should be 70, 70, 40 (clamped to remaining)
    assert fetch_calls == 3
    assert env["sleeps"] == [70, 70, 40]
    heartbeats = [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.INFO and "Standby heartbeat" in r.getMessage()
    ]
    assert len(heartbeats) == 3
    assert "next poll in 70s (remaining shift: 3m)" in heartbeats[0]
    assert "next poll in 40s (remaining shift: 0m)" in heartbeats[2]


def test_polling_stays_alive_after_max_issues_reached(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    env = _setup_polling_env(
        tmp_path,
        monkeypatch,
        ["--max-hours", "0.05", "--poll-interval", "60", "--max-issues", "1"],
    )
    issue = SonarIssue("k_one", "a.py", 1, "python:S100", "msg", "MAJOR")
    fetch_calls = 0
    process_calls = 0

    def fake_fetch(_project: str, limit: int = 50) -> list[SonarIssue]:
        nonlocal fetch_calls
        fetch_calls += 1
        return [issue]

    def fake_process(**_kwargs) -> IssueRecord:
        nonlocal process_calls
        process_calls += 1
        return IssueRecord(
            key=issue.key,
            rule=issue.rule,
            file_path=issue.file_path,
            line=issue.line,
            status="FIXED",
            branch=issue.branch_name,
            attempts=1,
            duration_sec=1.0,
        )

    monkeypatch.setattr(main_mod, "fetch_open_python_issues", fake_fetch)
    monkeypatch.setattr(main_mod, "process_issue", fake_process)

    with caplog.at_level(logging.INFO, logger=main_mod.__name__):
        main_mod.main()

    assert process_calls == 1
    assert fetch_calls == 1
    assert env["sleeps"] == [60, 60, 60]
    heartbeats = [
        r.getMessage()
        for r in caplog.records
        if "Standby heartbeat" in r.getMessage()
    ]
    assert len(heartbeats) == 3


def test_process_issue_unexpected_error_rolls_back_and_continues(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _setup_polling_env(
        tmp_path,
        monkeypatch,
        ["--max-hours", "0.05", "--poll-interval", "0", "--max-issues", "5"],
    )
    bad = SonarIssue("k_bad", "a.py", 1, "python:S100", "bad", "BLOCKER")
    good = SonarIssue("k_good", "b.py", 2, "python:S200", "good", "MAJOR")
    rollbacks: list[str] = []
    attempted_order: list[str] = []

    monkeypatch.setattr(main_mod, "fetch_open_python_issues", lambda *_a, **_kw: [bad, good])
    monkeypatch.setattr(
        main_mod,
        "rollback_branch",
        lambda _repo, _base, branch: rollbacks.append(branch),
    )

    def fake_process(**kwargs) -> IssueRecord:
        issue: SonarIssue = kwargs["issue"]
        attempted_order.append(issue.key)
        if issue.key == "k_bad":
            raise RuntimeError("boom")
        return IssueRecord(
            key=issue.key,
            rule=issue.rule,
            file_path=issue.file_path,
            line=issue.line,
            status="FIXED",
            branch=issue.branch_name,
            attempts=1,
            duration_sec=1.0,
        )

    monkeypatch.setattr(main_mod, "process_issue", fake_process)

    with caplog.at_level(logging.ERROR, logger=main_mod.__name__):
        main_mod.main()

    assert attempted_order == ["k_bad", "k_good"]
    assert rollbacks == [bad.branch_name]
    assert any("Unexpected error processing issue k_bad" in r.getMessage() for r in caplog.records)


def test_process_issue_accumulates_metrics_across_attempts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    issue = SonarIssue("k_tok", "a.py", 5, "python:S100", "msg", "MAJOR")
    attempt_calls = 0

    monkeypatch.setattr(main_mod, "checkout_fresh_branch", lambda *_a, **_kw: None)
    monkeypatch.setattr(main_mod, "run_cmd", lambda *_a, **_kw: subprocess.CompletedProcess([], 0, "", ""))
    monkeypatch.setattr(main_mod, "has_changes", lambda *_a, **_kw: (True, False))
    monkeypatch.setattr(main_mod, "check_diff_guardrails", lambda *_a, **_kw: (True, ""))
    monkeypatch.setattr(main_mod, "run_pytest", lambda *_a, **_kw: (True, "ok"))
    monkeypatch.setattr(main_mod, "capture_diff", lambda *_a, **_kw: "+x = 2\n")
    monkeypatch.setattr(main_mod, "commit_and_publish", lambda *_a, **_kw: "")

    def fake_tirion(*_a, **_kw) -> subprocess.CompletedProcess:
        nonlocal attempt_calls
        attempt_calls += 1
        if attempt_calls == 1:
            raise subprocess.TimeoutExpired(
                cmd=["tirion"],
                timeout=120,
                stderr=(
                    "tirion: cancelled after 1m 59s · 20 tool calls · 13 failed · "
                    "1 file · qwen3.5:9b · 320,430 input and 5,198 output tokens · $0.00"
                ),
            )
        return subprocess.CompletedProcess(
            args=["tirion"],
            returncode=0,
            stdout="",
            stderr=(
                "tirion: completed in 58s · 4 tool calls · 1 file · "
                "qwen3.5:9b · 62,289 input and 496 output tokens · $0.00"
            ),
        )

    monkeypatch.setattr(main_mod, "run_tirion_fix", fake_tirion)

    rec = main_mod.process_issue(
        repo=tmp_path,
        base_branch="main",
        issue=issue,
        max_retries=1,
        push=False,
        create_pr=False,
    )

    assert rec.status == "FIXED"
    assert rec.attempts == 2
    assert rec.input_tokens == 382719
    assert rec.output_tokens == 5694
    assert rec.tool_calls == 24


def test_process_issue_parses_metrics_from_stdout_and_timeout_stdout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    issue = SonarIssue("k_out", "a.py", 5, "python:S100", "msg", "MAJOR")
    attempt_calls = 0

    monkeypatch.setattr(main_mod, "checkout_fresh_branch", lambda *_a, **_kw: None)
    monkeypatch.setattr(main_mod, "run_cmd", lambda *_a, **_kw: subprocess.CompletedProcess([], 0, "", ""))
    monkeypatch.setattr(main_mod, "has_changes", lambda *_a, **_kw: (True, False))
    monkeypatch.setattr(main_mod, "check_diff_guardrails", lambda *_a, **_kw: (True, ""))
    monkeypatch.setattr(main_mod, "run_pytest", lambda *_a, **_kw: (True, "ok"))
    monkeypatch.setattr(main_mod, "capture_diff", lambda *_a, **_kw: "+x = 2\n")
    monkeypatch.setattr(main_mod, "commit_and_publish", lambda *_a, **_kw: "")

    def fake_tirion(*_a, **_kw) -> subprocess.CompletedProcess:
        nonlocal attempt_calls
        attempt_calls += 1
        if attempt_calls == 1:
            raise subprocess.TimeoutExpired(
                cmd=["omega"],
                timeout=120,
                output="\x1b[33m10,000 input and 250 output tokens · 2 tool calls\x1b[0m",
                stderr="",
            )
        return subprocess.CompletedProcess(
            args=["omega"],
            returncode=0,
            stdout="\x1b[32m25,000 input and 750 output tokens · 5 tool calls\x1b[0m",
            stderr="",
        )

    monkeypatch.setattr(main_mod, "run_tirion_fix", fake_tirion)

    rec = main_mod.process_issue(
        repo=tmp_path,
        base_branch="main",
        issue=issue,
        max_retries=1,
        push=False,
        create_pr=False,
    )

    assert rec.status == "FIXED"
    assert rec.input_tokens == 35000
    assert rec.output_tokens == 1000
    assert rec.tool_calls == 7


def test_main_cleans_up_active_pid_file_when_shift_completes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup_polling_env(
        tmp_path,
        monkeypatch,
        ["--max-hours", "0.05", "--poll-interval", "0", "--max-issues", "5"],
    )
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    pid_file = state_dir / "active_pid.txt"
    pid_file.write_text("12345\n", encoding="utf-8")

    monkeypatch.setattr(main_mod, "fetch_open_python_issues", lambda *_a, **_kw: [])

    main_mod.main()

    assert not (state_dir / "active_run.txt").exists()
    assert not pid_file.exists()


def test_resume_reuses_run_id_logs_banner_skips_fixed_and_filters_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    run_id = "20261220_190000"
    _setup_polling_env(
        tmp_path,
        monkeypatch,
        ["--resume", run_id, "--max-hours", "0.05", "--poll-interval", "0", "--max-issues", "5"],
    )
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    (state_dir / "active_pid.txt").write_text("55555\n", encoding="utf-8")
    (state_dir / "last_config.json").write_text(
        json.dumps({"target": str(tmp_path / "target"), "project": "demo"}),
        encoding="utf-8",
    )

    store = StateStore(state_dir / "night_shift_state.json")
    store.record(
        IssueRecord(
            key="k_done",
            rule="python:S100",
            file_path="a.py",
            line=1,
            status="FIXED",
            branch="night-shift/python-S100-k_done",
            attempts=1,
            duration_sec=1.0,
            last_run_id=run_id,
        )
    )
    store.record(
        IssueRecord(
            key="k_other",
            rule="python:S200",
            file_path="old.py",
            line=2,
            status="FIXED",
            branch="night-shift/python-S200-k_other",
            attempts=1,
            duration_sec=1.0,
            last_run_id="20261219_000000",
        )
    )

    done_issue = SonarIssue("k_done", "a.py", 1, "python:S100", "already fixed", "MAJOR")
    new_issue = SonarIssue("k_new", "b.py", 2, "python:S300", "new fix", "MAJOR")
    recover_flags: list[bool] = []
    processed_keys: list[tuple[str, str]] = []
    report_calls: list[tuple[Path, list[str], str]] = []

    monkeypatch.setattr(
        main_mod,
        "recover_and_prepare_repo",
        lambda _repo, branch, force_clean=False: (recover_flags.append(force_clean), branch)[1],
    )
    monkeypatch.setattr(main_mod, "fetch_open_python_issues", lambda *_a, **_kw: [done_issue, new_issue])

    def fake_process(**kwargs) -> IssueRecord:
        issue: SonarIssue = kwargs["issue"]
        processed_keys.append((issue.key, kwargs.get("run_id", "")))
        return IssueRecord(
            key=issue.key,
            rule=issue.rule,
            file_path=issue.file_path,
            line=issue.line,
            status="FIXED",
            branch=issue.branch_name,
            attempts=1,
            duration_sec=1.0,
            last_run_id=kwargs.get("run_id", ""),
        )

    def fake_write_report(records: list[dict], path: Path, _project: str, run_id: str = "", **_kw) -> None:
        report_calls.append((path, [r["key"] for r in records], run_id))

    monkeypatch.setattr(main_mod, "process_issue", fake_process)
    monkeypatch.setattr(main_mod, "write_morning_report", fake_write_report)

    with caplog.at_level(logging.INFO, logger=main_mod.__name__):
        main_mod.main()

    assert recover_flags == [True]
    assert processed_keys == [("k_new", run_id)]
    assert any(
        f"=== RESUMING RUN {run_id} (skipping 2 already-processed issues) ===" in r.getMessage()
        for r in caplog.records
    )

    # Snapshot contains pre-crash + post-resume issues for this run only
    snapshot = json.loads((tmp_path / "runs" / run_id / "state_snapshot.json").read_text(encoding="utf-8"))
    assert sorted(snapshot.keys()) == ["k_done", "k_new"]
    assert snapshot["k_new"]["last_run_id"] == run_id

    # Config copied into run dir
    assert (tmp_path / "runs" / run_id / "config.json").exists()

    # Morning report generated once at completion (2 paths), filtered to run_id
    assert len(report_calls) == 2
    for _path, keys, rid in report_calls:
        assert sorted(keys) == ["k_done", "k_new"]
        assert rid == run_id

    assert not (state_dir / "active_run.txt").exists()
    assert not (state_dir / "active_pid.txt").exists()


def test_per_issue_checkpoint_persists_snapshot_on_interrupt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup_polling_env(
        tmp_path,
        monkeypatch,
        ["--run-id", "20261220_200000", "--max-hours", "0.05", "--poll-interval", "0", "--max-issues", "5"],
    )
    first = SonarIssue("k_first", "a.py", 1, "python:S100", "first", "BLOCKER")
    second = SonarIssue("k_second", "b.py", 2, "python:S200", "second", "MAJOR")
    report_called = False

    monkeypatch.setattr(main_mod, "fetch_open_python_issues", lambda *_a, **_kw: [first, second])

    def fake_process(**kwargs) -> IssueRecord:
        issue: SonarIssue = kwargs["issue"]
        if issue.key == "k_second":
            raise KeyboardInterrupt("simulated SIGKILL/interrupt")
        return IssueRecord(
            key=issue.key,
            rule=issue.rule,
            file_path=issue.file_path,
            line=issue.line,
            status="FIXED",
            branch=issue.branch_name,
            attempts=1,
            duration_sec=1.0,
        )

    def fake_write_report(*_a, **_kw) -> None:
        nonlocal report_called
        report_called = True

    monkeypatch.setattr(main_mod, "process_issue", fake_process)
    monkeypatch.setattr(main_mod, "write_morning_report", fake_write_report)

    with pytest.raises(KeyboardInterrupt):
        main_mod.main()

    snapshot_path = tmp_path / "runs" / "20261220_200000" / "state_snapshot.json"
    assert snapshot_path.exists()
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    assert list(snapshot.keys()) == ["k_first"]
    assert snapshot["k_first"]["last_run_id"] == "20261220_200000"
    assert report_called is False


def test_recover_and_prepare_repo_force_clean_resets_dirty_base_branch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []

    def fake_run_cmd(cmd: list[str], cwd: Path, check: bool = False, **_kw):
        calls.append(cmd)
        if cmd[:3] == ["git", "rev-parse", "--abbrev-ref"]:
            return subprocess.CompletedProcess(cmd, 0, "master\n", "")
        if cmd[:3] == ["git", "status", "--porcelain"]:
            return subprocess.CompletedProcess(cmd, 0, " M app.py\n", "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr("night_shift_crew.agents.verifier_agent.run_cmd", fake_run_cmd)

    assert recover_and_prepare_repo(tmp_path, "master", force_clean=True) == "master"
    assert ["git", "reset", "--hard"] in calls
    assert ["git", "clean", "-fd"] in calls
    assert ["git", "checkout", "master"] in calls


def test_resume_skips_failed_issue_from_same_run_but_retries_older_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    run_id = "20261220_213000"
    _setup_polling_env(
        tmp_path,
        monkeypatch,
        ["--resume", run_id, "--max-hours", "0.05", "--poll-interval", "0", "--max-issues", "5"],
    )
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    store = StateStore(state_dir / "night_shift_state.json")
    store.record(
        IssueRecord(
            key="k_fixed_old",
            rule="python:S100",
            file_path="a.py",
            line=1,
            status="FIXED",
            branch="night-shift/python-S100-k_fixed_old",
            attempts=1,
            duration_sec=1.0,
            last_run_id="20261219_000000",
        )
    )
    store.record(
        IssueRecord(
            key="k_failed_same",
            rule="python:S200",
            file_path="b.py",
            line=2,
            status="FAILED",
            branch="night-shift/python-S200-k_failed_same",
            attempts=2,
            duration_sec=5.0,
            last_run_id=run_id,
        )
    )
    store.record(
        IssueRecord(
            key="k_failed_old",
            rule="python:S300",
            file_path="c.py",
            line=3,
            status="FAILED",
            branch="night-shift/python-S300-k_failed_old",
            attempts=2,
            duration_sec=5.0,
            last_run_id="20261219_000000",
        )
    )

    issues = [
        SonarIssue("k_fixed_old", "a.py", 1, "python:S100", "fixed old", "MAJOR"),
        SonarIssue("k_failed_same", "b.py", 2, "python:S200", "failed same", "MAJOR"),
        SonarIssue("k_failed_old", "c.py", 3, "python:S300", "failed old", "MAJOR"),
    ]
    processed_keys: list[str] = []

    monkeypatch.setattr(main_mod, "fetch_open_python_issues", lambda *_a, **_kw: issues)

    def fake_process(**kwargs) -> IssueRecord:
        issue: SonarIssue = kwargs["issue"]
        processed_keys.append(issue.key)
        return IssueRecord(
            key=issue.key,
            rule=issue.rule,
            file_path=issue.file_path,
            line=issue.line,
            status="FIXED",
            branch=issue.branch_name,
            attempts=1,
            duration_sec=1.0,
            last_run_id=kwargs.get("run_id", ""),
        )

    monkeypatch.setattr(main_mod, "process_issue", fake_process)

    with caplog.at_level(logging.INFO, logger=main_mod.__name__):
        main_mod.main()

    # k_fixed_old (FIXED) and k_failed_same (same run_id) skipped; k_failed_old retried
    assert processed_keys == ["k_failed_old"]
    assert any(
        f"=== RESUMING RUN {run_id} (skipping 2 already-processed issues) ===" in r.getMessage()
        for r in caplog.records
    )


def test_new_run_retries_previously_failed_issue(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup_polling_env(
        tmp_path,
        monkeypatch,
        ["--max-hours", "0.05", "--poll-interval", "0", "--max-issues", "5"],
    )
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    store = StateStore(state_dir / "night_shift_state.json")
    store.record(
        IssueRecord(
            key="k_failed_prev",
            rule="python:S200",
            file_path="b.py",
            line=2,
            status="FAILED",
            branch="night-shift/python-S200-k_failed_prev",
            attempts=2,
            duration_sec=5.0,
            last_run_id="20261219_000000",
        )
    )
    store.record(
        IssueRecord(
            key="k_fixed_prev",
            rule="python:S100",
            file_path="a.py",
            line=1,
            status="FIXED",
            branch="night-shift/python-S100-k_fixed_prev",
            attempts=1,
            duration_sec=1.0,
            last_run_id="20261219_000000",
        )
    )

    issues = [
        SonarIssue("k_failed_prev", "b.py", 2, "python:S200", "retry me", "MAJOR"),
        SonarIssue("k_fixed_prev", "a.py", 1, "python:S100", "skip me", "MAJOR"),
    ]
    processed_keys: list[str] = []

    monkeypatch.setattr(main_mod, "fetch_open_python_issues", lambda *_a, **_kw: issues)

    def fake_process(**kwargs) -> IssueRecord:
        issue: SonarIssue = kwargs["issue"]
        processed_keys.append(issue.key)
        return IssueRecord(
            key=issue.key,
            rule=issue.rule,
            file_path=issue.file_path,
            line=issue.line,
            status="FIXED",
            branch=issue.branch_name,
            attempts=1,
            duration_sec=1.0,
            last_run_id=kwargs.get("run_id", ""),
        )

    monkeypatch.setattr(main_mod, "process_issue", fake_process)

    main_mod.main()

    assert processed_keys == ["k_failed_prev"]


def test_main_new_run_ignores_stale_active_run_and_preserves_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stale_run_id = "20261219_031437"
    _setup_polling_env(
        tmp_path,
        monkeypatch,
        ["--new-run", "--max-hours", "0.05", "--poll-interval", "0", "--max-issues", "5"],
    )
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    active_file = state_dir / "active_run.txt"
    active_file.write_text(f"{stale_run_id}\n", encoding="utf-8")

    store = StateStore(state_dir / "night_shift_state.json")
    store.record(
        IssueRecord(
            key="k_fixed_prev",
            rule="python:S100",
            file_path="a.py",
            line=1,
            status="FIXED",
            branch="night-shift/python-S100-k_fixed_prev",
            attempts=1,
            duration_sec=1.0,
            last_run_id=stale_run_id,
        )
    )
    store.record(
        IssueRecord(
            key="k_failed_prev",
            rule="python:S200",
            file_path="b.py",
            line=2,
            status="FAILED",
            branch="night-shift/python-S200-k_failed_prev",
            attempts=2,
            duration_sec=5.0,
            last_run_id=stale_run_id,
        )
    )

    recover_flags: list[bool] = []
    observed_active_ids: list[str] = []
    processed: list[tuple[str, str]] = []

    monkeypatch.setattr(
        main_mod,
        "recover_and_prepare_repo",
        lambda _repo, branch, force_clean=False: (recover_flags.append(force_clean), branch)[1],
    )
    monkeypatch.setattr(
        main_mod,
        "fetch_open_python_issues",
        lambda *_a, **_kw: [
            SonarIssue("k_fixed_prev", "a.py", 1, "python:S100", "skip me", "MAJOR"),
            SonarIssue("k_failed_prev", "b.py", 2, "python:S200", "retry me", "MAJOR"),
        ],
    )

    def fake_process(**kwargs) -> IssueRecord:
        issue: SonarIssue = kwargs["issue"]
        run_id = kwargs.get("run_id", "")
        observed_active_ids.append(active_file.read_text(encoding="utf-8").strip())
        processed.append((issue.key, run_id))
        return IssueRecord(
            key=issue.key,
            rule=issue.rule,
            file_path=issue.file_path,
            line=issue.line,
            status="FIXED",
            branch=issue.branch_name,
            attempts=1,
            duration_sec=1.0,
            last_run_id=run_id,
        )

    monkeypatch.setattr(main_mod, "process_issue", fake_process)

    main_mod.main()

    assert recover_flags == [False]
    assert len(processed) == 1
    assert processed[0][0] == "k_failed_prev"
    new_run_id = processed[0][1]
    assert new_run_id != stale_run_id
    assert observed_active_ids == [new_run_id]
    assert not (tmp_path / "runs" / stale_run_id).exists()
    assert (tmp_path / "runs" / new_run_id).is_dir()

    # Checkpointed FIXED issue remains in state/night_shift_state.json
    persisted = json.loads((state_dir / "night_shift_state.json").read_text(encoding="utf-8"))
    assert persisted["k_fixed_prev"]["status"] == "FIXED"
    assert persisted["k_fixed_prev"]["last_run_id"] == stale_run_id
    assert persisted["k_failed_prev"]["status"] == "FIXED"
    assert persisted["k_failed_prev"]["last_run_id"] == new_run_id


def test_main_without_new_run_auto_resumes_from_active_run_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stale_run_id = "20261219_031437"
    _setup_polling_env(
        tmp_path,
        monkeypatch,
        ["--max-hours", "0.05", "--poll-interval", "0", "--max-issues", "5"],
    )
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    (state_dir / "active_run.txt").write_text(f"{stale_run_id}\n", encoding="utf-8")

    recover_flags: list[bool] = []
    processed: list[tuple[str, str]] = []

    monkeypatch.setattr(
        main_mod,
        "recover_and_prepare_repo",
        lambda _repo, branch, force_clean=False: (recover_flags.append(force_clean), branch)[1],
    )
    monkeypatch.setattr(
        main_mod,
        "fetch_open_python_issues",
        lambda *_a, **_kw: [SonarIssue("k_res", "a.py", 1, "python:S100", "resume", "MAJOR")],
    )

    def fake_process(**kwargs) -> IssueRecord:
        issue: SonarIssue = kwargs["issue"]
        run_id = kwargs.get("run_id", "")
        processed.append((issue.key, run_id))
        return IssueRecord(
            key=issue.key,
            rule=issue.rule,
            file_path=issue.file_path,
            line=issue.line,
            status="FIXED",
            branch=issue.branch_name,
            attempts=1,
            duration_sec=1.0,
            last_run_id=run_id,
        )

    monkeypatch.setattr(main_mod, "process_issue", fake_process)

    main_mod.main()

    assert recover_flags == [True]
    assert processed == [("k_res", stale_run_id)]
    assert (tmp_path / "runs" / stale_run_id).is_dir()


@pytest.mark.parametrize(
    "conflict_args",
    [
        ["--new-run", "--run-id", "custom-run_1"],
        ["--new-run", "--resume", "custom-run_2"],
    ],
)
def test_main_rejects_new_run_with_run_id_or_resume(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    conflict_args: list[str],
) -> None:
    _setup_polling_env(tmp_path, monkeypatch, conflict_args)
    with pytest.raises(SystemExit):
        main_mod.main()
