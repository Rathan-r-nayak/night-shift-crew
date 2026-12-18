from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30), "IST")


@dataclass
class IssueRecord:
    key: str
    rule: str
    file_path: str
    line: int | None
    status: str  # FIXED | FAILED | TIMED_OUT | NO_CHANGES
    branch: str
    attempts: int
    duration_sec: float
    error: str = ""
    pr_url: str = ""
    timestamp: str = ""


class StateStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._records: dict[str, dict] = self._load()

    def _load(self) -> dict[str, dict]:
        if not self.path.exists():
            return {}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._records, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def is_processed(self, issue_key: str) -> bool:
        return issue_key in self._records

    def record(self, rec: IssueRecord) -> None:
        if not rec.timestamp:
            rec.timestamp = datetime.now(IST).isoformat(timespec="seconds")
        self._records[rec.key] = asdict(rec)
        self._save()

    def all_records(self) -> list[dict]:
        return list(self._records.values())