"""Unit tests for the Fixer Agent."""

from pathlib import Path

from night_shift_crew.agents.fixer_agent import build_prompt, build_tirion_command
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
