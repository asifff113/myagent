# Architecture — Personal Agentic System (backend + Streamlit UI)

**Status:** v1.1 — backend live-verified 2026-07-11; this document adds the UI layer.
Everything in one place so nothing gets missed: every module, every data flow,
every customization surface, and the guardrail policy that keeps customization
from silently degrading performance.

---

## 1. System overview

```
┌─────────────────────────── Streamlit UI (app.py + ui/) ───────────────────────────┐
│  Run Task │ Dashboard │ Models Config │ Prompts Config │ Skills │ Evals           │
│      │          │            │               │             │        │             │
│      │          │            └───── guardrails.py (block / warn / hint) ─────┐    │
└──────┼──────────┼──────────────────────────────────────────────────────────-┼────┘
       ▼          ▼                                                            ▼
┌─── main.handle() ────┐   ┌── tools/budget_ledger.py ──┐   ┌── config/*.toml ──┐
│ Orchestrator (nano)  │──▶│ SQLite ledger: every call  │   │ models.toml       │
│   ↓ route + gate     │   │ priced (genai-prices) and  │   │ prompts.toml      │
│ Research|Creative|   │   │ summed; hard budget floor  │   │ (user-editable —  │
│ Builder (mid tier)   │   └────────────────────────────┘   │  the ONLY config) │
│   ↓                  │                                    └───────────────────┘
│ Critic (mini tier)   │   ┌── core/ ───────────────────────────────────────────┐
│ PASS/REVISE×1/FAIL   │──▶│ config.py (loads TOMLs) · model_registry.py        │
└──────────────────────┘   │ (tier → provider:model, FallbackModel chains)      │
                           │ schemas.py (all cross-agent contracts)             │
                           └────────────────────────────────────────────────────┘
```

## 2. Layer inventory (nothing-missed checklist)

| Layer | Files | Role | State |
|---|---|---|---|
| Config | `config/models.toml`, `config/prompts.toml` | The entire user-tunable surface | live |
| Core | `core/config.py`, `core/model_registry.py`, `core/schemas.py` | Typed settings, tier→model resolution, contracts | live |
| Agents | `agents/{orchestrator,research,builder,critic}.py` | Factory per agent; model injectable for tests | live |
| Governance | `tools/budget_ledger.py` | SQLite spend ledger + gate; `UsageLimits` per request | live |
| Lifecycle | `main.py::handle()` | route → gate → specialist → critic; REVISE loops once | live |
| Skills | `skills/<category>/<name>/SKILL.md` | Progressive disclosure; discovered automatically | live |
| Evals | `evals/datasets/core_tasks.yaml`, `evals/run.py` | Routing accuracy before trusting prompt changes | live, 8/8 |
| Tests | `tests/` (43 offline, TestModel) | Zero-cost verification of all wiring | green |
| **UI** | `app.py`, `ui/` | Streamlit front-end over all of the above | **this doc** |

## 3. UI architecture

### 3.1 Entry point & navigation
`app.py` uses `st.navigation` with six pages (files under `ui/pages/`):

| Page | Purpose |
|---|---|
| **Run Task** | Submit a task, watch route → specialist → critic, render typed output, per-run cost |
| **Code** | Agentic coding chat on any project: workspace subfolders auto-discovered plus any folder on disk registered via "Add folder" (`core/projects.py` → `config/projects.toml`). Multi-turn `message_history` persisted to `sessions.sqlite3` (survives restarts); per-project durable memory in `<project>/.myagent/memory.md`, loaded into instructions each session and extended by the agent's `remember` tool (`core/memory.py`); tool activity + per-message cost shown; context-growth warning past 30k tokens |
| **Dashboard** | Budget remaining, spend by agent/model/day, call history table |
| **Models** | Edit `models.toml` (raw TOML editor — preserves your comments) with guardrail analysis before save |
| **Prompts** | Edit each agent's prompt individually with live token-cost feedback |
| **Skills** | Browse/add/edit SKILL.md files; new skills discovered automatically |
| **Evals** | Run the routing eval set from the UI, see pass/fail per case |

### 3.2 State management (Streamlit reruns the script on every interaction)
- `ui/state.py` — one place for shared resources:
  - `get_settings()` reloads TOMLs **only when file mtime changes** (fast reruns, instant config pickup, no stale cache).
  - `get_ledger()` cached via `st.cache_resource` (SQLite handle is cheap; connection made per query anyway).
  - `st.session_state["history"]` — list of completed `RunReport`s for the session.
