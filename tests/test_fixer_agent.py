"""Unit tests for the Fixer Agent."""

from pathlib import Path
import sys

import pytest

from night_shift_crew.agents.fixer_agent import (
    build_prompt,
    build_tirion_command,
    parse_tirion_metrics,
    run_tirion_fix,
)
from night_shift_crew.agents.scanner_agent import SonarIssue


def test_build_tirion_command_uses_omega_subagent_run(tmp_path: Path) -> None:
    cmd, run_cwd = build_tirion_command(tmp_path, "Fix line 10", use_omega=True)

    assert cmd == [
        "omega",
        "subagent",
        "run",
        "--command",
        "tirion",
        "--arg",
        "--prompt",
        "--arg",
        "-",
        "--task",
        "Fix line 10",
        "--cwd",
        str(tmp_path),
    ]
    assert run_cwd is None


def test_build_tirion_command_includes_optional_store_path(tmp_path: Path) -> None:
    store = tmp_path / "sessions.json"
    cmd, run_cwd = build_tirion_command(
        tmp_path,
        "Fix line 10",
        use_omega=True,
        store_path=store,
    )

    assert cmd[-2:] == ["--store", str(store)]
    assert run_cwd is None


def test_build_tirion_command_direct_fallback(tmp_path: Path) -> None:
    cmd, run_cwd = build_tirion_command(tmp_path, "Fix line 10", use_omega=False)

    assert cmd == ["tirion", "--prompt", "Fix line 10"]
    assert run_cwd == tmp_path


def test_build_prompt_includes_retry_error_and_forbids_suppressions(tmp_path: Path) -> None:
    target = tmp_path / "pkg" / "sample.py"
    target.parent.mkdir(parents=True)
    target.write_text("value = 1\n", encoding="utf-8")

    issue = SonarIssue("k12345678", "pkg/sample.py", 1, "python:S123", "Replace value", "MAJOR")
    prompt = build_prompt(tmp_path, issue, previous_error="Blast-radius violation: touched other.py")

    assert "Blast-radius violation: touched other.py" in prompt
    assert "# NOSONAR" in prompt
    assert "# noqa" in prompt
    assert "pkg/sample.py" in prompt
    assert "value = 1" in prompt


def test_parse_tirion_metrics_completed_format() -> None:
    stderr = (
        "some progress line\n"
        "tirion: completed in 58s · 4 tool calls · 1 file · qwen3.5:9b · "
        "62,289 input and 496 output tokens · $0.00\n"
    )
    assert parse_tirion_metrics(stderr) == {
        "input_tokens": 62289,
        "output_tokens": 496,
        "tool_calls": 4,
    }


def test_parse_tirion_metrics_cancelled_format() -> None:
    stderr = (
        "tirion: cancelled after 1m 59s · 20 tool calls · 13 failed · 1 file · "
        "qwen3.5:9b · 320,430 input and 5,198 output tokens · $0.00"
    )
    assert parse_tirion_metrics(stderr) == {
        "input_tokens": 320430,
        "output_tokens": 5198,
        "tool_calls": 20,
    }


def test_parse_tirion_metrics_missing_or_empty_returns_zeros() -> None:
    expected = {"input_tokens": 0, "output_tokens": 0, "tool_calls": 0}
    assert parse_tirion_metrics("") == expected
    assert parse_tirion_metrics("tirion: unexpected error without usage summary") == expected


def test_parse_tirion_metrics_tokens_without_tool_calls() -> None:
    stderr = "tirion: completed in 10s · 1,250 input and 300 output tokens · $0.00"
    assert parse_tirion_metrics(stderr) == {
        "input_tokens": 1250,
        "output_tokens": 300,
        "tool_calls": 0,
    }


def test_parse_tirion_metrics_strips_ansi_escape_sequences() -> None:
    output = (
        "\x1b[2m\x1b[32mtirion:\x1b[0m completed in \x1b[1m42s\x1b[0m · "
        "\x1b[36m6\x1b[0m tool calls · 1 file · qwen3.5:9b · "
        "\x1b[33m48,120\x1b[0m input and \x1b[33m1,024\x1b[0m output tokens · $0.00\n"
    )
    assert parse_tirion_metrics(output) == {
        "input_tokens": 48120,
        "output_tokens": 1024,
        "tool_calls": 6,
    }


def test_run_tirion_fix_captures_and_streams_stdout_and_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target = tmp_path / "pkg" / "sample.py"
    target.parent.mkdir(parents=True)
    target.write_text("x = 1\n", encoding="utf-8")
    issue = SonarIssue("k123", "pkg/sample.py", 1, "python:S100", "msg", "MAJOR")

    script = (
        "import sys; "
        "sys.stdout.write('\\x1b[32mtirion: completed in 12s · 3 tool calls · "
        "15,400 input and 640 output tokens · $0.00\\x1b[0m\\n'); "
        "sys.stderr.write('stderr diagnostic line\\n')"
    )
    monkeypatch.setattr(
        "night_shift_crew.agents.fixer_agent.build_tirion_command",
        lambda *_a, **_kw: ([sys.executable, "-c", script], tmp_path),
    )

    res = run_tirion_fix(tmp_path, issue, direct_tirion=True)

    assert res.returncode == 0
    assert "15,400 input and 640 output tokens" in res.stdout
    assert "stderr diagnostic line" in res.stderr
    assert parse_tirion_metrics(res.stdout + "\n" + res.stderr) == {
        "input_tokens": 15400,
        "output_tokens": 640,
        "tool_calls": 3,
    }

    captured = capsys.readouterr()
    assert "15,400 input and 640 output tokens" in captured.out
    assert "stderr diagnostic line" in captured.err
