"""Unit tests for the Triage / Scanner Agent."""

from night_shift_crew.agents.scanner_agent import SonarIssue, triage_issues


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
