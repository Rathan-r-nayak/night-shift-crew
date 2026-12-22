"""Unit tests for the FastAPI dashboard backend."""

import json
import os
from pathlib import Path
import signal
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from night_shift_crew import api as api_mod
from night_shift_crew.api import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(api_mod, "_active_proc", None)
    return TestClient(app)


def test_status_idle_and_stale_pid(
    tmp_path: Path,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resp = client.get("/api/status")
    assert resp.status_code == 200
    assert resp.json() == {"running": False, "active_run_id": None, "pid": None}

    state_dir = tmp_path / "state"
    state_dir.mkdir()
    (state_dir / "active_run.txt").write_text("20261220_120000\n", encoding="utf-8")
    (state_dir / "active_pid.txt").write_text("99999\n", encoding="utf-8")

    def fake_kill(pid: int, sig: int) -> None:
        raise ProcessLookupError(pid)

    monkeypatch.setattr("night_shift_crew.api.os.kill", fake_kill)

    resp = client.get("/api/status")
    assert resp.status_code == 200
    assert resp.json() == {
        "running": False,
        "active_run_id": "20261220_120000",
        "pid": None,
    }
    assert not (state_dir / "active_pid.txt").exists()


def test_status_treats_zombie_proc_stat_as_not_alive_and_cleans_pid_file(
    tmp_path: Path,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    (state_dir / "active_run.txt").write_text("20261220_180756\n", encoding="utf-8")
    pid_file = state_dir / "active_pid.txt"
    pid_file.write_text("60766\n", encoding="utf-8")

    monkeypatch.setattr("night_shift_crew.api.os.kill", lambda pid, sig: None)
    orig_read_text = Path.read_text

    def fake_read_text(self: Path, *args, **kwargs) -> str:
        if str(self) == "/proc/60766/stat":
            return "60766 (systemd-inhibit (1)) Z 1 60766 60766 0 -1 4194304 0 0 0 0\n"
        return orig_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fake_read_text)

    assert api_mod._is_pid_alive(60766) is False

    resp = client.get("/api/status")
    assert resp.status_code == 200
    assert resp.json() == {
        "running": False,
        "active_run_id": "20261220_180756",
        "pid": None,
    }
    assert not pid_file.exists()


def test_status_reaps_finished_active_proc_and_cleans_pid_file(
    tmp_path: Path,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    (state_dir / "active_run.txt").write_text("20261220_180756\n", encoding="utf-8")
    pid_file = state_dir / "active_pid.txt"
    pid_file.write_text("7788\n", encoding="utf-8")

    poll_calls = 0

    def fake_poll() -> int:
        nonlocal poll_calls
        poll_calls += 1
        return 0

    monkeypatch.setattr(api_mod, "_active_proc", SimpleNamespace(pid=7788, poll=fake_poll))
    monkeypatch.setattr("night_shift_crew.api.os.kill", lambda pid, sig: None)

    resp = client.get("/api/status")
    assert resp.status_code == 200
    assert resp.json() == {
        "running": False,
        "active_run_id": "20261220_180756",
        "pid": None,
    }
    assert poll_calls == 1
    assert api_mod._active_proc is None
    assert not pid_file.exists()


def test_status_reports_alive_pid(
    tmp_path: Path,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    (state_dir / "active_run.txt").write_text("20261220_150000\n", encoding="utf-8")
    (state_dir / "active_pid.txt").write_text("4242\n", encoding="utf-8")

    monkeypatch.setattr("night_shift_crew.api.os.kill", lambda pid, sig: None)

    resp = client.get("/api/status")
    assert resp.status_code == 200
    assert resp.json() == {
        "running": True,
        "active_run_id": "20261220_150000",
        "pid": 4242,
    }


def test_list_runs_sorted_newest_first_with_summaries(
    tmp_path: Path,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    (state_dir / "active_run.txt").write_text("20261220_160000", encoding="utf-8")
    (state_dir / "active_pid.txt").write_text("1234", encoding="utf-8")
    (state_dir / "night_shift_state.json").write_text(
        json.dumps(
            {
                "k_live": {
                    "key": "k_live",
                    "status": "FIXED",
                    "input_tokens": 100000,
                    "output_tokens": 2000,
                    "tool_calls": 3,
                    "last_run_id": "20261220_160000",
                }
            }
        ),
        encoding="utf-8",
    )

    old_run = tmp_path / "runs" / "20261219_030000"
    old_run.mkdir(parents=True)
    (old_run / "morning_report.md").write_text("# Old Report\n", encoding="utf-8")
    (old_run / "state_snapshot.json").write_text(
        json.dumps(
            {
                "k1": {"key": "k1", "status": "FIXED", "input_tokens": 1000000, "output_tokens": 0, "tool_calls": 5},
                "k2": {"key": "k2", "status": "TIMED_OUT", "input_tokens": 0, "output_tokens": 100000, "tool_calls": 10},
            }
        ),
        encoding="utf-8",
    )

    new_run = tmp_path / "runs" / "20261220_160000"
    new_run.mkdir(parents=True)
    (new_run / "omega_trace.json").write_text("[]", encoding="utf-8")

    monkeypatch.setattr("night_shift_crew.api.os.kill", lambda pid, sig: None)

    resp = client.get("/api/runs")
    assert resp.status_code == 200
    data = resp.json()
    assert [r["run_id"] for r in data] == ["20261220_160000", "20261219_030000"]

    active_entry = data[0]
    assert active_entry["is_active"] is True
    assert active_entry["has_report"] is False
    assert active_entry["has_trace"] is True
    assert active_entry["started_at"] == "2026-12-20T16:00:00+05:30"
    assert active_entry["summary"]["fixed"] == 1
    assert active_entry["summary"]["total_input_tokens"] == 100000

    old_entry = data[1]
    assert old_entry["is_active"] is False
    assert old_entry["has_report"] is True
    assert old_entry["has_trace"] is False
    assert old_entry["summary"]["total"] == 2
    assert old_entry["summary"]["fixed"] == 1
    assert old_entry["summary"]["timed_out"] == 1
    assert old_entry["summary"]["estimated_cloud_cost_saved_usd"] == 4.5


def test_get_run_returns_kpis_report_and_trace(
    tmp_path: Path,
    client: TestClient,
) -> None:
    run_dir = tmp_path / "runs" / "20261220_100000"
    run_dir.mkdir(parents=True)
    (run_dir / "state_snapshot.json").write_text(
        json.dumps(
            {
                "k1": {
                    "key": "k1",
                    "rule": "python:S100",
                    "status": "FIXED",
                    "input_tokens": 500000,
                    "output_tokens": 20000,
                    "tool_calls": 4,
                },
                "k2": {
                    "key": "k2",
                    "rule": "python:S200",
                    "status": "GUARDRAIL_REJECTED",
                },
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "morning_report.md").write_text("# Morning Report\n", encoding="utf-8")
    (run_dir / "omega_trace.json").write_text(
        json.dumps([{"name": "process_issue", "kind": "chain"}]),
        encoding="utf-8",
    )

    resp = client.get("/api/runs/20261220_100000")
    assert resp.status_code == 200
    body = resp.json()
    assert body["run_id"] == "20261220_100000"
    assert len(body["issues"]) == 2
    assert body["kpis"] == {
        "total": 2,
        "fixed": 1,
        "failed": 0,
        "guardrail_rejected": 1,
        "timed_out": 0,
        "no_changes": 0,
        "total_input_tokens": 500000,
        "total_output_tokens": 20000,
        "total_tool_calls": 4,
        "local_cost_usd": 0.0,
        "estimated_cloud_cost_saved_usd": 1.8,
    }
    assert body["report_markdown"] == "# Morning Report\n"
    assert body["omega_trace"] == [{"name": "process_issue", "kind": "chain"}]

    assert client.get("/api/runs/does-not-exist").status_code == 404
    assert client.get("/api/runs/.hidden").status_code == 400


def test_get_run_only_falls_back_to_global_state_when_active(
    tmp_path: Path,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    (state_dir / "active_run.txt").write_text("20261220_170000", encoding="utf-8")
    (state_dir / "active_pid.txt").write_text("2468", encoding="utf-8")
    (state_dir / "night_shift_state.json").write_text(
        json.dumps(
            {
                "k_other_run": {
                    "key": "k_other_run",
                    "status": "FIXED",
                    "input_tokens": 999999,
                    "output_tokens": 9999,
                    "tool_calls": 9,
                    "last_run_id": "20261219_010000",
                },
                "k_live": {
                    "key": "k_live",
                    "status": "FIXED",
                    "input_tokens": 100000,
                    "output_tokens": 5000,
                    "tool_calls": 3,
                    "last_run_id": "20261220_170000",
                },
            }
        ),
        encoding="utf-8",
    )
    reports_dir = tmp_path / "reports"
    reports_dir.mkdir()
    (reports_dir / "morning_report.md").write_text("# Live Report\n", encoding="utf-8")

    # Historical run without snapshot or report
    old_run = tmp_path / "runs" / "20261219_010000"
    old_run.mkdir(parents=True)
    # Active run without snapshot or report
    active_run = tmp_path / "runs" / "20261220_170000"
    active_run.mkdir(parents=True)

    monkeypatch.setattr("night_shift_crew.api.os.kill", lambda pid, sig: None)

    old_resp = client.get("/api/runs/20261219_010000")
    assert old_resp.status_code == 200
    old_body = old_resp.json()
    assert old_body["is_active"] is False
    assert old_body["issues"] == []
    assert old_body["report_markdown"] == ""
    assert old_body["kpis"] == {
        "total": 0,
        "fixed": 0,
        "failed": 0,
        "guardrail_rejected": 0,
        "timed_out": 0,
        "no_changes": 0,
        "total_input_tokens": 0,
        "total_output_tokens": 0,
        "total_tool_calls": 0,
        "local_cost_usd": 0.0,
        "estimated_cloud_cost_saved_usd": 0.0,
    }

    active_resp = client.get("/api/runs/20261220_170000")
    assert active_resp.status_code == 200
    active_body = active_resp.json()
    assert active_body["is_active"] is True
    assert len(active_body["issues"]) == 1
    assert active_body["issues"][0]["key"] == "k_live"
    assert active_body["report_markdown"] == ""
    assert active_body["has_report"] is False
    assert active_body["kpis"]["fixed"] == 1


def test_get_run_logs_tail(tmp_path: Path, client: TestClient) -> None:
    run_dir = tmp_path / "runs" / "20261220_110000"
    run_dir.mkdir(parents=True)
    log_lines = [f"line {i}" for i in range(1, 11)]
    (run_dir / "run.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    resp = client.get("/api/runs/20261220_110000/logs?tail=3")
    assert resp.status_code == 200
    assert resp.json() == {
        "run_id": "20261220_110000",
        "lines": ["line 8", "line 9", "line 10"],
        "total_lines": 10,
    }


def test_start_run_spawns_detached_process_and_conflicts_if_running(
    tmp_path: Path,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_popen(cmd: list[str], **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return SimpleNamespace(pid=7777, poll=lambda: None)

    monkeypatch.setattr("night_shift_crew.api.subprocess.Popen", fake_popen)
    monkeypatch.setattr(
        "night_shift_crew.api.shutil.which",
        lambda name: "/usr/bin/systemd-inhibit" if name == "systemd-inhibit" else None,
    )

    payload = {
        "target": "../TextBlob",
        "project": "org_TextBlob",
        "base_branch": "master",
        "test_cmd": "uv run python -m unittest",
        "max_issues": 10,
        "max_hours": 4.0,
        "poll_interval": 120,
        "retries": 2,
        "push": True,
        "pr": False,
        "inhibit_sleep": True,
    }
    resp = client.post("/api/runs/start", json=payload)
    assert resp.status_code == 200
    body = resp.json()
    assert body["started"] is True
    assert body["pid"] == 7777
    assert captured["kwargs"]["start_new_session"] is True
    cmd = captured["cmd"]
    assert cmd[:4] == [
        "systemd-inhibit",
        "--what=idle:sleep",
        "--who=night-shift-crew",
        "--why=unattended-run",
    ]
    assert "--push" in cmd
    assert "--pr" not in cmd
    assert "--new-run" in cmd
    assert "--resume" not in cmd
    assert (tmp_path / "state" / "active_pid.txt").read_text(encoding="utf-8") == "7777"
    saved_config = json.loads((tmp_path / "state" / "last_config.json").read_text(encoding="utf-8"))
    assert saved_config["project"] == "org_TextBlob"
    assert saved_config["push"] is True
    assert saved_config["pr"] is False

    # Now pretend PID 7777 is alive -> start must return 409
    monkeypatch.setattr("night_shift_crew.api.os.kill", lambda pid, sig: None)
    conflict = client.post("/api/runs/start", json=payload)
    assert conflict.status_code == 409


def test_resume_run_loads_config_spawns_resume_and_handles_conflicts_and_missing(
    tmp_path: Path,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_id = "20261220_190500"
    run_dir = tmp_path / "runs" / run_id
    run_dir.mkdir(parents=True)

    # Missing run dir -> 404
    assert client.post("/api/runs/20261220_000000/resume").status_code == 404
    # Missing both run config and state/last_config.json -> 404
    assert client.post(f"/api/runs/{run_id}/resume").status_code == 404

    state_dir = tmp_path / "state"
    state_dir.mkdir()
    fallback_cfg = {
        "target": "../markdown",
        "project": "org_markdown",
        "base_branch": "master",
        "test_cmd": "uv run python -m unittest",
        "max_issues": 50,
        "max_hours": 2.0,
        "poll_interval": 60,
        "retries": 2,
        "push": True,
        "pr": True,
        "inhibit_sleep": True,
    }
    (state_dir / "last_config.json").write_text(json.dumps(fallback_cfg), encoding="utf-8")

    captured: dict[str, object] = {}

    def fake_popen(cmd: list[str], **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return SimpleNamespace(pid=8888, poll=lambda: None)

    monkeypatch.setattr("night_shift_crew.api.subprocess.Popen", fake_popen)
    monkeypatch.setattr(
        "night_shift_crew.api.shutil.which",
        lambda name: "/usr/bin/systemd-inhibit" if name == "systemd-inhibit" else None,
    )

    resp = client.post(f"/api/runs/{run_id}/resume")
    assert resp.status_code == 200
    body = resp.json()
    assert body["started"] is True
    assert body["resumed"] is True
    assert body["run_id"] == run_id
    assert body["pid"] == 8888
    assert captured["kwargs"]["start_new_session"] is True
    cmd = captured["cmd"]
    assert cmd[:4] == [
        "systemd-inhibit",
        "--what=idle:sleep",
        "--who=night-shift-crew",
        "--why=unattended-run",
    ]
    assert "--resume" in cmd
    assert cmd[cmd.index("--resume") + 1] == run_id
    assert "--new-run" not in cmd
    assert (state_dir / "active_pid.txt").read_text(encoding="utf-8") == "8888"
    assert (run_dir / "config.json").exists()

    # Active PID -> 409 Conflict
    monkeypatch.setattr("night_shift_crew.api.os.kill", lambda pid, sig: None)
    assert client.post(f"/api/runs/{run_id}/resume").status_code == 409


def test_stop_run_sends_sigterm_and_cleans_pid_file(
    tmp_path: Path,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    signals: list[tuple[int, int]] = []
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    pid_file = state_dir / "active_pid.txt"
    pid_file.write_text("5555", encoding="utf-8")

    def fake_kill(pid: int, sig: int) -> None:
        signals.append((pid, sig))

    monkeypatch.setattr("night_shift_crew.api.os.kill", fake_kill)

    resp = client.post("/api/runs/stop")
    assert resp.status_code == 200
    assert resp.json() == {"stopped": True}
    assert signals == [(5555, 0), (5555, signal.SIGTERM)]
    assert not pid_file.exists()

    # Stopping when nothing is running returns False
    resp2 = client.post("/api/runs/stop")
    assert resp2.status_code == 200
    assert resp2.json() == {"stopped": False}


def test_build_shift_command_rejects_new_run_with_resume_run_id() -> None:
    payload = api_mod.StartRunRequest(target="../TextBlob", project="org_TextBlob")
    with pytest.raises(ValueError, match="cannot be combined"):
        api_mod._build_shift_command(payload, resume_run_id="20261220_190500", new_run=True)
