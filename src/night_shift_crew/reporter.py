from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30), "IST")

def write_morning_report(records: list[dict], report_path: Path, project_key: str) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)

    fixed = [r for r in records if r["status"] == "FIXED"]
    failed = [r for r in records if r["status"] != "FIXED"]

    lines = [
        f"# Night Shift Crew — Morning Report ({project_key})",
        "",
        f"Generated: `{datetime.now(IST).strftime('%Y-%m-%d %H:%M:%S IST')}`",
        "",
        "## Summary",
        f"- **Total Processed:** {len(records)}",
        f"- **Fixed & Verified (`pytest` green):** {len(fixed)}",
        f"- **Rolled Back / Failed:** {len(failed)}",
        "",
        "## Issue Log",
        "",
        "| Status | Rule | File:Line | Attempts | Duration | Branch / PR | Notes |",
        "| :--- | :--- | :--- | :---: | :---: | :--- | :--- |",
    ]

    for r in records:
        loc = f"`{r['file_path']}:{r['line']}`"
        branch_col = f"[PR]({r['pr_url']})" if r.get("pr_url") else f"`{r['branch']}`"
        notes = (r.get("error") or "Verified by pytest").replace("\n", " ")[:80]
        lines.append(
            f"| **{r['status']}** | `{r['rule']}` | {loc} | {r['attempts']} | "
            f"{r['duration_sec']:.1f}s | {branch_col} | {notes} |"
        )

    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")