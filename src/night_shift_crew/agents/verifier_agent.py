"""Gatekeeper / Verifier Agent.

Runs 3-Gate Verification on every candidate fix before it can be committed:
    - Gate 1: Blast-Radius & Anti-Cheat Guard (`check_diff_guardrails`)
    - Gate 2: Test Suite (`run_pytest`)
    - Gate 3: Diff Capture (`capture_diff`)

Also manages isolated git branch lifecycle, crash recovery, rollback, and
optional push / PR publishing.
"""

from pathlib import Path
import re
import shutil
import subprocess

from omega_client import traced

from night_shift_crew.agents.scanner_agent import SonarIssue

SUPPRESSION_COMMENT_RE = re.compile(r"#\s*(?:NOSONAR|noqa)\b", re.IGNORECASE)
BRANCH_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/\-]{0,127}$")


def validate_branch_name(branch: str) -> str:
    """Validate a git branch name to prevent CLI argument injection (S8705)."""
    candidate = branch.strip()
    if (
        not BRANCH_NAME_RE.fullmatch(candidate)
        or ".." in candidate
        or candidate.endswith("/")
        or candidate.endswith(".lock")
        or "//" in candidate
    ):
        raise ValueError(f"Invalid git branch name: {candidate!r}")
    return candidate


def _resolve_executable(executable: str) -> str:
    """Resolve an executable safely via PATH without invoking a shell."""
    resolved = shutil.which(executable)
    if not resolved:
        raise FileNotFoundError(f"Required executable not found on PATH: {executable}")
    return resolved


def run_cmd(
    cmd: list[str],
    cwd: Path,
    check: bool = False,
    capture: bool = True,
    timeout: int | None = None,
) -> subprocess.CompletedProcess:
    if not cmd:
        raise ValueError("Command cannot be empty")
    safe_cmd = [_resolve_executable(cmd[0]), *cmd[1:]]
    print(f"\n$ {' '.join(cmd)}")
    return subprocess.run(
        safe_cmd,
        cwd=cwd,
        shell=False,
        text=True,
        capture_output=capture,
        check=check,
        timeout=timeout,
    )


def recover_and_prepare_repo(repo: Path, base_branch: str) -> str:
    safe_base = validate_branch_name(base_branch)
    current = run_cmd(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo, check=True
    ).stdout.strip()
    status = run_cmd(["git", "status", "--porcelain"], cwd=repo, check=True).stdout.strip()

    # Auto-recover if a previous run crashed mid-fix on a night-shift branch
    if current.startswith("night-shift/"):
        print(f"CRASH RECOVERY: Found interrupted branch '{current}'. Cleaning up...")
        run_cmd(["git", "reset", "--hard"], cwd=repo)
        run_cmd(["git", "clean", "-fd"], cwd=repo)
        run_cmd(["git", "checkout", safe_base], cwd=repo, check=True)
        run_cmd(["git", "branch", "-D", validate_branch_name(current)], cwd=repo)
        return safe_base

    if status:
        raise RuntimeError(
            f"Target repo on '{current}' has uncommitted changes. Commit or stash them first."
        )
    if current != safe_base:
        run_cmd(["git", "checkout", safe_base], cwd=repo, check=True)
    return safe_base


def checkout_fresh_branch(repo: Path, branch: str) -> None:
    safe_branch = validate_branch_name(branch)
    # Delete stale branch if a prior crash left it behind
    existing = run_cmd(["git", "branch", "--list", safe_branch], cwd=repo, check=True).stdout.strip()
    if existing:
        run_cmd(["git", "branch", "-D", safe_branch], cwd=repo, check=True)
    run_cmd(["git", "checkout", "-b", safe_branch], cwd=repo, check=True)


def has_changes(repo: Path, base_branch: str) -> tuple[bool, bool]:
    """Returns (has_uncommitted, has_commits_ahead)."""
    safe_base = validate_branch_name(base_branch)
    diff_status = run_cmd(["git", "status", "--porcelain"], cwd=repo, check=True).stdout.strip()
    commits_ahead = run_cmd(
        ["git", "rev-list", "--count", f"{safe_base}..HEAD"], cwd=repo, check=True
    ).stdout.strip()
    return bool(diff_status), commits_ahead != "0"


def _normalize_repo_path(path_str: str) -> str:
    return Path(path_str.strip()).as_posix().removeprefix("./")


