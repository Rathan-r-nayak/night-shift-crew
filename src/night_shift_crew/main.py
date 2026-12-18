import argparse
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import subprocess
import sys
import time

from omega_client import FileTraceSink, set_trace_sink, traced

from night_shift_crew.reporter import write_morning_report
from night_shift_crew.sonar_scanner import SonarIssue, fetch_open_python_issues
from night_shift_crew.state import IssueRecord, StateStore
from night_shift_crew.tirion_fixer import run_tirion_fix
from night_shift_crew.verifier import (
    checkout_fresh_branch,
    commit_and_publish,
    has_changes,
    recover_and_prepare_repo,
    rollback_branch,
    run_cmd,
    run_pytest,
)

IST = timezone(timedelta(hours=5, minutes=30), "IST")
logger = logging.getLogger(__name__)


def configure_logging(log_path: Path) -> None:
    class ISTFormatter(logging.Formatter):
        def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
            dt = datetime.fromtimestamp(record.created, tz=IST)
            return dt.strftime(datefmt or "%Y-%m-%d %H:%M:%S IST")

    formatter = ISTFormatter("%(asctime)s [%(levelname)s] %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    root.addHandler(stream_handler)

    file_handler = logging.FileHandler(log_path, mode="a", encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)


def resolve_run_id(explicit_run_id: str | None, active_run_file: Path) -> tuple[str, str]:
    if explicit_run_id and explicit_run_id.strip():
        return explicit_run_id.strip(), "explicit"
    if active_run_file.exists():
        existing = active_run_file.read_text(encoding="utf-8").strip()
        if existing:
            return existing, "resumed"
    run_id = datetime.now(IST).strftime("%Y%m%d_%H%M%S")
    active_run_file.parent.mkdir(parents=True, exist_ok=True)
    active_run_file.write_text(run_id, encoding="utf-8")
    return run_id, "new"


@traced(name="process_issue", kind="chain")
def process_issue(
    repo: Path,
    base_branch: str,
    issue: SonarIssue,
    max_retries: int,
    push: bool,
    create_pr: bool,
) -> IssueRecord:
    start = time.monotonic()
    logger.info("=" * 70)
    logger.info("Target Issue: [%s] %s:%s", issue.rule, issue.file_path, issue.line)
    logger.info("Message: %s", issue.message)

    checkout_fresh_branch(repo, issue.branch_name)
    previous_error = ""
    status = "FAILED"
    pr_url = ""
    attempts = 0

    try:
        for attempt in range(1, max_retries + 2):
            attempts = attempt
            logger.info("--- Attempt %d/%d ---", attempt, max_retries + 1)
            try:
                tirion_res = run_tirion_fix(repo, issue, previous_error=previous_error)
            except subprocess.TimeoutExpired:
                status = "TIMED_OUT"
                previous_error = "Tirion timed out after 180s"
                break

            if tirion_res.returncode != 0:
                previous_error = f"Tirion exited with code {tirion_res.returncode}"
                continue

            uncommitted, ahead = has_changes(repo, base_branch)
            if not uncommitted and not ahead:
                status = "NO_CHANGES"
                previous_error = "Tirion made no file changes"
                break

            passed, pytest_out = run_pytest(repo)
            if passed:
                pr_url = commit_and_publish(
                    repo, issue, has_uncommitted=uncommitted, push=push, create_pr=create_pr
                )
                run_cmd(["git", "checkout", base_branch], cwd=repo, check=True)
                status = "FIXED"
                previous_error = ""
                logger.info("SUCCESS: Verified fix on branch '%s'", issue.branch_name)
                break

            previous_error = pytest_out
            run_cmd(["git", "reset", "--hard", base_branch], cwd=repo)
            run_cmd(["git", "clean", "-fd"], cwd=repo)

        if status != "FIXED":
            raise RuntimeError(previous_error.splitlines()[-1] if previous_error else "Failed")

    except Exception as exc:
        logger.warning("ROLLBACK (%s): %s", status, exc)
        rollback_branch(repo, base_branch, issue.branch_name)

    return IssueRecord(
        key=issue.key,
        rule=issue.rule,
        file_path=issue.file_path,
        line=issue.line,
        status=status,
        branch=issue.branch_name,
        attempts=attempts,
        duration_sec=time.monotonic() - start,
        error=previous_error.splitlines()[-1] if status != "FIXED" else "",
        pr_url=pr_url,
    )


def main() -> None:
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
    args = parser.parse_args()

    target_repo = args.target.resolve()
    if not (target_repo / ".git").exists():
        sys.exit(f"Target is not a git repo: {target_repo}")

    # Resolve crash-resumable runs/<run_id>/ directory, logging, and Omega FileTraceSink
    active_run_file = Path("state/active_run.txt")
    run_id, run_mode = resolve_run_id(args.run_id, active_run_file)
    run_dir = Path("runs") / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    log_path = run_dir / "run.log"
    configure_logging(log_path)

    if run_mode == "resumed":
        logger.info("Resuming interrupted run '%s' from %s", run_id, active_run_file)
    elif run_mode == "explicit":
        logger.info("Using explicit --run-id '%s'", run_id)
    else:
        logger.info("Started new run '%s' (recorded in %s)", run_id, active_run_file)

    trace_path = run_dir / "omega_trace.json"
    sink = FileTraceSink(trace_path)
    set_trace_sink(sink)

    base_branch = recover_and_prepare_repo(target_repo, args.base_branch)
    state = StateStore(Path("state/night_shift_state.json"))
    report_path = Path("reports/morning_report.md")
    run_report_path = run_dir / "morning_report.md"

    deadline = time.monotonic() + (args.max_hours * 3600)
    processed_this_run = 0
    completed = False

    try:
        while processed_this_run < args.max_issues and time.monotonic() < deadline:
            issues = fetch_open_python_issues(args.project, limit=50)
            pending = [i for i in issues if not state.is_processed(i.key)]
            logger.info("[Run %s] Found %d open Python issues (%d unprocessed).", run_id, len(issues), len(pending))

            if not pending:
                if args.poll_interval <= 0:
                    break
                remaining = int(deadline - time.monotonic())
                sleep_for = min(args.poll_interval, max(0, remaining))
                if sleep_for <= 0:
                    break
                logger.info("No pending issues. Sleeping %ds before next SonarQube poll...", sleep_for)
                time.sleep(sleep_for)
                continue

            for issue in pending:
                if processed_this_run >= args.max_issues or time.monotonic() >= deadline:
                    break
                rec = process_issue(
                    repo=target_repo,
                    base_branch=base_branch,
                    issue=issue,
                    max_retries=args.retries,
                    push=args.push,
                    create_pr=args.pr,
                )
                state.record(rec)
                write_morning_report(state.all_records(), report_path, args.project)
                write_morning_report(state.all_records(), run_report_path, args.project)
                processed_this_run += 1

            if args.poll_interval <= 0:
                break
        completed = True
    except KeyboardInterrupt:
        logger.warning("Run '%s' interrupted; preserving %s for auto-resume.", run_id, active_run_file)
        raise
    except Exception:
        logger.exception("Run '%s' failed with unhandled error; preserving %s for auto-resume.", run_id, active_run_file)
        raise
    finally:
        sink.flush()
        set_trace_sink(None)

    if completed and active_run_file.exists():
        if active_run_file.read_text(encoding="utf-8").strip() == run_id:
            active_run_file.unlink()

    logger.info("Shift complete. Report: %s | Omega trace: %s | Log: %s", report_path, trace_path, log_path)


if __name__ == "__main__":
    main()