from pathlib import Path
import subprocess
from night_shift_crew.sonar_scanner import SonarIssue
from omega_client import traced

def run_cmd(
    cmd: list[str],
    cwd: Path,
    check: bool = False,
    capture: bool = True,
    timeout: int | None = None,
) -> subprocess.CompletedProcess:
    print(f"\n$ {' '.join(cmd)}")
    return subprocess.run(
        cmd,
        cwd=cwd,
        text=True,
        capture_output=capture,
        check=check,
        timeout=timeout,
    )


def recover_and_prepare_repo(repo: Path, base_branch: str) -> str:
    current = run_cmd(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo, check=True
    ).stdout.strip()
    status = run_cmd(["git", "status", "--porcelain"], cwd=repo, check=True).stdout.strip()

    # Auto-recover if a previous run crashed mid-fix on a night-shift branch
    if current.startswith("night-shift/"):
        print(f"CRASH RECOVERY: Found interrupted branch '{current}'. Cleaning up...")
        run_cmd(["git", "reset", "--hard"], cwd=repo)
        run_cmd(["git", "clean", "-fd"], cwd=repo)
        run_cmd(["git", "checkout", base_branch], cwd=repo, check=True)
        run_cmd(["git", "branch", "-D", current], cwd=repo)
        return base_branch

    if status:
        raise RuntimeError(
            f"Target repo on '{current}' has uncommitted changes. Commit or stash them first."
        )
    if current != base_branch:
        run_cmd(["git", "checkout", base_branch], cwd=repo, check=True)
    return base_branch

def checkout_fresh_branch(repo: Path, branch: str) -> None:
    # Delete stale branch if a prior crash left it behind
    existing = run_cmd(["git", "branch", "--list", branch], cwd=repo, check=True).stdout.strip()
    if existing:
        run_cmd(["git", "branch", "-D", branch], cwd=repo, check=True)
    run_cmd(["git", "checkout", "-b", branch], cwd=repo, check=True)


def has_changes(repo: Path, base_branch: str) -> tuple[bool, bool]:
    """Returns (has_uncommitted, has_commits_ahead)."""
    diff_status = run_cmd(["git", "status", "--porcelain"], cwd=repo, check=True).stdout.strip()
    commits_ahead = run_cmd(
        ["git", "rev-list", "--count", f"{base_branch}..HEAD"], cwd=repo, check=True
    ).stdout.strip()
    return bool(diff_status), commits_ahead != "0"

@traced(name="pytest_verify", kind="tool", capture_output=False)
def run_pytest(repo: Path, timeout: int = 120) -> tuple[bool, str]:
    res = run_cmd(["uv", "run", "pytest", "-q", "--tb=short"], cwd=repo, capture=True, timeout=timeout)
    output = (res.stdout or "") + (res.stderr or "")
    tail = "\n".join(output.splitlines()[-25:])
    print(tail)
    return res.returncode == 0, output


def commit_and_publish(
    repo: Path,
    issue: SonarIssue,
    has_uncommitted: bool,
    push: bool = False,
    create_pr: bool = False,
) -> str:
    if has_uncommitted:
        run_cmd(["git", "add", "-A"], cwd=repo, check=True)
        run_cmd(
            ["git", "commit", "-m", f"fix({issue.file_path}): resolve SonarQube {issue.rule}"],
            cwd=repo,
            check=True,
        )

    pr_url = ""
    if push:
        run_cmd(["git", "push", "-u", "origin", issue.branch_name], cwd=repo, check=True)
        if create_pr:
            pr_res = run_cmd(
                [
                    "gh", "pr", "create",
                    "--title", f"fix({issue.file_path}): resolve SonarQube {issue.rule}",
                    "--body", (
                        f"Automated fix by **Night Shift Crew**.\n\n"
                        f"- **Rule:** `{issue.rule}`\n"
                        f"- **Location:** `{issue.file_path}:{issue.line}`\n"
                        f"- **Issue:** {issue.message}\n"
                        f"- **Verification:** `uv run pytest` passed."
                    ),
                ],
                cwd=repo,
                check=False,
            )
            if pr_res.returncode == 0:
                pr_url = pr_res.stdout.strip()
    return pr_url


def rollback_branch(repo: Path, base_branch: str, branch: str) -> None:
    run_cmd(["git", "reset", "--hard"], cwd=repo)
    run_cmd(["git", "clean", "-fd"], cwd=repo)
    run_cmd(["git", "checkout", base_branch], cwd=repo)
    run_cmd(["git", "branch", "-D", branch], cwd=repo)