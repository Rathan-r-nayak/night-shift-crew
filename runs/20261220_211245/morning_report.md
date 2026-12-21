# Night Shift Crew — Morning Report (Rathan-r-nayak_markdown)

> **Shift Handoff:** Safe hold — base branch is untouched. 3 candidate edits were caught and rolled back so nothing broken landed.

- **Project:** `Rathan-r-nayak_markdown`
- **Generated:** `2026-12-20 21:25:03 IST`
- **Run ID:** `20261220_211245`

## Executive Scoreboard

| Metric | Count |
| :--- | :---: |
| Total Processed | 3 |
| Fixed & Verified (3-Gate green) | 0 |
| Guardrail Rejected | 0 |
| Test Failed | 1 |
| Timed Out | 0 |
| No Changes | 2 |
| Total Input Tokens | 506,386 |
| Total Output Tokens | 6,653 |
| Total Tool Calls | 49 |
| Local Inference Cost | $0.00 |
| Estimated Cloud API Cost Saved | $1.62 |

## Issue Log

| Status | Rule | File:Line | Attempts | Duration | Tokens (In/Out) | Branch / PR | Notes |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| **NO_CHANGES** | `python:S930` | `markdown/treeprocessors.py:286` | 1 | 110.4s | 158,362 / 1,157 | `night-shift/python-S930-wqSMNdUK` | Tirion made no file changes |
| **FAILED** | `python:S8786` | `markdown/extensions/abbr.py:145` | 3 | 168.6s | 348,024 / 5,496 | `night-shift/python-S8786-wqSMNdUE` | FAILED (failures=11, skipped=113) |
| **NO_CHANGES** | `python:S8786` | `markdown/blockprocessors.py:591` | 2 | 236.1s | 0 / 0 | `night-shift/python-S8786-wqSMNdUM` | Tirion made no file changes |

## What Went Wrong (Honest Callout)

- **NO_CHANGES** — `python:S930` at `markdown/treeprocessors.py:286` (attempts: 1): Tirion made no file changes
- **FAILED** — `python:S8786` at `markdown/extensions/abbr.py:145` (attempts: 3): FAILED (failures=11, skipped=113)
- **NO_CHANGES** — `python:S8786` at `markdown/blockprocessors.py:591` (attempts: 2): Tirion made no file changes

## Verified Patches

No patches were verified during this shift.
