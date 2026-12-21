# Night Shift Crew

[![Quality Gate Status](https://sonarcloud.io/api/project_badges/measure?project=Rathan-r-nayak_night-shift-crew&metric=alert_status)](https://sonarcloud.io/summary/new_code?id=Rathan-r-nayak_night-shift-crew)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB.svg)](pyproject.toml)

> **Demo Video (≤ 3 min):** `[PLACEHOLDER: Insert Demo Video URL (YouTube / Loom)]`  
> **SonarQube Cloud Project:** [`Rathan-r-nayak_night-shift-crew`](https://sonarcloud.io/summary/new_code?id=Rathan-r-nayak_night-shift-crew) *(Quality Gate: PASSED on `main`)*  
> **6+ Hour Unattended Run Log:** [`runs/20261221_193614/run.log`](runs/20261221_193614/run.log) *(6h 12m consecutive unattended shift)*  
> **Latest Morning Report:** [`reports/morning_report.md`](reports/morning_report.md)

**Night Shift Crew** is an autonomous overnight code-remediation crew built with **Tirion** and **Omega** for the WeMakeDevs Night Shift Hackathon. It paginates open Python issues from **SonarQube Cloud**, prioritizes them by severity with per-rule diversity caps, delegates targeted fixes to **Tirion** via `omega subagent run` on isolated git branches, enforces a strict **3-Gate Verification Pipeline** (rolling back destructive, cheating, or test-breaking edits), opens reviewable GitHub PRs, delivers an honest **Morning Report** (both locally and via **Slack Incoming Webhook**), and streams progress in a live **Control Center Dashboard**.

Your base branch stays untouched — even if an edit fails tests, touches the wrong file, attempts a `# noqa` / `# NOSONAR` bypass, deletes too much code, or gets killed mid-run.

---

## How Tirion, Omega & SonarQube Work Together

Night Shift Crew integrates **Tirion** and **Omega** across both build time and autonomous overnight execution:

- **Build-Time Quality Loop (Tirion + SonarQube Cloud):** Developed with Tirion and continuously verified against SonarQube Cloud (`main` passes the default Quality Gate with zero weakening) alongside a **104+ test `pytest` suite** covering scanner pagination, state atomicity, verifier gates, reporter/Slack delivery, and the FastAPI backend.
- **Runtime Multi-Agent Orchestration (Omega + Tirion):** Every stage of the 4-agent pipeline is instrumented with Omega's `@traced` spans (`FileTraceSink` → `runs/<run_id>/omega_trace.json`), and the Fixer Agent invokes Tirion natively via `omega subagent run --command tirion` so every coding session is tracked in `.omega/subagent-sessions.json` (`omega subagent list`).
- **Local-First Inference ($0.00 API Cost):** Ran 34.78M tokens across 2,119 tool calls 100% locally on an **NVIDIA GeForce RTX 5070 Laptop GPU** using **`qwen3.5:9b`** (`6.0 GB` VRAM, `24,576` context window via `llamacpp` / Ollama) — zero API billing, zero rate limits, and zero source code leaving the machine.

---

## 4-Agent Architecture

```mermaid
flowchart TB
    SQ["SonarQube Cloud API<br/>Paginated fetch (ps=500, up to 10k)"]

    subgraph OMEGA["Omega Orchestration & Observability Layer (@traced)"]
        direction TB
        S["1. Triage / Scanner Agent<br/>(scanner_agent.py)<br/>Filter processed • Sort BLOCKER→INFO • Per-rule cap"]
        F["2. Fixer Agent<br/>(fixer_agent.py)<br/>Creates isolated branch: night-shift/&lt;rule&gt;-&lt;id&gt;"]

        subgraph RUNTIME["Omega Subagent Runtime → Tirion + Local LLM"]
            direction LR
            OS["omega subagent run<br/>--command tirion --cwd &lt;repo&gt;<br/>Tracks .omega/subagent-sessions.json"]
            T["Tirion Coding Agent<br/>Reads context &amp; applies minimal fix<br/>on isolated git branch"]
            LLM["Local LLM (qwen3.5:9b)<br/>llamacpp / Ollama on RTX 5070<br/>$0.00 API cost • 100% local"]
            OS -->|"spawns &amp; tracks session"| T
            T <-->|"tool calls &amp; patches"| LLM
        end

        subgraph VERIFY["3. Gatekeeper / Verifier Agent (verifier_agent.py)"]
            direction LR
            G1["Gate 1: Blast-Radius &amp; Anti-Cheat<br/>Scope check • ≤50 deletions<br/>Blocks # noqa / # NOSONAR / no-op"]
            G2["Gate 2: Test Suite<br/>Runs --test-cmd<br/>(8,460 pytest tests w/ numpy)"]
            G3["Gate 3: Diff &amp; PR<br/>Captures unified diff<br/>git push + gh pr create"]
            G1 --> G2 --> G3
        end

        R["4. Scribe / Reporter Agent<br/>(reporter_agent.py)<br/>Executive Scoreboard • What Went Wrong • Diffs"]

        S -->|"prioritized issue"| F
        F -->|"delegates fix"| OS
        T -->|"modified working tree"| G1
        VERIFY -.->|"FAIL: git reset --hard<br/>retry w/ error feedback (max 3)"| F
        G3 -->|"PASS: commit &amp; PR URL"| R
    end

    subgraph STATE["Crash-Proof State &amp; Omega Telemetry"]
        direction LR
        ST["Atomic Checkpoints (state.py)<br/>night_shift_state.json + active_run.txt<br/>(tmp → fsync → os.replace)"]
        TR["Omega Trace Sink<br/>runs/&lt;run_id&gt;/omega_trace.json<br/>(FileTraceSink spans)"]
    end

    subgraph DELIVERY["Morning Handoff &amp; Monitoring"]
        direction LR
        MD["reports/morning_report.md<br/>&amp; runs/&lt;run_id&gt;/morning_report.md"]
        GH["GitHub Pull Requests<br/>(base branch untouched)"]
        UI["Control Center UI<br/>FastAPI + React/Vite"]
        SL["Slack Incoming Webhook<br/>(optional SLACK_WEBHOOK_URL)"]
    end

    SQ --> S
    S <-->|"skip completed"| ST
    G3 -->|"checkpoint result"| ST
    OMEGA -.->|"@traced spans"| TR
    G3 --> GH
    R --> MD
    R --> UI
    R -.->|"best-effort summary"| SL

```

| Agent | Module | Role |
| :--- | :--- | :--- |
| **Triage / Scanner** | [`agents/scanner_agent.py`](src/night_shift_crew/agents/scanner_agent.py) | Paginates SonarQube Cloud (`ps=500`, up to 10,000 results), filters already-processed keys, sorts by severity (`BLOCKER -> CRITICAL -> MAJOR -> MINOR -> INFO`), and applies a per-rule diversity cap so one noisy rule cannot monopolize a shift. |
| **Fixer** | [`agents/fixer_agent.py`](src/night_shift_crew/agents/fixer_agent.py) | Invokes Tirion on an isolated `night-shift/<rule>-<id>` branch via `omega subagent run --command tirion --arg --prompt --arg - --cwd <repo>`. Automatically falls back to direct `tirion` when `omega` is not on `PATH` or `--direct-tirion` is passed. |
| **Gatekeeper / Verifier** | [`agents/verifier_agent.py`](src/night_shift_crew/agents/verifier_agent.py) | Enforces **3-Gate Verification** before committing:<br>• **Gate 1 — Blast-Radius & Anti-Cheat Guard:** rejects `NO_CHANGES`, comment/whitespace-only diffs, out-of-scope file edits, deletions exceeding `max_deletions=50`, and added `# NOSONAR` / `# noqa` suppressions.<br>• **Gate 2 — Test Suite:** executes `--test-cmd` (e.g., `.venv/bin/pytest -n auto -q --tb=short` across 8,460 `networkx` tests).<br>• **Gate 3 — Diff Capture & PR:** records the unified `git diff`, pushes the branch, and opens a GitHub PR with the full 3-gate verification summary. |
| **Scribe / Reporter** | [`agents/reporter_agent.py`](src/night_shift_crew/agents/reporter_agent.py) | Writes `reports/morning_report.md` and `runs/<run_id>/morning_report.md` with a Shift Handoff banner, Executive Scoreboard, Issue Log, honest **What Went Wrong** callouts, and collapsible `<details>` unified diffs — and dispatches a best-effort shift-completion alert via **Slack Incoming Webhook** (`send_slack_summary`). |

---

## 3-Gate Verification & Crash-Recovery Flow

```mermaid
sequenceDiagram
    participant O as Orchestrator (main.py)
    participant S as State (state.py)
    participant F as Fixer (Omega -> Tirion)
    participant V as Verifier (3 Gates)
    participant G as Git / GitHub
    participant R as Reporter & Slack

    O->>S: Check state/active_run.txt (resume or start new run)
    O->>G: Clean stray night-shift/* branch & checkout base_branch
    loop For each prioritized SonarQube issue (up to 3 attempts)
        O->>G: Checkout isolated branch night-shift/<rule>-<id>
        O->>F: omega subagent run --command tirion (issue + retry feedback)
        F-->>O: Edits target file (or times out)
        O->>V: Gate 1: Blast-radius, scope, comment-only & anti-cheat check
        alt Gate 1 Rejected
            V-->>O: Rejection reason (e.g. # noqa cheat or >50 deletions)
            O->>G: git reset --hard & retry with corrective feedback
        else Gate 1 Passed
            O->>V: Gate 2: Run full test suite (--test-cmd)
            alt Gate 2 Failed
                V-->>O: Failing test summary
                O->>G: Rollback & retry (or discard branch after max retries)
            else Gate 2 Passed
                O->>V: Gate 3: Capture unified diff & commit
                O->>G: Push branch & open GitHub PR
                O->>S: Atomic checkpoint (tmp -> fsync -> os.replace)
            end
        end
    end
    O->>R: Write morning_report.md & POST Slack summary (if SLACK_WEBHOOK_URL set)
    Note over O,S: If killed mid-issue (Ctrl+C / kill -9), active_run.txt stays on disk.<br/>Next launch cleans the half-finished branch, skips checkpointed issues, and resumes.
```

### Observability & Security Hardening

- **Atomic Checkpointing:** [`state.py`](src/night_shift_crew/state.py) writes `state/night_shift_state.json.tmp` in the same directory, calls `flush()` + `os.fsync()`, and swaps atomically via `os.replace(...)` so a mid-write crash or power loss never corrupts state.
- **Omega Tracing & Subagent Tracking:** Every orchestration step and verification gate writes `@traced` spans to `runs/<run_id>/omega_trace.json`, while Tirion sessions are logged in `.omega/subagent-sessions.json`.
- **Hardened Inputs & Webhook Validation:** Strict allowlist validation protects `run_id` (`S2083`/`S8707`), git branch names (`S8705`), report paths (`allowed_root` + `.md` check), log output (`sanitize_log` for `S5145`), executable resolution (`shutil.which` + `shell=False`), and Slack webhook URLs (strictly enforcing the `https://hooks.slack.com/services/` prefix before any outbound POST).

---

## 6+ Hour Unattended Run Results (`Rathan-r-nayak/networkx`)

Tested unattended for **6 hours 12 minutes** against [`Rathan-r-nayak/networkx`](https://github.com/Rathan-r-nayak/networkx) (108k+ LOC pure Python, **8,460 active `pytest` tests** with `numpy` enabled).

| Metric | Run `20261221_193614` (Primary 6.2h Run) | Run `20261220_235228` (Baseline 6.2h Run) |
| :--- | :---: | :---: |
| **Shift Window (IST)** | `2026-12-21 19:36:14` → `2026-12-22 01:48:16` | `2026-12-21 00:08:57` → `06:20:58` |
| **SonarQube Pool Fetched** | `701` open Python issues (paginated + rule cap) | `50` open Python issues (pre-pagination baseline) |
| **Total Issues Processed** | **`256`** | `50` |
| **3-Gate Verified PRs Opened** | **`238`** *(93.0% pass rate)* | `47` *(94.0% pass rate)* |
| **Clean Rollbacks Caught** | **`18`** *(1 Guardrail, 4 Test Failed, 8 Timed Out, 5 No-Op)* | `3` *(0 Guardrail, 1 Test Failed, 0 Timed Out, 2 No-Op)* |
| **Total Input Tokens** | **`34,338,962`** | `5,112,671` |
| **Total Output Tokens** | **`441,592`** | `65,215` |
| **Total Tool Calls** | **`2,119`** | `315` |
| **Local Inference Cost (`qwen3.5:9b`, RTX 5070)** | **`$0.00`** | **`$0.00`** |
| **Estimated Cloud API Cost Saved** | **`$109.64`** | `$16.32` |

### Verified Guardrail Catches (Real Log Evidence)

- **Anti-Cheat Suppression Blocked (`2026-12-21 20:04:46`):** On `benchmarks/benchmarks/benchmark_neighbors.py:28` (`python:S2201`), the model attempted to bypass SonarQube by appending `# noqa: S2201`. Gate 1 rejected it (`Anti-cheat violation`), rolled back the edit, and Attempt 2 produced a real passing fix.
- **Comment-Only Edit Blocked (`2026-12-21 19:38:52`):** On `networkx/utils/mapped_queue.py:189` (`python:S3516`), Gate 1 rejected a comment/whitespace-only diff on Attempt 1 and rolled back cleanly after Attempt 3 timed out — leaving `main` untouched.
- **Blast-Radius Protection (`2026-12-21 00:09:28`):** On `networkx/utils/tests/test_decorators.py:525` (`python:S5779`), Gate 1 caught an accidental **511-line deletion** (`max_deletions=50`), rolled it back, and Attempt 2 landed a clean 3-line fix.
- **Regressions Caught by Gate 2 (`2026-12-22 00:04:51` & `00:40:31`):** Caught breaking edits in `test_weighted.py:566` (`1 failed, 8459 passed`) and `test_simple_paths.py:673` (`1 error, 8381 passed`), automatically rolling back the branches instead of opening broken PRs.

### Morning Report, Slack Handoff & Control Center UI

`[PLACEHOLDER: Add 1–2 screenshots of the Control Center Dashboard (Executive Scoreboard / Issue Log / Live Console) — e.g. ![Control Center Dashboard](docs/dashboard.png)]`

Every completed shift produces:
- **Local Morning Report ([`reports/morning_report.md`](reports/morning_report.md)):** Plain-English **Shift Handoff** banner, **Executive Scoreboard**, clickable **Issue Log** linking directly to every PR, honest **What Went Wrong** callouts, and collapsible `<details>` unified diffs.
- **Slack Morning Handoff (`SLACK_WEBHOOK_URL`):** When configured, `send_slack_summary()` posts a structured shift summary to your Slack channel on completion. Delivery is best-effort (logs a warning on network errors without failing the run) and strictly validates the `https://hooks.slack.com/services/` prefix.

---

## Honest Engineering Limitations (Why We Never Auto-Merge)

Night Shift Crew intentionally opens **isolated review PRs** and never auto-merges to `main`. Auditing real overnight diffs against `networkx` highlighted why human review remains essential:

1. **Optional Test Dependencies:** In our baseline run (`20261220_235228`), `numpy` was not yet installed in `networkx`'s `.venv`, so 390 optional tests were skipped and a semantic NumPy bug (`PR #8`) slipped past Gate 2. Installing `numpy` before our primary `20261221_193614` run activated 267 additional tests (`8,460 passed`) to close that blind spot.
2. **Spec Semantics Beyond Unit Tests:** Rules like `python:S5332` (flagging `http://` XML namespace URIs in GEXF schemas) or `python:S1845` (renaming class attributes) can pass internal tests while affecting external callers or XML specs.
3. **Independent Branch Overlap:** Because every issue branches cleanly off `main` for isolation, multiple fixes in the same file can require minor rebase/conflict resolution during morning merge.

---

## Quickstart & Running the Crew

### Prerequisites

- Python `3.12+` and [`uv`](https://docs.astral.sh/uv/)
- Node.js `22.18+` (for Omega CLI and the React Control Center UI)
- `git`, `tirion`, `omega` (optional — falls back to direct `tirion` if missing), and `gh` CLI (required only for `--pr`)
- Local LLM backend (e.g., Ollama / `llamacpp` running `qwen3.5:9b`) or any Tirion-supported model provider

### 1. Install Dependencies & Verify Tests

```bash
git clone [https://github.com/Rathan-r-nayak/night-shift-crew.git](https://github.com/Rathan-r-nayak/night-shift-crew.git)
cd night-shift-crew
uv sync
uv run pytest -q
```

### 2. Optional — Enable Slack Shift-Completion Alerts

Export your Slack Incoming Webhook URL before launching the UI or CLI (never commit webhook URLs to git):

```bash
export SLACK_WEBHOOK_URL="https://hooks.slack.com/services/YOUR/WEBHOOK/URL"
```

### 3. Option A — Launch the Control Center Web UI (Recommended)

Start the FastAPI backend and Vite frontend in two terminals:

```bash
# Terminal 1 — FastAPI backend ([http://127.0.0.1:8000](http://127.0.0.1:8000))
uv run uvicorn night_shift_crew.api:app --host 127.0.0.1 --port 8000
```

```bash
# Terminal 2 — React / Vite dashboard (http://localhost:5173)
cd ui
npm install
npm run dev
```

Open `http://localhost:5173`, click **Start Unattended Shift**, enter your target repo path, SonarQube project key, and test command, and launch.

### 4. Option B — Run Directly via CLI

**Single-pass local dry run:**

```bash
uv run python -m night_shift_crew.main \
  --target ../networkx \
  --project Rathan-r-nayak_networkx \
  --base-branch main \
  --max-issues 5 \
  --test-cmd ".venv/bin/pytest -n auto -q --tb=short"
```

**6+ hour unattended overnight shift with PR creation:**

```bash
uv run python -m night_shift_crew.main \
  --target ../networkx \
  --project Rathan-r-nayak_networkx \
  --base-branch main \
  --max-issues 999 \
  --max-hours 6.2 \
  --poll-interval 300 \
  --retries 2 \
  --push \
  --pr \
  --test-cmd ".venv/bin/pytest -n auto -q --tb=short"
```

Useful flags:
- `--run-id <id>`: resume a specific run directory under `runs/`.
- `--direct-tirion`: bypass `omega subagent run` and invoke `tirion` directly.
- `--test-cmd "<cmd>"`: works with any test runner (`pytest`, `python -m unittest`, etc.).

Inspect tracked Omega + Tirion subagent sessions at any time:

```bash
omega subagent list
```

---

## Pull-the-Plug Test (Crash Recovery Verification)

Verify crash safety and zero repeated work in under 2 minutes:

1. **Start a shift:**
   ```bash
   uv run python -m night_shift_crew.main \
     --target ../networkx \
     --project Rathan-r-nayak_networkx \
     --base-branch main \
     --max-issues 5 \
     --test-cmd ".venv/bin/pytest -n auto -q --tb=short"
   ```
   Wait for Issue #1 to complete (atomically checkpointed to `state/night_shift_state.json`) and for Tirion to begin working on Issue #2 on a `night-shift/...` branch.

2. **Pull the plug** mid-issue with `Ctrl+C` (or close the terminal / `kill -9` the worker).
   - `state/active_run.txt` remains on disk with the interrupted `<run_id>`.
   - `state/night_shift_state.json` stays intact and uncorrupted.

3. **Restart the exact same command:**
   ```bash
   uv run python -m night_shift_crew.main \
     --target ../networkx \
     --project Rathan-r-nayak_networkx \
     --base-branch main \
     --max-issues 5 \
     --test-cmd ".venv/bin/pytest -n auto -q --tb=short"
   ```
   Observe in `runs/<run_id>/run.log`:
   - `=== RESUMING RUN <run_id> (skipping N already-processed issues) ===`
   - Automatic cleanup of the interrupted `night-shift/...` branch back to `main`
   - Zero repeated work on Issue #1, continuing straight from Issue #2 into the same `run.log`, `omega_trace.json`, and `morning_report.md`

---

## Repository Structure

```text
night-shift-crew/
├── src/night_shift_crew/
│   ├── agents/
│   │   ├── scanner_agent.py    # Paginated SonarQube triage + severity sort + per-rule cap
│   │   ├── fixer_agent.py      # Omega -> Tirion isolated branch execution
│   │   ├── verifier_agent.py   # 3-Gate verification (blast-radius/anti-cheat, tests, diff/PR)
│   │   └── reporter_agent.py   # Morning Report generator + Slack webhook handoff
│   ├── api.py                  # FastAPI backend for Control Center UI & live log streaming
│   ├── main.py                 # Shift loop, crash-resume orchestration & CLI
│   ├── state.py                # Atomic JSON checkpointing (fsync + os.replace)
│   └── utils.py                # Input allowlists, log sanitization & retry backoff
├── ui/                         # React + Vite Control Center Dashboard
├── tests/                      # 104+ unit tests (scanner, fixer, verifier, reporter, state, API)
├── runs/                       # Timestamped shift logs, Omega traces & per-run reports
├── reports/morning_report.md   # Latest shift handoff report
├── state/                      # Runtime checkpoints (night_shift_state.json, last_config.json)
└── LICENSE                     # MIT License
```

---

## AI Tools Used (Hackathon Disclosure)

- **Tirion** — Primary coding agent used for feature/test development, SonarQube remediation, and as the live runtime fix agent orchestrated by Omega (`qwen3.5:9b` local model via `llamacpp` / Ollama).
- **Antigravity** — Supporting AI coding environment used during development.
- **Gemini** — Used for architecture review, planning, and documentation drafting.

---

## License

Released under the [MIT License](LICENSE) — Copyright (c) 2026 Rathan R Nayak.