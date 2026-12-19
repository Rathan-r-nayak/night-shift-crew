"""Explicit 4-agent architecture for Night Shift Crew.

Agents:
    1. Triage / Scanner Agent (`scanner_agent`) — polls SonarQube Cloud, filters
       already-processed issues, and prioritizes by severity (BLOCKER -> INFO).
    2. Fixer Agent (`fixer_agent`) — invokes Tirion on an isolated git branch
       with targeted code context and retry feedback.
    3. Gatekeeper / Verifier Agent (`verifier_agent`) — enforces 3-gate
       verification (diff guardrails, test suite, unified diff capture) and
       handles git branch isolation, rollback, and publishing.
    4. Scribe / Reporter Agent (`reporter_agent`) — generates the markdown
       morning report with summary metrics, verification status, and diffs.
"""

from night_shift_crew.agents.fixer_agent import build_prompt, build_tirion_command, run_tirion_fix
from night_shift_crew.agents.reporter_agent import send_slack_summary, write_morning_report
from night_shift_crew.agents.scanner_agent import (
    SEVERITY_PRIORITY,
    SonarIssue,
    fetch_open_python_issues,
    sort_issues_by_severity,
    triage_issues,
)
from night_shift_crew.agents.verifier_agent import (
    capture_diff,
    check_diff_guardrails,
    checkout_fresh_branch,
    commit_and_publish,
    has_changes,
    recover_and_prepare_repo,
    rollback_branch,
    run_cmd,
    run_pytest,
    validate_branch_name,
)

__all__ = [
    "SEVERITY_PRIORITY",
    "SonarIssue",
    "build_prompt",
    "build_tirion_command",
    "capture_diff",
    "check_diff_guardrails",
    "checkout_fresh_branch",
    "commit_and_publish",
    "fetch_open_python_issues",
    "has_changes",
    "recover_and_prepare_repo",
    "rollback_branch",
    "run_cmd",
    "run_pytest",
    "run_tirion_fix",
    "sort_issues_by_severity",
    "triage_issues",
    "validate_branch_name",
    "send_slack_summary",
    "write_morning_report",
]
