Intelligent Automation of Motor-Insurance Claims

Two automation solutions over one process:
- **Solution A — FNOL Intake Bot (RPA):** reads each claim submission, applies eight eligibility rules, and registers valid claims by driving a legacy web portal. Defective ones are referred with an auto-drafted query letter.
- **Solution B — Triage Agent (agentic/AI):** an LLM agent with five tools reads each registered claim and assigns a triage band (fast-track / standard / complex / SIU referral) with a written rationale.

All data is synthetic — no real policyholder information is used.

## Prerequisites
- **[uv](https://docs.astral.sh/uv/)** — the only thing you must install first (`pip install uv` or see the uv docs).
- **Google Chrome** — optional; only for Solution A's visible-browser demo. The bot has a browserless fallback.
- **OpenAI API key** — only for Solution B.

## Setup
- Install dependencies (creates the venv from the lockfile):
  - `uv sync`
- Configure the key for Solution B:
  - `cp .env.example .env` (Windows: `copy .env.example .env`)
  - Edit `.env` → set `OPENAI_API_KEY=sk-...` and `OPENAI_MODEL=o4-mini`

## Run
- **Everything at once:** `uv run run_all.py`
  - `--no-agent` skips the paid agent step · `--limit 5` runs a small sample
- **Step by step:**
  - `uv run data/generate_data.py` — build the database + 25 FNOL submissions
  - `uv run bpmn/build_bpmn.py` — build the As-Is / To-Be BPMN diagrams
  - `uv run rpa_bot/portal/app.py` — start the mock portal (leave running in its own terminal)
  - `uv run rpa_bot/fnol_bot.py` — Solution A (add `--show --slow 1.5` for the video; `--transport http` for no browser)
  - `uv run agentic/triage_agent.py` — Solution B (`--limit 3` sample · `--baseline` needs no key)

## Outputs
- `data/claims.db` — policies, claim history, claims register
- `data/fnol_inbox/*.xlsx` — 25 submissions (17 clean, 8 with seeded defects)
- `bpmn/*.bpmn`, `bpmn/*.svg` — BPMN 2.0 files (open in bpmn.io / Camunda) + figures
- `outputs/rpa_run_log.json`, `outputs/rpa_exception_queue.csv`, `outputs/query_letters/*.txt` — Solution A results
- `outputs/triage_agent_run.json` — every agent decision + full tool-call transcript

## Layout
IAPA_CA/
  data/       data generator + generated DB and FNOL files
  bpmn/       BPMN model -> .bpmn + .svg (As-Is, To-Be)
  rpa_bot/    Solution A: validation rules, the bot, the mock portal
  agentic/    Solution B: the five tools and the agent loop
  outputs/    everything the two solutions produce at run time
  run_all.py  runs the full pipeline

## Troubleshooting
- **"ClaimsPortal is not responding"** — start the portal before the bot.
- **Selenium can't find a driver** — use `--transport http` (the bot also falls back automatically).
- **`OPENAI_API_KEY is not set`** — finish setup, or run the agent with `--baseline`.
- **Re-triage** — the agent skips already-decided claims; re-run the bot for a clean register (it resets the claims table each run).

