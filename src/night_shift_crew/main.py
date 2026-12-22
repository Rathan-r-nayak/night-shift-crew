import argparse
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import time

from dotenv import load_dotenv
from omega_client import FileTraceSink, set_trace_sink, traced

from night_shift_crew.agents.fixer_agent import parse_tirion_metrics, run_tirion_fix
from night_shift_crew.agents.reporter_agent import send_slack_summary, write_morning_report
from night_shift_crew.agents.scanner_agent import (
    SonarIssue,
    fetch_open_python_issues,
    triage_issues,
)
from night_shift_crew.agents.verifier_agent import (
    capture_diff,
    check_diff_guardrails,
    checkout_fresh_branch,
    commit_and_publish,
    has_changes,
    recover_and_prepare_repo,
    rollback_branch,
    run_cmd,
    run_pytest,
    validate_branch_name,
)
from night_shift_crew.state import IssueRecord, StateStore

IST = timezone(timedelta(hours=5, minutes=30), "IST")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
NEW_RUN_CONFLICT_ERROR = "--new-run cannot be combined with --run-id or --resume."
logger = logging.getLogger(__name__)


def sanitize_log(value: object) -> str:
    """Strip CR/LF characters before logging to prevent log injection (S5145)."""
    return str(value).replace("\r", "").replace("\n", "")


def validate_run_id(raw: str) -> str:
    """Allow only safe run IDs matching ``[A-Za-z0-9][A-Za-z0-9_-]{0,63}``."""
    candidate = raw.strip()
    if not RUN_ID_RE.fullmatch(candidate):
        raise ValueError(
            f"Invalid run_id {sanitize_log(candidate)!r}: "
            "must match ^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"
        )
    return candidate


def configure_logging(log_path: Path) -> None:
    class ISTFormatter(logging.Formatter):
        def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
            dt = datetime.fromtimestamp(record.created, tz=IST)
            return dt.strftime(datefmt or "%Y-%m-%d %H:%M:%S IST")

    formatter = ISTFormatter(
        "%(asctime)s | %(levelname)s | %(filename)s:%(lineno)d | %(message)s"
    )
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()

    for noisy_logger in ("httpx", "httpcore", "urllib3"):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    root.addHandler(stream_handler)

    file_handler = logging.FileHandler(log_path, mode="a", encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)


def _write_active_run_id(active_run_file: Path, run_id: str) -> None:
    active_run_file.parent.mkdir(parents=True, exist_ok=True)
    active_run_file.write_text(run_id, encoding="utf-8")


def resolve_run_id(
    explicit_run_id: str | None,
    active_run_file: Path,
    *,
    resume_run_id: str | None = None,
    new_run: bool = False,
) -> tuple[str, str]:
    """Resolve the run ID and mode ('new', 'explicit', or 'resumed').

    ``new_run`` is mutually exclusive with ``explicit_run_id`` (``--run-id``)
    and ``resume_run_id`` (``--resume``); combining them raises ``ValueError``.
    """
    clean_resume = resume_run_id.strip() if resume_run_id else ""
    clean_explicit = explicit_run_id.strip() if explicit_run_id else ""
    if new_run and (clean_explicit or clean_resume):
        raise ValueError(NEW_RUN_CONFLICT_ERROR)
    if clean_resume:
        run_id = validate_run_id(clean_resume)
        _write_active_run_id(active_run_file, run_id)
        return run_id, "resumed"
    if clean_explicit:
        return validate_run_id(clean_explicit), "explicit"
    if not new_run and active_run_file.exists():
        existing = active_run_file.read_text(encoding="utf-8").strip()
        if existing:
            return validate_run_id(existing), "resumed"
    run_id = datetime.now(IST).strftime("%Y%m%d_%H%M%S")
    _write_active_run_id(active_run_file, run_id)
    return run_id, "new"


