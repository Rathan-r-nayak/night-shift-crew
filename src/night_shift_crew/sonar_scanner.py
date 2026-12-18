from dataclasses import dataclass
import httpx
from omega_client import traced


SONAR_API = "https://sonarcloud.io/api/issues/search"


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


@traced(name="sonar_fetch_issues", kind="retriever")
def fetch_open_python_issues(project_key: str, limit: int = 50) -> list[SonarIssue]:
    params = {
        "componentKeys": project_key,
        "resolved": "false",
        "languages": "py",
        "ps": min(limit, 100),
    }
    transport = httpx.HTTPTransport(local_address="0.0.0.0", retries=3)
    with httpx.Client(transport=transport, timeout=20.0) as client:
        resp = client.get(SONAR_API, params=params)
        resp.raise_for_status()
        raw_issues = resp.json().get("issues", [])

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
    return issues