@traced(name="gate1_diff_guardrails", kind="tool")
def check_diff_guardrails(
    repo: Path,
    expected_file: str,
    max_deletions: int = 50,
    base_ref: str | None = None,
) -> tuple[bool, str]:
    """Gate 1: Blast-radius and anti-cheat guard over the git diff.

    Returns (passed, reason). When passed is True, reason is empty.
    """
    ref_args = [base_ref] if base_ref else []
    names_out = run_cmd(["git", "diff", "--name-only", *ref_args], cwd=repo, check=True).stdout
    modified_files = [_normalize_repo_path(line) for line in names_out.splitlines() if line.strip()]

    if not modified_files:
        return False, "NO_CHANGES: No files were modified."

    expected_norm = _normalize_repo_path(expected_file)
    out_of_scope = [f for f in modified_files if f != expected_norm]
    if out_of_scope:
        return (
            False,
            f"Blast-radius violation: modified file(s) outside '{expected_norm}': "
            f"{', '.join(out_of_scope)}",
        )

    numstat_out = run_cmd(["git", "diff", "--numstat", *ref_args], cwd=repo, check=True).stdout
    total_deletions = 0
    for line in numstat_out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[1].isdigit():
            total_deletions += int(parts[1])

    if total_deletions > max_deletions:
        return (
            False,
            f"Excessive deletions: {total_deletions} deleted lines exceed max_deletions={max_deletions}.",
        )

    diff_text = run_cmd(["git", "diff", *ref_args], cwd=repo, check=True).stdout
    for line in diff_text.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            match = SUPPRESSION_COMMENT_RE.search(line)
            if match:
                return (
                    False,
                    f"Anti-cheat violation: added suppression comment '{match.group(0)}' "
                    f"in line: {line[1:].strip()[:120]}",
                )

    return True, ""


@traced(name="gate2_test_suite", kind="tool", capture_output=False)
def run_pytest(repo: Path, timeout: int = 120, test_cmd: list[str] | None = None) -> tuple[bool, str]:
    """Gate 2: Run the verification test suite."""
    cmd = test_cmd or ["uv", "run", "pytest", "-q", "--tb=short"]
    res = run_cmd(
        cmd,
        cwd=repo,
        capture=True,
        timeout=timeout,
    )
    output = (res.stdout or "") + (res.stderr or "")
    tail = "\n".join(output.splitlines()[-25:])
    print(tail)
    return res.returncode == 0, output


@traced(name="gate3_capture_diff", kind="tool", capture_output=False)
def capture_diff(repo: Path, base_ref: str | None = None) -> str:
    """Gate 3: Capture the verified unified git diff."""
    ref_args = [base_ref] if base_ref else []
    res = run_cmd(["git", "diff", *ref_args], cwd=repo, check=True)
    return res.stdout or ""


def commit_and_publish(
    repo: Path,
    issue: SonarIssue,
    has_uncommitted: bool,
    push: bool = False,
    create_pr: bool = False,
    test_runner: str = "",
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
            runner_label = f"`{test_runner}`" if test_runner else "configured test suite"
            pr_body = (
                "Automated fix by **Night Shift Crew**.\n\n"
                "### SonarQube Issue\n"
                f"- **Rule:** `{issue.rule}`\n"
                f"- **Severity:** `{issue.severity}`\n"
                f"- **Location:** `{issue.file_path}:{issue.line}`\n"
                f"- **Message:** {issue.message}\n\n"
                "### 3-Gate Verification Passed\n"
                "- **Gate 1 — Blast-Radius & Anti-Cheat Diff Guard:** "
                "`0` out-of-scope files, no `# NOSONAR` / `# noqa` suppressions\n"
                f"- **Gate 2 — Test Suite Passed:** {runner_label}\n"
                "- **Gate 3 — Diff Capture:** Unified diff captured for `reports/morning_report.md`\n\n"
                "### Safety\n"
                f"- Isolated branch (`{issue.branch_name}`) — base branch untouched."
            )
            pr_res = run_cmd(
                [
                    "gh", "pr", "create",
                    "--title", f"fix({issue.file_path}): resolve SonarQube {issue.rule}",
                    "--body", pr_body,
                ],
                cwd=repo,
                check=False,
            )
            if pr_res.returncode == 0:
                pr_url = pr_res.stdout.strip()
    return pr_url


def rollback_branch(repo: Path, base_branch: str, branch: str) -> None:
    safe_base = validate_branch_name(base_branch)
    safe_branch = validate_branch_name(branch)
    run_cmd(["git", "reset", "--hard"], cwd=repo)
    run_cmd(["git", "clean", "-fd"], cwd=repo)
    run_cmd(["git", "checkout", safe_base], cwd=repo)
    run_cmd(["git", "branch", "-D", safe_branch], cwd=repo)
