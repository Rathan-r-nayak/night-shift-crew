"""Scribe / Reporter Agent.

Generates the markdown morning report (`reports/morning_report.md` and the
per-run copy under `runs/<run_id>/morning_report.md`) with a shift handoff
banner, executive scoreboard, issue log table, honest rollback callouts, and
collapsible unified git diffs for verified fixes.
"""

from datetime import datetime, timedelta, timezone
import logging
import os
from pathlib import Path

import httpx

from night_shift_crew.utils import is_retryable_http_error, retry_with_backoff

IST = timezone(timedelta(hours=5, minutes=30), "IST")
SLACK_WEBHOOK_PREFIX = "https://hooks.slack.com/services/"
logger = logging.getLogger(__name__)


def _status_banner(fixed_count: int, failed_count: int) -> str:
    if fixed_count == 0 and failed_count == 0:
        return "Quiet shift — base branch is untouched. No issues required changes this run."
    if fixed_count > 0 and failed_count > 0:
        patch_word = "patch is" if fixed_count == 1 else "patches are"
        edit_word = "bad edit was" if failed_count == 1 else "bad edits were"
        return (
            f"Coffee's ready — base branch is untouched. "
            f"{fixed_count} verified {patch_word} waiting for review, and "
            f"{failed_count} {edit_word} caught and rolled back."
        )
    if fixed_count > 0:
        patch_word = "patch is" if fixed_count == 1 else "patches are"
        return (
            f"Clean sweep — base branch is untouched. "
            f"{fixed_count} verified {patch_word} waiting for review with zero rollbacks."
        )
    edit_word = "candidate edit was" if failed_count == 1 else "candidate edits were"
    return (
        f"Safe hold — base branch is untouched. "
        f"{failed_count} {edit_word} caught and rolled back so nothing broken landed."
    )


def _format_cell(text: str, limit: int = 300) -> str:
    cleaned = " ".join(text.splitlines()).strip().replace("|", "\\|")
    if len(cleaned) > limit:
        return cleaned[: limit - 1] + "…"
    return cleaned


