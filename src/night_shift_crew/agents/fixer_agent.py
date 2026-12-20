"""Fixer Agent.

Invokes Tirion on an isolated git branch via ``omega subagent run`` (so every
fix session is natively tracked by ``omega subagent list`` and replayable),
with automatic fallback to direct ``tirion`` when ``omega`` is unavailable or
when ``--direct-tirion`` is requested.
"""

from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
from omega_client import traced

from night_shift_crew.agents.scanner_agent import SonarIssue

_ANSI_RE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
_TOKENS_RE = re.compile(
    r"\b(\d{1,3}(?:,\d{3}){1,6}|\d{1,18})[ \t]+input[ \t]+and[ \t]+(\d{1,3}(?:,\d{3}){1,6}|\d{1,18})[ \t]+output[ \t]+tokens\b",
    re.IGNORECASE,
)
_TOOL_CALLS_RE = re.compile(
    r"\b(\d{1,3}(?:,\d{3}){1,6}|\d{1,18})[ \t]+tool[ \t]+calls?\b",
    re.IGNORECASE,
)


def parse_tirion_metrics(output: str) -> dict[str, int]:
    """Parse token counts and tool calls from Tirion stdout/stderr output."""
    metrics = {"input_tokens": 0, "output_tokens": 0, "tool_calls": 0}
    if not output:
        return metrics

    cleaned = _ANSI_RE.sub("", output)

    token_matches = _TOKENS_RE.findall(cleaned)
    if token_matches:
        raw_in, raw_out = token_matches[-1]
        metrics["input_tokens"] = int(raw_in.replace(",", ""))
        metrics["output_tokens"] = int(raw_out.replace(",", ""))

    tool_matches = _TOOL_CALLS_RE.findall(cleaned)
    if tool_matches:
        metrics["tool_calls"] = int(tool_matches[-1].replace(",", ""))

    return metrics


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
    stdout_lines: list[str] = []
    stderr_lines: list[str] = []

    def _stream(stream, collector: list[str], target) -> None:
        for line in stream:
            collector.append(line)
            target.write(line)
            target.flush()

    proc = subprocess.Popen(
        safe_cmd,
        cwd=run_cwd,
        shell=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert proc.stdout is not None
    assert proc.stderr is not None
    stdout_thread = threading.Thread(
        target=_stream,
        args=(proc.stdout, stdout_lines, sys.stdout),
        daemon=True,
    )
    stderr_thread = threading.Thread(
        target=_stream,
        args=(proc.stderr, stderr_lines, sys.stderr),
        daemon=True,
    )
    stdout_thread.start()
    stderr_thread.start()
    try:
        returncode = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        stdout_thread.join(timeout=2.0)
        stderr_thread.join(timeout=2.0)
        raise subprocess.TimeoutExpired(
            cmd=safe_cmd,
            timeout=timeout,
            output="".join(stdout_lines),
            stderr="".join(stderr_lines),
        )
    stdout_thread.join(timeout=5.0)
    stderr_thread.join(timeout=5.0)
    elapsed = time.monotonic() - started
    stdout_text = "".join(stdout_lines)
    stderr_text = "".join(stderr_lines)
    res = subprocess.CompletedProcess(
        args=safe_cmd,
        returncode=returncode,
        stdout=stdout_text,
        stderr=stderr_text,
    )

    # omega subagent run enforces its own 300s cap and exits with code 1
    if use_omega and res.returncode != 0 and elapsed >= 118.0:
        raise subprocess.TimeoutExpired(
            cmd=safe_cmd,
            timeout=int(elapsed),
            output=stdout_text,
            stderr=stderr_text,
        )

    return res