# Night Shift Crew — Morning Report (Rathan-r-nayak_markdown)

> **Shift Handoff:** Safe hold — base branch is untouched. 12 candidate edits were caught and rolled back so nothing broken landed.

- **Project:** `Rathan-r-nayak_markdown`
- **Generated:** `2026-12-20 00:24:01 IST`
- **Run ID:** `20261219_235947`

## Executive Scoreboard

| Metric | Count |
| :--- | :---: |
| Total Processed | 12 |
| Fixed & Verified (3-Gate green) | 0 |
| Guardrail Rejected | 0 |
| Test Failed | 0 |
| Timed Out | 12 |
| No Changes | 0 |

## Issue Log

| Status | Rule | File:Line | Attempts | Duration | Branch / PR | Notes |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| **TIMED_OUT** | `python:S3516` | `markdown/extensions/attr_list.py:182` | 1 | 121.4s | `night-shift/python-S3516-wqSMNdUC` | Tirion timed out after 121s |
| **TIMED_OUT** | `python:S930` | `markdown/treeprocessors.py:286` | 1 | 121.1s | `night-shift/python-S930-wqSMNdUK` | Tirion timed out after 121s |
| **TIMED_OUT** | `python:S5779` | `tools/superfences_formaters.py:55` | 1 | 121.0s | `night-shift/python-S5779-wqSMNdUm` | Tirion timed out after 121s |
| **TIMED_OUT** | `python:S8510` | `markdown/extensions/footnotes.py:449` | 1 | 121.0s | `night-shift/python-S8510-wqSMNdUI` | Tirion timed out after 120s |
| **TIMED_OUT** | `python:S8786` | `markdown/extensions/footnotes.py:285` | 1 | 121.0s | `night-shift/python-S8786-wqSMNdUG` | Tirion timed out after 120s |
| **TIMED_OUT** | `python:S8786` | `markdown/extensions/abbr.py:145` | 1 | 121.0s | `night-shift/python-S8786-wqSMNdUE` | Tirion timed out after 120s |
| **TIMED_OUT** | `python:S8786` | `markdown/blockprocessors.py:591` | 1 | 121.1s | `night-shift/python-S8786-wqSMNdUM` | Tirion timed out after 121s |
| **TIMED_OUT** | `python:S8786` | `markdown/extensions/footnotes.py:293` | 1 | 121.0s | `night-shift/python-S8786-wqSMNdUH` | Tirion timed out after 121s |
| **TIMED_OUT** | `python:S8786` | `markdown/extensions/legacy_attrs.py:43` | 1 | 121.1s | `night-shift/python-S8786-wqSMNdUD` | Tirion timed out after 121s |
| **TIMED_OUT** | `python:S8786` | `markdown/extensions/tables.py:42` | 1 | 120.9s | `night-shift/python-S8786-wqSMNdUJ` | Tirion timed out after 120s |
| **TIMED_OUT** | `python:S8786` | `markdown/preprocessors.py:74` | 1 | 121.1s | `night-shift/python-S8786-wqSMNdUL` | Tirion timed out after 121s |
| **TIMED_OUT** | `python:S8786` | `markdown/extensions/wikilinks.py:33` | 1 | 121.1s | `night-shift/python-S8786-wqSMNdUF` | Tirion timed out after 121s |

## What Went Wrong (Honest Callout)

- **TIMED_OUT** — `python:S3516` at `markdown/extensions/attr_list.py:182` (attempts: 1): Tirion timed out after 121s
- **TIMED_OUT** — `python:S930` at `markdown/treeprocessors.py:286` (attempts: 1): Tirion timed out after 121s
- **TIMED_OUT** — `python:S5779` at `tools/superfences_formaters.py:55` (attempts: 1): Tirion timed out after 121s
- **TIMED_OUT** — `python:S8510` at `markdown/extensions/footnotes.py:449` (attempts: 1): Tirion timed out after 120s
- **TIMED_OUT** — `python:S8786` at `markdown/extensions/footnotes.py:285` (attempts: 1): Tirion timed out after 120s
- **TIMED_OUT** — `python:S8786` at `markdown/extensions/abbr.py:145` (attempts: 1): Tirion timed out after 120s
- **TIMED_OUT** — `python:S8786` at `markdown/blockprocessors.py:591` (attempts: 1): Tirion timed out after 121s
- **TIMED_OUT** — `python:S8786` at `markdown/extensions/footnotes.py:293` (attempts: 1): Tirion timed out after 121s
- **TIMED_OUT** — `python:S8786` at `markdown/extensions/legacy_attrs.py:43` (attempts: 1): Tirion timed out after 121s
- **TIMED_OUT** — `python:S8786` at `markdown/extensions/tables.py:42` (attempts: 1): Tirion timed out after 120s
- **TIMED_OUT** — `python:S8786` at `markdown/preprocessors.py:74` (attempts: 1): Tirion timed out after 121s
- **TIMED_OUT** — `python:S8786` at `markdown/extensions/wikilinks.py:33` (attempts: 1): Tirion timed out after 121s

## Verified Patches

No patches were verified during this shift.
