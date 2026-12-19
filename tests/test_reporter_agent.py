"""Unit tests for the Scribe / Reporter Agent."""

from pathlib import Path
import re

import pytest

from night_shift_crew.agents.reporter_agent import write_morning_report


def test_write_morning_report_renders_all_sections_and_html_summary(tmp_path: Path) -> None:
    report_path = tmp_path / "morning_report.md"
    records = [
        {
            "key": "k1",
            "rule": "python:S5779",
            "file_path": "pkg/a.py",
            "line": 12,
            "status": "FIXED",
            "branch": "night-shift/python-S5779-11111111",
            "attempts": 1,
            "duration_sec": 18.4,
            "error": "",
            "pr_url": "https://github.com/org/repo/pull/7",
            "diff": "diff --git a/pkg/a.py b/pkg/a.py\n--- a/pkg/a.py\n+++ b/pkg/a.py\n@@ -12 +12 @@\n-bad()\n+good()\n",
            "test_runner": "python -m unittest",
        },
        {
            "key": "k2",
            "rule": "python:S8786",
            "file_path": "pkg/b.py",
            "line": 44,
            "status": "GUARDRAIL_REJECTED",
            "branch": "night-shift/python-S8786-22222222",
            "attempts": 2,
            "duration_sec": 32.1,
            "error": "Anti-cheat violation: added suppression comment '# NOSONAR'",
            "pr_url": "",
            "diff": "",
            "test_runner": "python -m unittest",
        },
        {
            "key": "k3",
            "rule": "python:S930",
            "file_path": "pkg/c.py",
            "line": 99,
            "status": "FAILED",
            "branch": "night-shift/python-S930-33333333",
            "attempts": 2,
            "duration_sec": 41.0,
            "error": "FAILED (failures=3)",
            "pr_url": "",
            "diff": "",
            "test_runner": "python -m unittest",
        },
    ]

    write_morning_report(
        records,
        report_path,
        "demo/repo",
        run_id="20261219_220000",
        allowed_root=tmp_path,
    )
    text = report_path.read_text(encoding="utf-8")

    assert "> **Shift Handoff:** Coffee's ready — base branch is untouched." in text
    assert "- **Run ID:** `20261219_220000`" in text
    assert "## Executive Scoreboard" in text
    assert "| Total Processed | 3 |" in text
    assert "| Fixed & Verified (3-Gate green) | 1 |" in text
    assert "| Guardrail Rejected | 1 |" in text
    assert "| Test Failed | 1 |" in text
    assert "## Issue Log" in text
    assert "Verified (python -m unittest)" in text
    assert "pytest" not in text.lower()
    assert "## What Went Wrong (Honest Callout)" in text
    assert "Anti-cheat violation: added suppression comment '# NOSONAR'" in text
    assert "FAILED (failures=3)" in text
    assert "## Verified Patches" in text
    assert "<details>" in text
    assert "```diff" in text
    assert "+good()" in text

    summaries = re.findall(r"<summary>(.*?)</summary>", text, flags=re.DOTALL)
    assert len(summaries) == 1
    assert "<code>python:S5779</code>" in summaries[0]
    assert '<a href="https://github.com/org/repo/pull/7">PR</a>' in summaries[0]
    assert "<code>python -m unittest</code>" in summaries[0]
    assert "`" not in summaries[0]


def test_write_morning_report_uses_code_tag_for_branch_without_pr(tmp_path: Path) -> None:
    report_path = tmp_path / "morning_report.md"
    records = [
        {
            "key": "k1",
            "rule": "python:S100",
            "file_path": "pkg/a.py",
            "line": 5,
            "status": "FIXED",
            "branch": "night-shift/python-S100-11111111",
            "attempts": 1,
            "duration_sec": 5.0,
            "error": "",
            "pr_url": "",
            "diff": "--- a/pkg/a.py\n+++ b/pkg/a.py\n@@ -1 +1 @@\n-x=1\n+x=2\n",
            "test_runner": "uv run pytest -q",
        }
    ]

    write_morning_report(records, report_path, "demo/repo", allowed_root=tmp_path)
    text = report_path.read_text(encoding="utf-8")

    summaries = re.findall(r"<summary>(.*?)</summary>", text, flags=re.DOTALL)
    assert len(summaries) == 1
    assert "<code>night-shift/python-S100-11111111</code>" in summaries[0]
    assert "`" not in summaries[0]


def test_write_morning_report_rejects_unsafe_paths(tmp_path: Path) -> None:
    root = tmp_path / "reports"
    root.mkdir()

    with pytest.raises(ValueError):
        write_morning_report([], root / ".." / "escape.md", "demo/repo", allowed_root=root)

    with pytest.raises(ValueError):
        write_morning_report([], tmp_path / "outside.md", "demo/repo", allowed_root=root)

    with pytest.raises(ValueError):
        write_morning_report([], root / "report.txt", "demo/repo", allowed_root=root)
