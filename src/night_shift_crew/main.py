import argparse
from pathlib import Path
import subprocess
import sys
import time

from night_shift_crew.reporter import write_morning_report
from night_shift_crew.sonar_scanner import SonarIssue, fetch_open_python_issues
from night_shift_crew.state import IssueRecord, StateStore
from night_shift_crew.tirion_fixer import run_tirion_fix
from night_shift_crew.verifier import (
    checkout_fresh_branch,
    commit_and_publish,
    ensure_clean_repo,
    has_changes,
    rollback_branch,
    run_cmd,
    run_pytest,
)


def process_issue(
    repo: Path,
    base_branch: str,
    issue: SonarIssue,
    max_retries: int,
    push: bool,
    create_pr: bool,
) -> IssueRecord:
    start = time.monotonic()
    print(f"\n{'=' * 70}")
    print(f"Target Issue: [{issue.rule}] {issue.file_path}:{issue.line}")
    print(f"Message: {issue.message}")

    checkout_fresh_branch(repo, issue.branch_name)
    previous_error = ""
    status = "FAILED"
    pr_url = ""
    attempts = 0

    try:
        for attempt in range(1, max_retries + 2):
            attempts = attempt
            print(f"\n--- Attempt {attempt}/{max_retries + 1} ---")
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
                print(f"\nSUCCESS: Verified fix on branch '{issue.branch_name}'")
                break

            # Failed pytest -> reset edits on this branch before retrying
            previous_error = pytest_out
            run_cmd(["git", "reset", "--hard", base_branch], cwd=repo)
            run_cmd(["git", "clean", "-fd"], cwd=repo)

        if status != "FIXED":
            raise RuntimeError(previous_error.splitlines()[-1] if previous_error else "Failed")

    except Exception as exc:
        print(f"\nROLLBACK ({status}): {exc}")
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
    parser.add_argument("--max-issues", type=int, default=5)
    parser.add_argument("--max-hours", type=float, default=6.0)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--push", action="store_true", help="Push verified branches to origin")
    parser.add_argument("--pr", action="store_true", help="Open GitHub PRs via gh CLI (requires --push)")
    args = parser.parse_args()

    target_repo = args.target.resolve()
    if not (target_repo / ".git").exists():
        sys.exit(f"Target is not a git repo: {target_repo}")

    base_branch = ensure_clean_repo(target_repo)
    state = StateStore(Path("state/night_shift_state.json"))
    report_path = Path("reports/morning_report.md")

    issues = fetch_open_python_issues(args.project, limit=50)
    pending = [i for i in issues if not state.is_processed(i.key)]
    print(f"Found {len(issues)} open Python issues ({len(pending)} unprocessed).")

    deadline = time.monotonic() + (args.max_hours * 3600)
    processed_this_run = 0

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
        processed_this_run += 1

    print(f"\nShift complete. Morning report written to {report_path}")


if __name__ == "__main__":
    main()