def write_morning_report(
    records: list[dict],
    report_path: Path,
    project_key: str,
    run_id: str | None = None,
    allowed_root: Path | None = None,
) -> None:
    if ".." in report_path.parts:
        raise ValueError(f"Report path must not contain '..': {report_path}")
    resolved_report = report_path.resolve()
    if allowed_root is not None:
        resolved_root = allowed_root.resolve()
        if not resolved_report.is_relative_to(resolved_root):
            raise ValueError(f"Report path '{resolved_report}' escapes allowed root '{resolved_root}'")
    if resolved_report.suffix != ".md":
        raise ValueError(f"Report path must be a markdown (.md) file: {resolved_report}")

    resolved_report.parent.mkdir(parents=True, exist_ok=True)

    fixed = [r for r in records if r["status"] == "FIXED"]
    guardrail_rejected = [r for r in records if r["status"] == "GUARDRAIL_REJECTED"]
    test_failed = [r for r in records if r["status"] == "FAILED"]
    timed_out = [r for r in records if r["status"] == "TIMED_OUT"]
    no_changes = [r for r in records if r["status"] == "NO_CHANGES"]
    not_fixed = [r for r in records if r["status"] != "FIXED"]

    total_input_tokens = sum(r.get("input_tokens", 0) for r in records)
    total_output_tokens = sum(r.get("output_tokens", 0) for r in records)
    total_tool_calls = sum(r.get("tool_calls", 0) for r in records)
    est_cloud_cost_saved = (
        (total_input_tokens / 1_000_000) * 3.0
        + (total_output_tokens / 1_000_000) * 15.0
    )

    banner = _status_banner(len(fixed), len(not_fixed))
    generated_at = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")

    lines = [
        f"# Night Shift Crew — Morning Report ({project_key})",
        "",
        f"> **Shift Handoff:** {banner}",
        "",
        f"- **Project:** `{project_key}`",
        f"- **Generated:** `{generated_at}`",
    ]
    if run_id:
        lines.append(f"- **Run ID:** `{run_id}`")

    lines.extend(
        [
            "",
            "## Executive Scoreboard",
            "",
            "| Metric | Count |",
            "| :--- | :---: |",
            f"| Total Processed | {len(records)} |",
            f"| Fixed & Verified (3-Gate green) | {len(fixed)} |",
            f"| Guardrail Rejected | {len(guardrail_rejected)} |",
            f"| Test Failed | {len(test_failed)} |",
            f"| Timed Out | {len(timed_out)} |",
            f"| No Changes | {len(no_changes)} |",
            f"| Total Input Tokens | {total_input_tokens:,} |",
            f"| Total Output Tokens | {total_output_tokens:,} |",
            f"| Total Tool Calls | {total_tool_calls:,} |",
            "| Local Inference Cost | $0.00 |",
            f"| Estimated Cloud API Cost Saved | ${est_cloud_cost_saved:.2f} |",
            "",
            "## Issue Log",
            "",
            "| Status | Rule | File:Line | Attempts | Duration | Tokens (In/Out) | Branch / PR | Notes |",
            "| :--- | :--- | :--- | :---: | :---: | :---: | :--- | :--- |",
        ]
    )

    for r in records:
        loc = f"`{r['file_path']}:{r['line']}`"
        branch_col = f"[PR]({r['pr_url']})" if r.get("pr_url") else f"`{r['branch']}`"
        tokens_col = f"{r.get('input_tokens', 0):,} / {r.get('output_tokens', 0):,}"
        runner = r.get("test_runner") or "test suite"
        default_note = f"Verified ({runner})"
        notes = _format_cell(r.get("error") or default_note)
        lines.append(
            f"| **{r['status']}** | `{r['rule']}` | {loc} | {r['attempts']} | "
            f"{r['duration_sec']:.1f}s | {tokens_col} | {branch_col} | {notes} |"
        )

    lines.extend(["", "## What Went Wrong (Honest Callout)", ""])
    if not not_fixed:
        lines.append("Nothing went wrong — every attempted issue passed all 3 verification gates.")
    else:
        for r in not_fixed:
            reason = (r.get("error") or "No error detail recorded.").replace("\n", " ").strip()
            lines.append(
                f"- **{r['status']}** — `{r['rule']}` at `{r['file_path']}:{r['line']}` "
                f"(attempts: {r['attempts']}): {reason}"
            )

    lines.extend(["", "## Verified Patches", ""])
    diff_records = [r for r in fixed if r.get("diff")]
    if not diff_records:
        if fixed:
            lines.append(
                "No unified diffs were recorded for the fixed issues above "
                "(likely produced before Gate 3 diff capture was enabled)."
            )
        else:
            lines.append("No patches were verified during this shift.")
    else:
        for r in diff_records:
            runner = r.get("test_runner") or "test suite"
            branch_label = (
                            f'<a href="{r["pr_url"]}">PR</a>'
                            if r.get("pr_url")
                            else f"<code>{r['branch']}</code>"
                        )
            lines.extend(
                [
                    "<details>",
                    f"<summary><code>{r['rule']}</code> — <code>{r['file_path']}:{r['line']}</code> "
                    f"({branch_label}, verified with <code>{runner}</code>)</summary>",
                    "",
                    "```diff",
                    r["diff"].rstrip(),
                    "```",
                    "",
                    "</details>",
                    "",
                ]
            )

    resolved_report.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def send_slack_summary(
    records: list[dict],
    project_key: str,
    run_id: str | None = None,
    webhook_url: str | None = None,
) -> bool:
    """Send a best-effort Slack morning-report summary via incoming webhook."""
    url = (webhook_url if webhook_url is not None else os.getenv("SLACK_WEBHOOK_URL", "")).strip()
    if not url:
        return False
    if not url.startswith(SLACK_WEBHOOK_PREFIX):
        logger.warning(
            "Skipping Slack notification: webhook URL must start with '%s'.",
            SLACK_WEBHOOK_PREFIX,
        )
        return False

    fixed = [r for r in records if r["status"] == "FIXED"]
    guardrail_rejected = [r for r in records if r["status"] == "GUARDRAIL_REJECTED"]
    test_failed = [r for r in records if r["status"] == "FAILED"]
    timed_out = [r for r in records if r["status"] == "TIMED_OUT"]
    no_changes = [r for r in records if r["status"] == "NO_CHANGES"]
    not_fixed = [r for r in records if r["status"] != "FIXED"]

    total_input_tokens = sum(r.get("input_tokens", 0) for r in records)
    total_output_tokens = sum(r.get("output_tokens", 0) for r in records)
    total_tool_calls = sum(r.get("tool_calls", 0) for r in records)
    est_cloud_cost_saved = (
        (total_input_tokens / 1_000_000) * 3.0
        + (total_output_tokens / 1_000_000) * 15.0
    )

    header = f"*Night Shift Crew — Morning Report ({project_key})*"
    if run_id:
        header += f" | Run `{run_id}`"

    banner = _status_banner(len(fixed), len(not_fixed))
    lines = [
        header,
        f"> {banner}",
        "",
        (
            f"*Total:* {len(records)}  |  "
            f"*Fixed:* {len(fixed)}  |  "
            f"*Guardrail Rejected:* {len(guardrail_rejected)}  |  "
            f"*Test Failed:* {len(test_failed)}  |  "
            f"*Timed Out:* {len(timed_out)}  |  "
            f"*No Changes:* {len(no_changes)}"
        ),
    ]

    if fixed:
        lines.extend(["", "*Verified Patches:*"])
        for r in fixed:
            target = r["pr_url"] if r.get("pr_url") else f"`{r['branch']}`"
            lines.append(f"• `{r['rule']}` (`{r['file_path']}:{r['line']}`) — {target}")

    payload = {"text": "\n".join(lines)}

    def _post() -> bool:
        transport = httpx.HTTPTransport(local_address="0.0.0.0", retries=0)
        with httpx.Client(timeout=10.0, transport=transport) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            return resp.is_success

    try:
        return retry_with_backoff(
            _post,
            retryable_exceptions=(httpx.TransportError, httpx.HTTPStatusError),
            should_retry=is_retryable_http_error,
        )
    except Exception as exc:
        logger.warning("Failed to send Slack morning report notification: %s", exc)
        return False
