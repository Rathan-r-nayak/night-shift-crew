# Night Shift Crew — Morning Report (Rathan-r-nayak_markdown)

> **Shift Handoff:** Safe hold — base branch is untouched. 2 candidate edits were caught and rolled back so nothing broken landed.

- **Project:** `Rathan-r-nayak_markdown`
- **Generated:** `2026-12-19 14:47:52 IST`
- **Run ID:** `20261219_144127`

## Executive Scoreboard

| Metric | Count |
| :--- | :---: |
| Total Processed | 2 |
| Fixed & Verified (3-Gate green) | 0 |
| Guardrail Rejected | 0 |
| Test Failed | 2 |
| Timed Out | 0 |
| No Changes | 0 |

## Issue Log

| Status | Rule | File:Line | Attempts | Duration | Branch / PR | Notes |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| **FAILED** | `python:S3516` | `markdown/extensions/attr_list.py:182` | 2 | 153.1s | `night-shift/python-S3516-wqSMNdUC` | Tirion exited with code 1 |
| **FAILED** | `python:S930` | `markdown/treeprocessors.py:286` | 2 | 50.7s | `night-shift/python-S930-wqSMNdUK` | FAILED (errors=542, skipped=92) |

## What Went Wrong (Honest Callout)

- **FAILED** — `python:S3516` at `markdown/extensions/attr_list.py:182` (attempts: 2): Tirion exited with code 1
- **FAILED** — `python:S930` at `markdown/treeprocessors.py:286` (attempts: 2): FAILED (errors=542, skipped=92)

## Verified Patches

No patches were verified during this shift.
