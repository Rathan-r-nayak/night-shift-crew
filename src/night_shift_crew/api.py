"""Decoupled FastAPI backend for the Night Shift Crew dashboard."""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from night_shift_crew.main import validate_run_id

IST = timezone(timedelta(hours=5, minutes=30), "IST")

app = FastAPI(title="Night Shift Crew API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class StartRunRequest(BaseModel):
    target: str
    project: str
    base_branch: str = "master"
    test_cmd: str = "uv run python -m unittest"
    max_issues: int = 999
    max_hours: float = 6.2
    poll_interval: int = 300
    retries: int = 2
    push: bool = True
    pr: bool = True
    inhibit_sleep: bool = True


_active_proc: subprocess.Popen[Any] | None = None


def _state_dir() -> Path:
    return Path("state").resolve()


def _runs_dir() -> Path:
    return Path("runs").resolve()


def _reports_dir() -> Path:
    return Path("reports").resolve()


def _active_run_file() -> Path:
    return _state_dir() / "active_run.txt"


def _active_pid_file() -> Path:
    return _state_dir() / "active_pid.txt"


def _live_state_file() -> Path:
    return _state_dir() / "night_shift_state.json"


def _last_config_file() -> Path:
    return _state_dir() / "last_config.json"


def _build_shift_command(
    payload: StartRunRequest,
    *,
    resume_run_id: str | None = None,
    new_run: bool = False,
) -> list[str]:
    if resume_run_id is not None and new_run:
        raise ValueError("new_run and resume_run_id cannot be combined.")
    cmd: list[str] = []
    if payload.inhibit_sleep and shutil.which("systemd-inhibit") is not None:
        cmd.extend(
            [
                "systemd-inhibit",
                "--what=idle:sleep",
                "--who=night-shift-crew",
                "--why=unattended-run",
            ]
        )
    cmd.extend(
        [
            "uv",
            "run",
            "python",
            "-m",
            "night_shift_crew.main",
            "--target",
            payload.target,
            "--project",
            payload.project,
            "--base-branch",
            payload.base_branch,
            "--test-cmd",
            payload.test_cmd,
            "--max-issues",
            str(payload.max_issues),
            "--max-hours",
            str(payload.max_hours),
            "--poll-interval",
            str(payload.poll_interval),
            "--retries",
            str(payload.retries),
        ]
    )
    if resume_run_id is not None:
        cmd.extend(["--resume", resume_run_id])
    elif new_run:
        cmd.append("--new-run")
    if payload.push:
        cmd.append("--push")
    if payload.pr:
        cmd.append("--pr")
    return cmd


def _save_json_file(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _read_active_run_id() -> str | None:
    path = _active_run_file()
    if not path.exists():
        return None
    raw = path.read_text(encoding="utf-8").strip()
    return raw or None


def _reap_active_proc() -> int | None:
    global _active_proc
    if _active_proc is None:
        return None
    if _active_proc.poll() is not None:
        dead_pid = _active_proc.pid
        _active_proc = None
        return dead_pid
    return None


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if _reap_active_proc() == pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    stat_path = Path(f"/proc/{pid}/stat")
    try:
        stat_text = stat_path.read_text(encoding="utf-8")
    except OSError:
        return True
    rparen = stat_text.rfind(")")
    if rparen != -1:
        after = stat_text[rparen + 1 :].lstrip()
        if after and after[0] == "Z":
            return False
    return True


def _read_pid_if_alive(pid_file: Path | None = None) -> int | None:
    reaped_pid = _reap_active_proc()
    path = pid_file or _active_pid_file()
    if not path.exists():
        return None
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        path.unlink(missing_ok=True)
        return None
    try:
        pid = int(raw)
    except ValueError:
        path.unlink(missing_ok=True)
        return None
    if pid == reaped_pid or not _is_pid_alive(pid):
        path.unlink(missing_ok=True)
        return None
    return pid


def _resolve_run_dir(run_id: str) -> Path:
    try:
        safe_run_id = validate_run_id(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    runs_root = _runs_dir()
    run_dir = (runs_root / safe_run_id).resolve()
    if not run_dir.is_relative_to(runs_root):
        raise HTTPException(status_code=400, detail="Invalid run_id")
    if not run_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Run '{safe_run_id}' not found")
    return run_dir


def _load_state_records(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    raw_records = list(data.values()) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    records: list[dict[str, Any]] = []
    for item in raw_records:
        if not isinstance(item, dict):
            continue
        rec = dict(item)
        rec.setdefault("diff", "")
        rec.setdefault("test_runner", "")
        rec.setdefault("input_tokens", 0)
        rec.setdefault("output_tokens", 0)
        rec.setdefault("tool_calls", 0)
        rec.setdefault("last_run_id", "")
        records.append(rec)
    return records


def _compute_kpis(issues: list[dict[str, Any]]) -> dict[str, int | float]:
    total_input_tokens = sum(int(r.get("input_tokens") or 0) for r in issues)
    total_output_tokens = sum(int(r.get("output_tokens") or 0) for r in issues)
    total_tool_calls = sum(int(r.get("tool_calls") or 0) for r in issues)
    estimated_cloud_cost_saved_usd = round(
        (total_input_tokens / 1_000_000) * 3.0
        + (total_output_tokens / 1_000_000) * 15.0,
        4,
    )
    return {
        "total": len(issues),
        "fixed": sum(1 for r in issues if r.get("status") == "FIXED"),
        "failed": sum(1 for r in issues if r.get("status") == "FAILED"),
        "guardrail_rejected": sum(1 for r in issues if r.get("status") == "GUARDRAIL_REJECTED"),
        "timed_out": sum(1 for r in issues if r.get("status") == "TIMED_OUT"),
        "no_changes": sum(1 for r in issues if r.get("status") == "NO_CHANGES"),
        "total_input_tokens": total_input_tokens,
        "total_output_tokens": total_output_tokens,
        "total_tool_calls": total_tool_calls,
        "local_cost_usd": 0.0,
        "estimated_cloud_cost_saved_usd": estimated_cloud_cost_saved_usd,
    }


def _parse_started_at(run_id: str, run_dir: Path) -> str:
    try:
        dt = datetime.strptime(run_id, "%Y%m%d_%H%M%S").replace(tzinfo=IST)
        return dt.isoformat(timespec="seconds")
    except ValueError:
        stat = run_dir.stat()
        return datetime.fromtimestamp(stat.st_mtime, tz=IST).isoformat(timespec="seconds")


@app.get("/api/status")
def get_status() -> dict[str, Any]:
    active_run_id = _read_active_run_id()
    pid = _read_pid_if_alive()
    return {
        "running": pid is not None,
        "active_run_id": active_run_id,
        "pid": pid,
    }


@app.get("/api/runs")
def list_runs() -> list[dict[str, Any]]:
    runs_root = _runs_dir()
    if not runs_root.is_dir():
        return []
    active_run_id = _read_active_run_id()
    running = _read_pid_if_alive() is not None
    live_state = _live_state_file()

    entries: list[dict[str, Any]] = []
    run_dirs = sorted(
        (d for d in runs_root.iterdir() if d.is_dir()),
        key=lambda d: d.name,
        reverse=True,
    )
    for run_dir in run_dirs:
        run_id = run_dir.name
        is_active = running and run_id == active_run_id
        snapshot_path = run_dir / "state_snapshot.json"
        if snapshot_path.exists():
            issues = _load_state_records(snapshot_path)
        elif is_active:
            issues = [
                rec
                for rec in _load_state_records(live_state)
                if rec.get("last_run_id") == run_id
            ]
        else:
            issues = []
        entries.append(
            {
                "run_id": run_id,
                "is_active": is_active,
                "has_report": (run_dir / "morning_report.md").exists(),
                "has_trace": (run_dir / "omega_trace.json").exists(),
                "started_at": _parse_started_at(run_id, run_dir),
                "summary": _compute_kpis(issues),
            }
        )
    return entries


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    run_dir = _resolve_run_dir(run_id)
    active_run_id = _read_active_run_id()
    running = _read_pid_if_alive() is not None
    is_active = running and run_dir.name == active_run_id

    snapshot_path = run_dir / "state_snapshot.json"
    if snapshot_path.exists():
        issues = _load_state_records(snapshot_path)
    elif is_active:
        issues = [
            rec
            for rec in _load_state_records(_live_state_file())
            if rec.get("last_run_id") == run_dir.name
        ]
    else:
        issues = []

    report_path = run_dir / "morning_report.md"
    report_markdown = report_path.read_text(encoding="utf-8") if report_path.exists() else ""

    trace_path = run_dir / "omega_trace.json"
    omega_trace: Any = []
    if trace_path.exists():
        try:
            omega_trace = json.loads(trace_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            omega_trace = []

    return {
        "run_id": run_dir.name,
        "is_active": is_active,
        "has_report": report_path.exists(),
        "issues": issues,
        "kpis": _compute_kpis(issues),
        "report_markdown": report_markdown,
        "omega_trace": omega_trace,
    }


@app.get("/api/runs/{run_id}/logs")
def get_run_logs(run_id: str, tail: int = Query(default=200, ge=0)) -> dict[str, Any]:
    run_dir = _resolve_run_dir(run_id)
    log_path = run_dir / "run.log"
    if not log_path.exists():
        return {"run_id": run_dir.name, "lines": [], "total_lines": 0}
    all_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    lines = all_lines[-tail:] if tail > 0 else []
    return {
        "run_id": run_dir.name,
        "lines": lines,
        "total_lines": len(all_lines),
    }


@app.post("/api/runs/start")
def start_run(payload: StartRunRequest) -> dict[str, Any]:
    pid_file = _active_pid_file()
    existing_pid = _read_pid_if_alive(pid_file)
    if existing_pid is not None:
        raise HTTPException(
            status_code=409,
            detail=f"A Night Shift Crew run is already active (pid={existing_pid}).",
        )

    _save_json_file(_last_config_file(), payload.model_dump())
    cmd = _build_shift_command(payload, new_run=True)

    global _active_proc
    proc = subprocess.Popen(cmd, start_new_session=True)
    _active_proc = proc
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text(str(proc.pid), encoding="utf-8")
    return {
        "started": True,
        "pid": proc.pid,
        "command": cmd,
    }


@app.post("/api/runs/{run_id}/resume")
def resume_run(run_id: str) -> dict[str, Any]:
    run_dir = _resolve_run_dir(run_id)
    safe_run_id = run_dir.name
    pid_file = _active_pid_file()
    existing_pid = _read_pid_if_alive(pid_file)
    if existing_pid is not None:
        raise HTTPException(
            status_code=409,
            detail=f"A Night Shift Crew run is already active (pid={existing_pid}).",
        )

    run_config_path = run_dir / "config.json"
    config_path = run_config_path if run_config_path.exists() else _last_config_file()
    if not config_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"No saved config found for run '{safe_run_id}' or state/last_config.json.",
        )

    try:
        raw_config = json.loads(config_path.read_text(encoding="utf-8"))
        payload = StartRunRequest.model_validate(raw_config)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid saved config in {config_path.name}: {exc}",
        ) from exc

    if not run_config_path.exists():
        _save_json_file(run_config_path, payload.model_dump())
    cmd = _build_shift_command(payload, resume_run_id=safe_run_id)

    global _active_proc
    proc = subprocess.Popen(cmd, start_new_session=True)
    _active_proc = proc
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text(str(proc.pid), encoding="utf-8")
    return {
        "started": True,
        "resumed": True,
        "run_id": safe_run_id,
        "pid": proc.pid,
        "command": cmd,
    }


@app.post("/api/runs/stop")
def stop_run() -> dict[str, bool]:
    pid_file = _active_pid_file()
    pid = _read_pid_if_alive(pid_file)
    if pid is None:
        pid_file.unlink(missing_ok=True)
        return {"stopped": False}
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pid_file.unlink(missing_ok=True)
        return {"stopped": False}
    pid_file.unlink(missing_ok=True)
    return {"stopped": True}
