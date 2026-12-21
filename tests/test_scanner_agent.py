"""Unit tests for the Triage / Scanner Agent."""

import httpx
import pytest

from night_shift_crew.agents.scanner_agent import (
    SONAR_API,
    SonarIssue,
    fetch_open_python_issues,
    triage_issues,
)


def test_triage_filters_processed_and_sorts_by_severity() -> None:
    issues = [
        SonarIssue("k_info", "a.py", 1, "python:S1", "info issue", "INFO"),
        SonarIssue("k_major", "a.py", 2, "python:S2", "major issue", "MAJOR"),
        SonarIssue("k_done", "a.py", 3, "python:S3", "already done", "BLOCKER"),
        SonarIssue("k_blocker", "a.py", 4, "python:S4", "blocker issue", "BLOCKER"),
        SonarIssue("k_minor", "a.py", 5, "python:S5", "minor issue", "MINOR"),
        SonarIssue("k_critical", "a.py", 6, "python:S6", "critical issue", "CRITICAL"),
    ]
    processed = {"k_done"}

    result = triage_issues(issues, lambda key: key in processed)

    assert [issue.key for issue in result] == [
        "k_blocker",
        "k_critical",
        "k_major",
        "k_minor",
        "k_info",
    ]


def test_triage_handles_unknown_severity_last() -> None:
    issues = [
        SonarIssue("k_unknown", "a.py", 1, "python:S1", "unknown", "UNKNOWN"),
        SonarIssue("k_info", "a.py", 2, "python:S2", "info", "INFO"),
    ]

    result = triage_issues(issues, lambda _key: False)

    assert [issue.key for issue in result] == ["k_info", "k_unknown"]


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ReadTimeout("timeout"),
        httpx.ConnectError("wifi down"),
        httpx.Response(503, request=httpx.Request("GET", SONAR_API)),
    ],
)
def test_fetch_open_python_issues_retries_transient_errors(
    monkeypatch: pytest.MonkeyPatch,
    failure: Exception | httpx.Response,
) -> None:
    sleeps: list[float] = []
    calls = 0

    monkeypatch.setattr("night_shift_crew.utils.time.sleep", sleeps.append)

    def fake_get(self: httpx.Client, url: str, params: dict) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls < 3:
            if isinstance(failure, Exception):
                raise failure
            return failure
        return httpx.Response(
            200,
            request=httpx.Request("GET", url),
            json={
                "issues": [
                    {
                        "key": "issue_1",
                        "component": "proj:src/app.py",
                        "line": 10,
                        "rule": "python:S100",
                        "message": "Rename function",
                        "severity": "MAJOR",
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.Client, "get", fake_get)

    issues = fetch_open_python_issues("proj")

    assert calls == 3
    assert sleeps == [5.0, 10.0]
    assert len(issues) == 1
    assert issues[0].key == "issue_1"


@pytest.mark.parametrize("status_code", [401, 403, 404])
def test_fetch_open_python_issues_fails_fast_on_4xx(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
) -> None:
    sleeps: list[float] = []
    calls = 0

    monkeypatch.setattr("night_shift_crew.utils.time.sleep", sleeps.append)

    def fake_get(self: httpx.Client, url: str, params: dict) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status_code, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.Client, "get", fake_get)

    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        fetch_open_python_issues("proj")

    assert exc_info.value.response.status_code == status_code
    assert calls == 1
    assert sleeps == []


def test_triage_issues_caps_per_rule() -> None:
    """Test that max_per_rule limits issues per rule, keeping highest severities."""
    issues = [
        SonarIssue("k_info", "a.py", 1, "python:S1", "info issue", "INFO"),
        SonarIssue("k_minor", "a.py", 2, "python:S1", "minor issue", "MINOR"),
        SonarIssue("k_major", "a.py", 3, "python:S1", "major issue", "MAJOR"),
        SonarIssue("k_info", "b.py", 4, "python:S1", "info issue b", "INFO"),
    ]
    result = triage_issues(issues, lambda _key: False, max_per_rule=2)
    
    # Should return only 2 issues for python:S1 rule
    assert len(result) == 2
    
    # Both should be from the same rule
    assert all(issue.rule == "python:S1" for issue in result)
    
    # Sorted by severity (BLOCKER > MAJOR > MINOR > INFO, unknown last)
    severities = [issue.severity for issue in result]
    # MAJOR comes before INFO
    assert severities == ["MAJOR", "MINOR"]


def test_fetch_open_python_issues_paginates(monkeypatch: pytest.MonkeyPatch) -> None:
    seen_params: list[dict] = []

    def fake_get(self: httpx.Client, url: str, params: dict) -> httpx.Response:
        seen_params.append(dict(params))
        page = params.get("p", 1)
        if page == 1:
            batch = [
                {
                    "key": f"issue_{i}",
                    "component": "proj:src/app.py",
                    "line": i + 1,
                    "rule": "python:S100",
                    "message": "Rename function",
                    "severity": "MAJOR",
                }
                for i in range(500)
            ]
        else:
            batch = [
                {
                    "key": "issue_500",
                    "component": "proj:src/app.py",
                    "line": 501,
                    "rule": "python:S100",
                    "message": "Rename function",
                    "severity": "MAJOR",
                }
            ]
        return httpx.Response(
            200,
            request=httpx.Request("GET", url),
            json={"issues": batch, "total": 501},
        )

    monkeypatch.setattr(httpx.Client, "get", fake_get)

    issues = fetch_open_python_issues("proj", limit=1500)

    assert len(seen_params) == 2
    assert seen_params[0]["ps"] == 500
    assert "p" not in seen_params[0]
    assert seen_params[1]["p"] == 2
    assert seen_params[1]["ps"] == 500
    assert len(issues) == 501
    assert {issue.key for issue in issues} == {f"issue_{i}" for i in range(501)}