def _combine_process_output(stdout: str | bytes | None, stderr: str | bytes | None) -> str:
    parts: list[str] = []
    for stream in (stdout, stderr):
        if isinstance(stream, bytes):
            parts.append(stream.decode("utf-8", errors="replace"))
        elif stream:
            parts.append(stream)
    return "\n".join(parts)


@traced(name="process_issue", kind="chain")
def process_issue(
    repo: Path,
    base_branch: str,
    issue: SonarIssue,
    max_retries: int,
    push: bool,
    create_pr: bool,
    test_cmd: list[str] | None = None,
    direct_tirion: bool = False,
    run_id: str = "",
) -> IssueRecord:
    start = time.monotonic()
    logger.info("=" * 70)
    logger.info(
        "Target Issue [%s]: [%s] %s:%s",
        issue.severity,
        issue.rule,
        issue.file_path,
        issue.line,
    )
    logger.info("Message: %s", issue.message)

    checkout_fresh_branch(repo, issue.branch_name)
    previous_error = ""
    status = "FAILED"
    pr_url = ""
    diff_text = ""
    attempts = 0
    total_input_tokens = 0
    total_output_tokens = 0
    total_tool_calls = 0
    test_runner = shlex.join(test_cmd) if test_cmd else "uv run pytest -q --tb=short"

    try:
        for attempt in range(1, max_retries + 2):
            attempts = attempt
            logger.info("--- Attempt %d/%d ---", attempt, max_retries + 1)
            try:
                tirion_res = run_tirion_fix(
                    repo,
                    issue,
                    previous_error=previous_error,
                    direct_tirion=direct_tirion,
                )
            except subprocess.TimeoutExpired as exc:
                attempt_metrics = parse_tirion_metrics(
                    _combine_process_output(exc.stdout, exc.stderr)
                )
                total_input_tokens += attempt_metrics["input_tokens"]
                total_output_tokens += attempt_metrics["output_tokens"]
                total_tool_calls += attempt_metrics["tool_calls"]
                status = "TIMED_OUT"
                timeout_sec = int(exc.timeout) if exc.timeout else 180
                previous_error = (
                    f"Tirion timed out after {timeout_sec}s. "
                    "Make one minimal, direct edit to the target line without repeated reads."
                )
                logger.warning(
                    "TIMED_OUT (attempt %d/%d): %s",
                    attempt,
                    max_retries + 1,
                    previous_error,
                )
                run_cmd(["git", "reset", "--hard", base_branch], cwd=repo)
                run_cmd(["git", "clean", "-fd"], cwd=repo)
                continue

            attempt_metrics = parse_tirion_metrics(
                _combine_process_output(tirion_res.stdout, tirion_res.stderr)
            )
            total_input_tokens += attempt_metrics["input_tokens"]
            total_output_tokens += attempt_metrics["output_tokens"]
            total_tool_calls += attempt_metrics["tool_calls"]

            if tirion_res.returncode != 0:
                status = "FAILED"
                previous_error = f"Tirion exited with code {tirion_res.returncode}"
                run_cmd(["git", "reset", "--hard", base_branch], cwd=repo)
                run_cmd(["git", "clean", "-fd"], cwd=repo)
                continue

            uncommitted, ahead = has_changes(repo, base_branch)
            if not uncommitted and not ahead:
                status = "NO_CHANGES"
                previous_error = "Tirion made no file changes"
                break

            # Gate 1: Blast-radius & anti-cheat guard
            guard_ok, guard_reason = check_diff_guardrails(
                repo,
                issue.file_path,
                base_ref=base_branch,
            )
            if not guard_ok:
                status = "GUARDRAIL_REJECTED"
                previous_error = guard_reason
                logger.warning("GATE 1 REJECTED (attempt %d/%d): %s", attempt, max_retries + 1, guard_reason)
                run_cmd(["git", "reset", "--hard", base_branch], cwd=repo)
                run_cmd(["git", "clean", "-fd"], cwd=repo)
                continue

            # Gate 2: Test suite verification
            passed, test_out = run_pytest(repo, test_cmd=test_cmd)
            if passed:
                # Gate 3: Capture unified diff before committing
                diff_text = capture_diff(repo, base_ref=base_branch)
                pr_url = commit_and_publish(
                    repo,
                    issue,
                    has_uncommitted=uncommitted,
                    push=push,
                    create_pr=create_pr,
                    test_runner=test_runner,
                )
                run_cmd(["git", "checkout", base_branch], cwd=repo, check=True)
                status = "FIXED"
                previous_error = ""
                logger.info("SUCCESS: 3-Gate verified fix on branch '%s'", issue.branch_name)
                break

            status = "FAILED"
            previous_error = test_out
            run_cmd(["git", "reset", "--hard", base_branch], cwd=repo)
            run_cmd(["git", "clean", "-fd"], cwd=repo)

        if status != "FIXED":
            raise RuntimeError(previous_error.splitlines()[-1] if previous_error else "Failed")

    except Exception as exc:
        logger.warning("ROLLBACK (%s): %s", status, exc)
        rollback_branch(repo, base_branch, issue.branch_name)
        

    error_summary = ""
    if status == "GUARDRAIL_REJECTED":
        error_summary = " ".join(previous_error.splitlines()).strip()
    elif status != "FIXED" and previous_error:
        error_summary = previous_error.splitlines()[-1]

    return IssueRecord(
        key=issue.key,
        rule=issue.rule,
        file_path=issue.file_path,
        line=issue.line,
        status=status,
        branch=issue.branch_name,
        attempts=attempts,
        duration_sec=time.monotonic() - start,
        error=error_summary,
        pr_url=pr_url,
        diff=diff_text if status == "FIXED" else "",
        test_runner=test_runner,
        input_tokens=total_input_tokens,
        output_tokens=total_output_tokens,
        tool_calls=total_tool_calls,
        last_run_id=run_id,
    )


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Night Shift Crew — Autonomous SonarQube Fixer")
    parser.add_argument("--target", type=Path, default=Path("../TextBlob"))
    parser.add_argument("--project", default="Rathan-r-nayak_TextBlob")
    parser.add_argument("--base-branch", default="dev")
    parser.add_argument("--max-issues", type=int, default=5)
    parser.add_argument("--max-hours", type=float, default=6.0)
    parser.add_argument("--poll-interval", type=int, default=0, help="Seconds between polls (0 = single pass)")
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--push", action="store_true", help="Push verified branches to origin")
    parser.add_argument("--pr", action="store_true", help="Open GitHub PRs via gh CLI (requires --push)")
    parser.add_argument("--run-id", default=None, help="Resume a specific run_id under runs/")
    parser.add_argument(
        "--resume",
        default=None,
        help="Crash-resume an interrupted run_id under runs/, skipping already-fixed issues",
    )
    parser.add_argument(
        "--new-run",
        action="store_true",
        help=(
            "Start a fresh run_id and ignore any existing state/active_run.txt "
            "(mutually exclusive with --run-id and --resume)"
        ),
    )
    parser.add_argument(
        "--test-cmd",
        default="uv run pytest -q --tb=short",
        help="Test command to run for verification",
    )
    parser.add_argument(
        "--direct-tirion",
        action="store_true",
        help="Invoke tirion directly instead of wrapping with 'omega subagent run'",
    )
    args = parser.parse_args()

    if args.new_run and (
        (args.run_id and args.run_id.strip()) or (args.resume and args.resume.strip())
    ):
        parser.error(NEW_RUN_CONFLICT_ERROR)

    test_cmd = shlex.split(args.test_cmd)
    if not test_cmd:
        parser.error("--test-cmd cannot be empty")

    target_repo = args.target.resolve()
    if not (target_repo / ".git").exists():
        sys.exit(f"Target is not a git repo: {target_repo}")

    # Validate branch name up front to prevent git option/argument injection (S8705)
    safe_base_branch = validate_branch_name(args.base_branch)

    # Resolve crash-resumable runs/<run_id>/ directory safely inside runs/ (S2083/S8707)
    active_run_file = Path("state/active_run.txt").resolve()
    run_id, run_mode = resolve_run_id(
        args.run_id,
        active_run_file,
        resume_run_id=args.resume,
        new_run=args.new_run,
    )
    runs_root = Path("runs").resolve()
    run_dir = (runs_root / run_id).resolve()
    if not run_dir.is_relative_to(runs_root):
        raise ValueError(f"Invalid run_id '{sanitize_log(run_id)}': path escapes {runs_root}")
    run_dir.mkdir(parents=True, exist_ok=True)
    last_config_file = Path("state/last_config.json").resolve()
    run_config_path = (run_dir / "config.json").resolve()
    if last_config_file.exists() and not run_config_path.exists() and run_config_path.is_relative_to(run_dir):
        shutil.copy2(last_config_file, run_config_path)
    log_path = (run_dir / "run.log").resolve()
    if not log_path.is_relative_to(run_dir):
        raise ValueError(f"Log path escapes run directory: {sanitize_log(log_path)}")
    configure_logging(log_path)

    safe_run_id = sanitize_log(run_id)
    state = StateStore(Path("state/night_shift_state.json").resolve())
    if run_mode == "resumed":
        skipped_count = sum(
            1
            for r in state.all_records()
            if r.get("status") == "FIXED" or r.get("last_run_id") == safe_run_id
        )
        logger.info(
            "=== RESUMING RUN %s (skipping %d already-processed issues) ===",
            safe_run_id,
            skipped_count,
        )
    elif run_mode == "explicit":
        logger.info("Using explicit --run-id '%s'", safe_run_id)
    else:
        logger.info("Started new run '%s' (recorded in %s)", safe_run_id, active_run_file)

    trace_path = (run_dir / "omega_trace.json").resolve()
    if not trace_path.is_relative_to(run_dir):
        raise ValueError(f"Trace path escapes run directory: {sanitize_log(trace_path)}")
    sink = FileTraceSink(trace_path)
    set_trace_sink(sink)

    base_branch = recover_and_prepare_repo(
        target_repo,
        safe_base_branch,
        force_clean=(run_mode == "resumed"),
    )
    state_snapshot_path = (run_dir / "state_snapshot.json").resolve()
    reports_root = Path("reports").resolve()
    report_path = (reports_root / "morning_report.md").resolve()
    run_report_path = (run_dir / "morning_report.md").resolve()
    if not run_report_path.is_relative_to(run_dir):
        raise ValueError(f"Report path escapes run directory: {sanitize_log(run_report_path)}")

    deadline = time.monotonic() + (args.max_hours * 3600)
    processed_this_run = 0
    attempted_this_run: set[str] = (
        {
            r["key"]
            for r in state.all_records()
            if r.get("last_run_id") == safe_run_id and r.get("key")
        }
        if run_mode == "resumed"
        else set()
    )
    completed = False

    try:
        while time.monotonic() < deadline:
            if processed_this_run >= args.max_issues:
                if args.poll_interval <= 0:
                    break
                remaining = int(deadline - time.monotonic())
                sleep_for = min(args.poll_interval, max(0, remaining))
                if sleep_for <= 0:
                    break
                logger.info(
                    "Standby heartbeat: no eligible issues to process; next poll in %ds (remaining shift: %dm)",
                    sleep_for,
                    remaining // 60,
                )
                time.sleep(sleep_for)
                continue

            try:
                issues = fetch_open_python_issues(args.project, limit=1500)
            except Exception as exc:
                logger.warning(
                    "Failed to fetch SonarQube issues (%s); will retry on next poll.",
                    sanitize_log(exc),
                )
                if args.poll_interval <= 0:
                    break
                remaining = int(deadline - time.monotonic())
                sleep_for = min(args.poll_interval, max(0, remaining))
                if sleep_for <= 0:
                    break
                time.sleep(sleep_for)
                continue
            # Line 419: cap at 10 issues per rule per batch so it doesn't loop on 500 S9000s
            pending = triage_issues(
                issues,
                lambda k: state.is_processed(k) or k in attempted_this_run,
                max_per_rule=10,
            )
            logger.info("[Run %s] Found %d open Python issues (%d unprocessed, sorted by severity).", safe_run_id, len(issues), len(pending))

            if not pending:
                if args.poll_interval <= 0:
                    break
                remaining = int(deadline - time.monotonic())
                sleep_for = min(args.poll_interval, max(0, remaining))
                if sleep_for <= 0:
                    break
                logger.info(
                    "Standby heartbeat: no eligible issues to process; next poll in %ds (remaining shift: %dm)",
                    sleep_for,
                    remaining // 60,
                )
                time.sleep(sleep_for)
                continue

            for issue in pending:
                if processed_this_run >= args.max_issues or time.monotonic() >= deadline:
                    break
                try:
                    rec = process_issue(
                        repo=target_repo,
                        base_branch=base_branch,
                        issue=issue,
                        max_retries=args.retries,
                        push=args.push,
                        create_pr=args.pr,
                        test_cmd=test_cmd,
                        direct_tirion=args.direct_tirion,
                        run_id=safe_run_id,
                    )
                except Exception as exc:
                    logger.exception(
                        "Unexpected error processing issue %s; rolling back and continuing shift: %s",
                        sanitize_log(issue.key),
                        sanitize_log(exc),
                    )
                    try:
                        rollback_branch(target_repo, base_branch, issue.branch_name)
                    except Exception:
                        logger.exception(
                            "Rollback failed after unexpected error on issue %s.",
                            sanitize_log(issue.key),
                        )
                    attempted_this_run.add(issue.key)
                    continue
                rec.last_run_id = safe_run_id
                state.record(rec)
                if state_snapshot_path.is_relative_to(run_dir):
                    state.write_snapshot(state_snapshot_path, run_id=safe_run_id)
                attempted_this_run.add(issue.key)
                processed_this_run += 1

            if args.poll_interval <= 0:
                break
        completed = True
    except KeyboardInterrupt:
        logger.warning("Run '%s' interrupted; preserving %s for auto-resume.", safe_run_id, active_run_file)
        raise
    except Exception:
        logger.exception("Run '%s' failed with unhandled error; preserving %s for auto-resume.", safe_run_id, active_run_file)
        raise
    finally:
        sink.flush()
        set_trace_sink(None)

    if completed:
        run_records = [r for r in state.all_records() if r.get("last_run_id") == safe_run_id]
        write_morning_report(
            run_records,
            report_path,
            args.project,
            run_id=safe_run_id,
            allowed_root=reports_root,
        )
        write_morning_report(
            run_records,
            run_report_path,
            args.project,
            run_id=safe_run_id,
            allowed_root=runs_root,
        )
        if state_snapshot_path.is_relative_to(run_dir):
            state.write_snapshot(state_snapshot_path, run_id=safe_run_id)
        if active_run_file.exists() and active_run_file.read_text(encoding="utf-8").strip() == run_id:
            active_run_file.unlink()
        active_pid_file = Path("state/active_pid.txt").resolve()
        active_pid_file.unlink(missing_ok=True)

        send_slack_summary(run_records, args.project, run_id=safe_run_id)

    logger.info(
        "Shift complete. Report: %s | Omega trace: %s | Log: %s",
        sanitize_log(report_path),
        sanitize_log(trace_path),
        sanitize_log(log_path),
    )


if __name__ == "__main__":
    main()
