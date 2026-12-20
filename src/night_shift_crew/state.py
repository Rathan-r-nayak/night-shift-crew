"""Crash-proof atomic state checkpointing for Night Shift Crew."""

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30), "IST")


@dataclass
class IssueRecord:
    key: str
    rule: str
    file_path: str
    line: int | None
    status: str  # FIXED | FAILED | GUARDRAIL_REJECTED | TIMED_OUT | NO_CHANGES
    branch: str
    attempts: int
    duration_sec: float
    error: str = ""
    pr_url: str = ""
    timestamp: str = ""
    diff: str = ""
    test_runner: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    tool_calls: int = 0
    last_run_id: str = ""


class StateStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._records: dict[str, dict] = self._load()

    def _load(self) -> dict[str, dict]:
        if not self.path.exists():
            return {}
        data = json.loads(self.path.read_text(encoding="utf-8"))
        # Ensure backward compatibility with older state files missing new optional fields
        for record in data.values():
            record.setdefault("diff", "")
            record.setdefault("test_runner", "")
            record.setdefault("input_tokens", 0)
            record.setdefault("output_tokens", 0)
            record.setdefault("tool_calls", 0)
            record.setdefault("last_run_id", "")
        return data

    def _write_atomic(self, target: Path, data: dict[str, dict]) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f"{target.name}.tmp")
        payload = json.dumps(data, indent=2)
        try:
            with tmp.open("w", encoding="utf-8") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, target)
        except BaseException:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
            raise

    def _save(self) -> None:
        self._write_atomic(self.path, self._records)

    def write_snapshot(self, path: Path, run_id: str | None = None) -> None:
        if run_id is not None:
            data = {
                key: rec
                for key, rec in self._records.items()
                if rec.get("last_run_id") == run_id
            }
        else:
            data = self._records
        self._write_atomic(path, data)

    def is_processed(self, key: str) -> bool:
        rec = self._records.get(key)
        return rec is not None and rec.get("status") == "FIXED"

    def record(self, rec: IssueRecord) -> None:
        if not rec.timestamp:
            rec.timestamp = datetime.now(IST).isoformat(timespec="seconds")
        self._records[rec.key] = asdict(rec)
        self._save()

    def all_records(self) -> list[dict]:
        return list(self._records.values())