- Agents are rebuilt per run (cheap — construction is milliseconds) so config edits always apply to the next run.

### 3.3 Async bridge & the approval flow
Streamlit is synchronous; agents are async. `ui/runner.py` wraps `main.handle()` in `asyncio.run()`.

The CLI's blocking `input()` checkpoint can't work in a web UI, so approval is **two-phase**:
1. Run with `approve=deny-all`. If the budget/complexity gate trips, `handle()` returns a `stopped` report *before spending on the specialist*.
2. The UI renders the stop reason with **Approve & re-run** / **Cancel** buttons. Approving re-runs `handle()` with `approve=allow`. (The duplicated routing call costs ~$0.0002 — negligible by design, because routing lives on the nano tier.)

### 3.4 Rendering typed outputs
Every specialist returns a schema from `core/schemas.py`, so the Run page renders by type, not by string parsing: `ResearchBrief` → summary + findings/sources lists; `CreativeOutput` → idea cards with score bars; `BuildResult` → files/tests status; `CriticVerdict` → verdict badge + must-fix list. Unknown types fall back to `st.json`.

## 4. Customization & guardrail policy

**Principle: the user can change almost anything; the UI never silently lets a change degrade performance.** Three levels, implemented in `ui/guardrails.py` as pure functions over parsed config (unit-testable, no Streamlit imports):

| Level | UI behavior | Examples |
|---|---|---|
| **BLOCK** (rare — only things that break the system) | Save disabled | Invalid TOML syntax; missing required tier (nano/mini/mid/frontier); missing agent prompt; budget floor ≥ total budget; model spec without `provider:` prefix |
| **WARN** (allowed, but visibly costed) | Save allowed, yellow warning persists | Frontier-priced model on the nano/mini tier (routing on an expensive model multiplies every request's cost); prompt > 600 chars (burns cached-prefix budget every call); `request_token_limit` > 150k (one runaway request could cost dollars); native search mode (billed per call); temperature ≥ 0.5 on orchestrator/builder/critic (routing and code changes should be repeatable); floor < $2 (little headroom to stop overspend) |
| **HINT** (suggestions) | Grey info note | No fallbacks on a tier (a provider outage stops that tier); only one provider key configured; prompt mentions output format (schemas already enforce it — wasted tokens); pricing table missing for a configured model (ledger records $0) |

Guardrails run **on the parsed candidate config before save** (Models/Prompts pages) and **on the active config at app start** (sidebar badge), so a hand-edit outside the UI is also caught.

## 5. Performance principles (UI-specific)

- **No model calls on rerun paths.** Streamlit reruns constantly; anything that costs tokens happens only behind an explicit button.
- **mtime-based config reload** — never re-parse TOML on every widget interaction, never serve stale config.
- **Ledger queries are single aggregate SQL statements** — the dashboard stays instant even with thousands of calls.
- **Raw-text TOML editing** rather than widget-per-field forms: preserves user comments (the files are self-documenting), keeps one honest source of truth, and avoids a lossy TOML round-trip.
- Eval runs and task runs show `st.status` progress and never block navigation.

## 6. File map after this phase

```
app.py                     # streamlit entry: st.navigation over ui/pages/*
ui/
├── state.py               # get_settings (mtime reload), get_ledger, session history
├── runner.py              # async bridge + two-phase approval wrapper
├── guardrails.py          # pure config checks -> [Finding(level, message)]
└── pages/
    ├── run.py             # task runner + typed output rendering
    ├── dashboard.py       # budget + spend analytics
    ├── models_config.py   # models.toml editor + guardrails
    ├── prompts_config.py  # per-agent prompt editor + guardrails
    ├── skills.py          # SKILL.md browser/editor/creator
    └── evals.py           # routing eval runner
tests/test_guardrails.py   # unit tests for every guardrail rule
tests/test_ui_smoke.py     # streamlit AppTest: pages render without a browser
docs/ARCHITECTURE.md       # this file
```

## 7. Explicitly out of scope (so their absence is a decision, not a miss)

- **Auth/multi-user** — single-user local tool; adding auth belongs to a deployment phase.
- **Streaming token-by-token output** — `output_type` schemas arrive whole; partial-schema streaming is a later polish.
- **Harness compaction/memory capabilities** — still experimental in `pydantic-ai-harness` 0.6.0; revisit when stabilized.
- **Editing `.env` from the UI** — secrets stay out of the browser surface deliberately; the UI only shows which providers have keys.
