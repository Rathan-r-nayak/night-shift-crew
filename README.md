# Night Shift Crew

[![Quality Gate Status](https://sonarcloud.io/api/project_badges/measure?project=Rathan-r-nayak_night-shift-crew&metric=alert_status)](https://sonarcloud.io/summary/new_code?id=Rathan-r-nayak_night-shift-crew)

**Night Shift Crew** is an autonomous overnight code-remediation crew built with **Omega** and **Tirion**. It polls SonarQube Cloud for open Python issues, delegates targeted fixes to Tirion via `omega subagent run` on isolated git branches, enforces a strict 3-gate verification pipeline (rolling back any risky or cheating edits), opens GitHub PRs for verified patches, and writes a human-readable **Morning Report** with collapsible unified diffs.

Your base branch stays untouched — even if an edit fails tests, touches the wrong file, deletes too much code, or gets killed mid-run.

---

## 4-Agent Architecture (Omega + Tirion)

```mermaid
flowchart LR
    SQ["SonarQube Cloud API"] --> S["1. Triage / Scanner Agent\n(scanner_agent.py)"]
    S -->|BLOCKER -> INFO| F["2. Fixer Agent\n(fixer_agent.py)\nomega subagent run --command tirion"]
    F -->|isolated branch| V["3. Gatekeeper / Verifier Agent\n(verifier_agent.py)\nGate 1 -> Gate 2 -> Gate 3"]
    V -->|PASS + diff| R["4. Scribe / Reporter Agent\n(reporter_agent.py)\nmorning_report.md"]
    V -.->|FAIL + feedback\nrollback & retry| F
```

| Agent | Module | Role |
| :--- | :--- | :--- |
| **Triage / Scanner** | [`agents/scanner_agent.py`](src/night_shift_crew/agents/scanner_agent.py) | Polls SonarQube Cloud, filters already-processed keys, and sorts pending issues by severity (`BLOCKER -> CRITICAL -> MAJOR -> MINOR -> INFO`). |
| **Fixer** | [`agents/fixer_agent.py`](src/night_shift_crew/agents/fixer_agent.py) | Invokes Tirion on an isolated `night-shift/<rule>-<id>` branch via `omega subagent run --command tirion --arg --prompt --arg - --cwd <repo>` (so every session appears in `omega subagent list`). Automatically falls back to direct `tirion` when `omega` is not on `PATH` or `--direct-tirion` is passed. |
| **Gatekeeper / Verifier** | [`agents/verifier_agent.py`](src/night_shift_crew/agents/verifier_agent.py) | Runs 3-Gate Verification before committing:<br>• **Gate 1 — Blast-Radius & Anti-Cheat Guard:** rejects `NO_CHANGES`, out-of-scope file edits, deletions exceeding `max_deletions=50`, and added `# NOSONAR` / `# noqa` suppressions.<br>• **Gate 2 — Test Suite:** runs `--test-cmd` (`pytest`, `unittest`, etc.).<br>• **Gate 3 — Diff Capture:** records the unified `git diff` and optionally pushes + opens a PR with the full 3-gate summary. |
| **Scribe / Reporter** | [`agents/reporter_agent.py`](src/night_shift_crew/agents/reporter_agent.py) | Writes `reports/morning_report.md` (and `runs/<run_id>/morning_report.md`) with a Shift Handoff banner, Executive Scoreboard, Issue Log, honest **What Went Wrong** callouts, and collapsible `<details>` unified diffs. |

### Observability & Crash-Proof State

- **Atomic Checkpointing:** [`state.py`](src/night_shift_crew/state.py) writes `state/night_shift_state.json.tmp` in the same directory, calls `flush()` + `os.fsync()`, and swaps atomically via `os.replace(...)` so a mid-write `Ctrl+C` or power loss can never corrupt state.
- **Omega Tracing & Subagent Tracking:** Every orchestration step and verification gate is wrapped with `@traced` writing to `runs/<run_id>/omega_trace.json` via `FileTraceSink`, while Tirion fix sessions are tracked natively in `.omega/subagent-sessions.json` (inspect with `omega subagent list`).
- **Hardened Inputs:** Strict allowlist validation protects `run_id` (`S2083`/`S8707`), git branch names (`S8705`), report paths (`allowed_root` + `.md` check), log output (`sanitize_log` for `S5145`), and executable resolution (`shutil.which` + `shell=False`).

---

## Quickstart & CLI Usage

### 1. Setup

```bash
uv sync
```

Prerequisites: `git`, `tirion`, `omega` (optional — falls back to direct `tirion` if missing), and `gh` (only required for `--pr`).

### 2. Run the Unit Test Suite

```bash
uv run pytest -v
```

### 3. Run a Single Pass (Dry-Run Locally)

```bash
uv run python -m night_shift_crew.main \
  --target ../TextBlob \
  --project Rathan-r-nayak_TextBlob \
  --base-branch dev \
  --max-issues 5 \
  --test-cmd "uv run pytest -q --tb=short"
```

### 4. Run a 6-Hour Unattended Overnight Shift

```bash
uv run python -m night_shift_crew.main \
  --target ../TextBlob \
  --project Rathan-r-nayak_TextBlob \
  --base-branch dev \
  --max-issues 50 \
  --max-hours 6 \
  --poll-interval 300 \
  --retries 1 \
  --push \
  --pr \
  --test-cmd "uv run pytest -q --tb=short"
```

Useful flags:
- `--run-id <id>`: resume a specific run directory under `runs/`.
- `--direct-tirion`: bypass `omega subagent run` and invoke `tirion` directly.
- `--test-cmd "<cmd>"`: support any test runner (e.g. `"python -m unittest"`).

Inspect tracked Tirion subagent sessions:

```bash
omega subagent list
```

---

## Pull-the-Plug Test (Crash Recovery)

Verify crash safety and zero repeated work in under a minute:

1. **Start a shift** against a target repository:
   ```bash
   uv run python -m night_shift_crew.main \
     --target ../TextBlob \
     --project Rathan-r-nayak_TextBlob \
     --base-branch dev \
     --max-issues 5
   ```
   Wait until the first issue finishes (checkpointed atomically in `state/night_shift_state.json`) and Tirion is partway through the second issue on a `night-shift/...` branch.

2. **Pull the plug** with `Ctrl+C`.
   - `state/active_run.txt` is preserved with the interrupted `<run_id>`.
   - `state/night_shift_state.json` remains intact and uncorrupted.

3. **Restart the exact same command:**
   ```bash
   uv run python -m night_shift_crew.main \
     --target ../TextBlob \
     --project Rathan-r-nayak_TextBlob \
     --base-branch dev \
     --max-issues 5
   ```
   Watch it:
   - Log `Resuming interrupted run '<run_id>' from state/active_run.txt`.
   - Clean up and delete the interrupted `night-shift/...` branch via `recover_and_prepare_repo()`, returning safely to `--base-branch`.
   - Skip already-processed issues from `state/night_shift_state.json` (zero repeated work).
   - Continue appending to the same `runs/<run_id>/run.log`, `omega_trace.json`, and `morning_report.md`, then unlink `state/active_run.txt` upon clean completion.

---

## Overnight Run Artifacts

- **Latest Morning Report:** [`reports/morning_report.md`](reports/morning_report.md)
- **Full Run Archive:** `runs/<run_id>/`
  - `runs/<run_id>/run.log` — timestamped IST execution log
  - `runs/<run_id>/omega_trace.json` — full `@traced` span tree (`FileTraceSink`)
  - `runs/<run_id>/morning_report.md` — per-run handoff report with scoreboard, honest rollback callouts, and collapsible diffs
- **Subagent Session Store:** `.omega/subagent-sessions.json` (`omega subagent list`)

> **Latest 6-hour overnight run:** `<run_id>` *(update after the overnight shift)*
