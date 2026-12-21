"""Triage / Scanner Agent.

Polls SonarQube Cloud for open Python issues, filters out already-processed
issues, and sorts pending issues by severity priority:
    BLOCKER -> CRITICAL -> MAJOR -> MINOR -> INFO.
"""

from collections.abc import Callable
from dataclasses import dataclass

import httpx
from omega_client import traced
from collections import Counter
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
    max_per_rule: int | None = None,
) -> list[SonarIssue]:
    """Filter out already-processed issues, sort by severity, and optionally cap per rule."""
    unprocessed = sort_issues_by_severity(
        [issue for issue in issues if not is_processed(issue.key)]
    )
    if max_per_rule is None:
        return unprocessed

    rule_counts: Counter[str] = Counter()
    selected: list[SonarIssue] = []
    for issue in unprocessed:
        if rule_counts[issue.rule] < max_per_rule:
            selected.append(issue)
            rule_counts[issue.rule] += 1
    return selected


@traced(name="sonar_fetch_issues", kind="retriever")
def fetch_open_python_issues(project_key: str, limit: int = 50) -> list[SonarIssue]:
    raw_issues: list[dict] = []
    seen_keys: set[str] = set()
    page = 1

    while len(raw_issues) < limit and (page - 1) * 500 < 10_000:
        page_size = min(limit - len(raw_issues), 500)
        params: dict[str, str | int] = {
            "componentKeys": project_key,
            "resolved": "false",
            "languages": "py",
            "ps": page_size,
        }
        if page > 1:
            params["p"] = page

        def _fetch(req_params: dict[str, str | int] = params) -> dict:
            transport = httpx.HTTPTransport(local_address="0.0.0.0", retries=0)
            with httpx.Client(timeout=30.0, transport=transport) as client:
                resp = client.get(SONAR_API, params=req_params)
                resp.raise_for_status()
                return resp.json()

        data = retry_with_backoff(
            _fetch,
            retryable_exceptions=(httpx.TransportError, httpx.HTTPStatusError),
            should_retry=is_retryable_http_error,
        )
        batch = data.get("issues", [])
        if not batch:
            break
        for item in batch:
            key = item.get("key")
            if key and key not in seen_keys:
                seen_keys.add(key)
                raw_issues.append(item)

        total = data.get("total") or data.get("paging", {}).get("total")
        if len(batch) < page_size or (isinstance(total, int) and len(raw_issues) >= total):
            break
        page += 1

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