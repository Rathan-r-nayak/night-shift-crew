from pathlib import Path
import subprocess
from night_shift_crew.sonar_scanner import SonarIssue
from omega_client import traced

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
            "Your previous edit caused pytest to fail with this output:\n"
            f"```\n{previous_error[-1500:]}\n```\n"
            "Fix the issue WITHOUT breaking those tests.\n\n"
        )

    prompt += (
        "Rules:\n"
        f"- Use the exact workspace-relative path: `{issue.file_path}`.\n"
        f"- Edit ONLY the code at/around line {line_str} to resolve this specific issue.\n"
        "- Do NOT inspect or modify unrelated functions or regexes.\n"
        "- Do NOT run git commands (no git add, git commit, or git checkout).\n"
        "- Make the edit immediately without running tests yourself (our harness runs pytest)."
    )
    return prompt


@traced(name="tirion_fix", kind="tool")
def run_tirion_fix(
    repo: Path,
    issue: SonarIssue,
    previous_error: str = "",
    timeout: int = 180,
) -> subprocess.CompletedProcess:
    prompt = build_prompt(repo, issue, previous_error=previous_error)
    print(f"\n$ tirion --prompt <{issue.rule} @ {issue.file_path}:{issue.line}>")
    return subprocess.run(
        ["tirion", "--prompt", prompt],
        cwd=repo,
        text=True,
        capture_output=False,  # Streams live to terminal
        timeout=timeout,
    )