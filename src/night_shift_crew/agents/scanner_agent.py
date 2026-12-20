"""Triage / Scanner Agent.

Polls SonarQube Cloud for open Python issues, filters out already-processed
issues, and sorts pending issues by severity priority:
    BLOCKER -> CRITICAL -> MAJOR -> MINOR -> INFO.
"""

from collections.abc import Callable
from dataclasses import dataclass

import httpx
from omega_client import traced

from night_shift_crew.utils import is_retryable_http_error, retry_with_backoff

SONAR_API = "https://sonarcloud.io/api/issues/search"

SEVERITY_PRIORITY: dict[str, int] = {
    "BLOCKER": 0,
    "CRITICAL": 1,
    "MAJOR": 2,
    "MINOR": 3,
    "INFO": 4,
}


@dataclass(frozen=True)
class SonarIssue:
    key: str
    file_path: str
    line: int | None
    rule: str
    message: str
    severity: str

    @property
    def branch_name(self) -> str:
        rule_slug = self.rule.replace(":", "-")
        return f"night-shift/{rule_slug}-{self.key[-8:]}"

    @property
    def severity_rank(self) -> int:
        return SEVERITY_PRIORITY.get(self.severity.upper(), len(SEVERITY_PRIORITY))


def sort_issues_by_severity(issues: list[SonarIssue]) -> list[SonarIssue]:
    """Return issues sorted by severity priority (BLOCKER -> INFO)."""
    return sorted(issues, key=lambda issue: issue.severity_rank)


@traced(name="triage_issues", kind="chain")
def triage_issues(
    issues: list[SonarIssue],
    is_processed: Callable[[str], bool],
) -> list[SonarIssue]:
    """Filter out already-processed issues and sort remaining by severity."""
    unprocessed = [issue for issue in issues if not is_processed(issue.key)]
    return sort_issues_by_severity(unprocessed)


@traced(name="sonar_fetch_issues", kind="retriever")
def fetch_open_python_issues(project_key: str, limit: int = 50) -> list[SonarIssue]:
    params = {
        "componentKeys": project_key,
        "resolved": "false",
        "languages": "py",
        "ps": min(limit, 100),
    }
    def _fetch() -> dict:
        transport = httpx.HTTPTransport(local_address="0.0.0.0", retries=0)
        with httpx.Client(timeout=30.0, transport=transport) as client:
            resp = client.get(SONAR_API, params=params)
            resp.raise_for_status()
            return resp.json()

    data = retry_with_backoff(
        _fetch,
        retryable_exceptions=(httpx.TransportError, httpx.HTTPStatusError),
        should_retry=is_retryable_http_error,
    )
    raw_issues = data.get("issues", [])

    issues: list[SonarIssue] = []
    for item in raw_issues:
        component = item.get("component", "")
        if ":" not in component:
            continue
        issues.append(
            SonarIssue(
                key=item["key"],
                file_path=component.split(":", 1)[1],
                line=item.get("line"),
                rule=item["rule"],
                message=item["message"],
                severity=item.get("severity", "UNKNOWN"),
            )
        )
    return sort_issues_by_severity(issues)
