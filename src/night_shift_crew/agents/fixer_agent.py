"""Fixer Agent.

Invokes Tirion on an isolated git branch via ``omega subagent run`` (so every
fix session is natively tracked by ``omega subagent list`` and replayable),
with automatic fallback to direct ``tirion`` when ``omega`` is unavailable or
when ``--direct-tirion`` is requested.
"""

from pathlib import Path
import shutil
import subprocess
import time
from omega_client import traced

from night_shift_crew.agents.scanner_agent import SonarIssue


def read_code_snippet(repo: Path, rel_path: str, line: int | None, radius: int = 10) -> str:
    if line is None:
        return ""
    file_path = repo / rel_path
    if not file_path.exists():
        return ""
    lines = file_path.read_text(encoding="utf-8").splitlines()
    start = max(0, line - radius - 1)
    end = min(len(lines), line + radius)
    return "\n".join(f"{i + 1}: {lines[i]}" for i in range(start, end))


def build_prompt(repo: Path, issue: SonarIssue, previous_error: str = "") -> str:
    snippet = read_code_snippet(repo, issue.file_path, issue.line)
    line_str = str(issue.line) if issue.line is not None else "unknown"

    prompt = (
        f"Fix the SonarQube issue in `{issue.file_path}` at line {line_str}.\n"
        f"Rule: {issue.rule}\n"
        f"Issue: {issue.message}\n\n"
    )
    if snippet:
        prompt += f"Code around line {line_str}:\n```python\n{snippet}\n```\n\n"

    if previous_error:
        prompt += (
            "Your previous edit was rejected with this error/feedback:\n"
            f"```\n{previous_error[-1500:]}\n```\n"
            "Fix the issue cleanly while resolving that failure.\n\n"
        )

    prompt += (
        "Rules:\n"
        f"- Use the exact workspace-relative path: `{issue.file_path}`.\n"
        f"- Edit ONLY the code at/around line {line_str} to resolve this specific issue.\n"
        "- Do NOT inspect or modify unrelated functions or regexes.\n"
        "- Do NOT add suppression comments like `# NOSONAR` or `# noqa`.\n"
        "- Do NOT run git commands (no git add, git commit, or git checkout).\n"
        "- Make the edit immediately without running tests yourself (our harness runs verification)."
    )
    return prompt


def build_tirion_command(
    repo: Path,
    prompt: str,
    *,
    use_omega: bool = True,
    store_path: Path | None = None,
) -> tuple[list[str], Path | None]:
    """Build the subprocess command and cwd for launching Tirion.

    When ``use_omega`` is True, returns an ``omega subagent run`` invocation
    that feeds the prompt over stdin to ``tirion --prompt -`` inside ``--cwd``
    while recording the session in the caller's ``.omega/subagent-sessions.json``
    (or ``store_path`` when explicitly provided).
    """
    if use_omega:
        cmd = [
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
            prompt,
            "--cwd",
            str(repo),
        ]
        if store_path is not None:
            cmd.extend(["--store", str(store_path)])
        return cmd, None
    return ["tirion", "--prompt", prompt], repo


@traced(name="tirion_fix", kind="tool")
def run_tirion_fix(
    repo: Path,
    issue: SonarIssue,
    previous_error: str = "",
    timeout: int = 180,
    direct_tirion: bool = False,
    store_path: Path | None = None,
) -> subprocess.CompletedProcess:
    prompt = build_prompt(repo, issue, previous_error=previous_error)
    omega_available = shutil.which("omega") is not None
    use_omega = not direct_tirion and omega_available

    if not direct_tirion and not omega_available:
        print("\n[fixer_agent] 'omega' not found on PATH; falling back to direct tirion.")

    cmd, run_cwd = build_tirion_command(
        repo,
        prompt,
        use_omega=use_omega,
        store_path=store_path,
    )
    resolved_bin = shutil.which(cmd[0])
    if not resolved_bin:
        raise FileNotFoundError(f"Required executable not found on PATH: {cmd[0]}")
    safe_cmd = [resolved_bin, *cmd[1:]]

    if use_omega:
        print(
            f"\n$ omega subagent run --command tirion --arg --prompt --arg - "
            f"--cwd {repo} --task <{issue.rule} @ {issue.file_path}:{issue.line}>"
        )
    else:
        print(f"\n$ tirion --prompt <{issue.rule} @ {issue.file_path}:{issue.line}>")

    started = time.monotonic()
    res = subprocess.run(
        safe_cmd,
        cwd=run_cwd,
        shell=False,
        text=True,
        capture_output=False,  # Streams live to terminal
        timeout=timeout,
    )
    elapsed = time.monotonic() - started

    # omega subagent run enforces its own 300s cap and exits with code 1
    if use_omega and res.returncode != 0 and elapsed >= 118.0:
        raise subprocess.TimeoutExpired(cmd=safe_cmd, timeout=int(elapsed))

    return res