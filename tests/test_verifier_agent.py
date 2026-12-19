"""Unit tests for the Gatekeeper / Verifier Agent."""

from pathlib import Path
import shutil
import subprocess

import pytest

from night_shift_crew.agents.scanner_agent import SonarIssue
from night_shift_crew.agents.verifier_agent import (
    capture_diff,
    check_diff_guardrails,
    commit_and_publish,
    validate_branch_name,
)


def _git(repo: Path, *args: str) -> None:
    git_bin = shutil.which("git")
    assert git_bin is not None, "git executable is required for verifier tests"
    subprocess.run(
        [git_bin, *args],
        cwd=repo,
        shell=False,
        check=True,
        capture_output=True,
        text=True,
    )


def _init_repo(repo: Path) -> tuple[Path, Path, list[str]]:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "tester@example.com")
    _git(repo, "config", "user.name", "Night Shift Tester")

    lines = [f"item_{idx} = {idx}" for idx in range(1, 81)]
    target = repo / "app.py"
    other = repo / "other.py"
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    other.write_text("helper = 1\n", encoding="utf-8")

    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial commit")
    return target, other, lines


@pytest.mark.parametrize(
    "branch",
    [
        "main",
        "dev",
        "feature/fix-issue",
        "night-shift/python-S123-abcd1234",
        "release_1.2",
    ],
)
def test_validate_branch_name_accepts_valid_names(branch: str) -> None:
    assert validate_branch_name(branch) == branch


@pytest.mark.parametrize(
    "branch",
    [
        "--upload-pack=sh",
        "-D",
        "feature..branch",
        "feature//branch",
        "branch.lock",
        "has space",
        "trailing/",
        "",
    ],
)
def test_validate_branch_name_rejects_invalid_names(branch: str) -> None:
    with pytest.raises(ValueError):
        validate_branch_name(branch)


def test_guardrails_rejects_no_changes(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)

    passed, reason = check_diff_guardrails(repo, "app.py")

    assert not passed
    assert "NO_CHANGES" in reason


def test_guardrails_rejects_out_of_scope_file(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _target, other, _lines = _init_repo(repo)
    other.write_text("helper = 2\n", encoding="utf-8")

    passed, reason = check_diff_guardrails(repo, "app.py")

    assert not passed
    assert "other.py" in reason


def test_guardrails_rejects_excessive_deletions(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    target, _other, lines = _init_repo(repo)
    target.write_text("\n".join(lines[:20]) + "\n", encoding="utf-8")

    passed, reason = check_diff_guardrails(repo, "app.py", max_deletions=50)

    assert not passed
    assert "60" in reason
    assert "50" in reason


@pytest.mark.parametrize(
    "comment",
    [
        "# NOSONAR",
        "#nosonar",
        "# noqa",
        "# NOQA: E501",
    ],
)
def test_guardrails_rejects_suppression_comments(tmp_path: Path, comment: str) -> None:
    repo = tmp_path / "repo"
    target, _other, lines = _init_repo(repo)
    updated = lines.copy()
    updated[0] = f"item_1 = 1  {comment}"
    target.write_text("\n".join(updated) + "\n", encoding="utf-8")

    passed, reason = check_diff_guardrails(repo, "app.py")

    assert not passed
    assert "Anti-cheat" in reason


def test_guardrails_passes_clean_edit_and_captures_diff(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    target, _other, lines = _init_repo(repo)
    updated = lines.copy()
    updated[0] = "item_1 = 999"
    target.write_text("\n".join(updated) + "\n", encoding="utf-8")

    passed, reason = check_diff_guardrails(repo, "app.py")
    diff = capture_diff(repo)

    assert passed
    assert reason == ""
    assert "-item_1 = 1" in diff
    assert "+item_1 = 999" in diff


def test_commit_and_publish_formats_pr_body_with_three_gate_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def fake_run_cmd(
        cmd: list[str],
        cwd: Path,
        check: bool = False,
        capture: bool = True,
        timeout: int | None = None,
    ) -> subprocess.CompletedProcess:
        calls.append(cmd)
        if cmd[:3] == ["gh", "pr", "create"]:
            return subprocess.CompletedProcess(
                args=cmd,
                returncode=0,
                stdout="https://github.com/org/repo/pull/42\n",
                stderr="",
            )
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr("night_shift_crew.agents.verifier_agent.run_cmd", fake_run_cmd)

    issue = SonarIssue(
        key="k_pr_12345678",
        file_path="pkg/parser.py",
        line=88,
        rule="python:S5779",
        message="Avoid bare except clause.",
        severity="CRITICAL",
    )

    pr_url = commit_and_publish(
        repo=tmp_path,
        issue=issue,
        has_uncommitted=False,
        push=True,
        create_pr=True,
        test_runner="python -m unittest",
    )

    assert pr_url == "https://github.com/org/repo/pull/42"
    pr_cmd = next(cmd for cmd in calls if cmd[:3] == ["gh", "pr", "create"])
    body = pr_cmd[pr_cmd.index("--body") + 1]

    assert "`python:S5779`" in body
    assert "`CRITICAL`" in body
    assert "`pkg/parser.py:88`" in body
    assert "Avoid bare except clause." in body
    assert "Gate 1" in body
    assert "# NOSONAR" in body and "# noqa" in body
    assert "Gate 2" in body and "`python -m unittest`" in body
    assert "Gate 3" in body and "reports/morning_report.md" in body
    assert issue.branch_name in body
