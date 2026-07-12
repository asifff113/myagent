# Personal Agentic System

A token-optimized, model-agnostic multi-agent system on **Pydantic AI v2**:
one cheap Orchestrator routes every task to a specialist (Research, Creative,
Builder), a Critic scores the result, and a SQLite ledger + hard `UsageLimits`
cap every dollar and token.

```
task -> Orchestrator (nano tier: classify + budget gate)
     -> Research | Creative | Builder (mid tier)
     -> Critic (mini tier: PASS / REVISE / FAIL)
     -> structured result + cost report
```

## Setup

```bash
uv sync                      # install everything (Python 3.12+)
copy .env.example .env       # then paste at least one provider key
uv run streamlit run app.py  # web UI (recommended)
uv run python main.py        # or the interactive CLI
```

## Web UI

`streamlit run app.py` gives six pages (architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)):

- **Run Task** — submit tasks, approve/cancel budget checkpoints, typed results with per-run cost
- **Code** — Cline/Roo-style agentic coding chat on your own projects. Open ANY folder on
  disk via "➕ Add folder" (or drop projects into `workspace/`), then chat multi-turn. The
  Builder reads/writes files and runs git/python/pytest/uv scoped to that project only, with
  every tool call visible and every message priced. **Memory layer:** conversations persist
  across app restarts (`sessions.sqlite3`), and each project keeps durable notes in
  `<project>/.myagent/memory.md` — the agent reads them every session, saves new facts via
  its `remember` tool, and you can edit them in the 🧠 Memory popover
- **Dashboard** — budget headline, spend by agent/day, full priced call history
- **Models & Budget / Prompts** — edit both config files in-browser with **guardrails**:
  blocking issues disable Save (broken TOML, missing tiers/prompts), performance-degrading
  choices save but warn visibly (expensive model on the routing tier, oversized prompts,
  huge token limits, billed native search), and hints suggest improvements (missing
  fallbacks, format instructions that schemas already enforce)
- **Skills** — browse/edit/create SKILL.md files with a trust warning
- **Evals** — run the routing dataset from the UI after any prompt change

## Configuration — the only two files you should ever need to edit

| File | What it controls |
|---|---|
| `config/models.toml` | Which model each tier uses (any `provider:model` — OpenAI, OpenRouter, Anthropic, Google, Groq, or any OpenAI-compatible endpoint via `base_url`), fallback chains, budget caps, search mode, pricing fallbacks |
| `config/prompts.toml` | Every agent's system prompt — short by design; edit freely, applies on next run |

Only providers with a key in `.env` are used; if several are available, tiers
automatically become fallback chains (primary provider down → next one tried).

## Cost controls (all enforced in code, not prose)

- **Tiered models** — routing on nano (~$0.0003/call), specialists on mid, frontier only by explicit config change.
- **Budget ledger** (`ledger.sqlite3`) — every call priced (via `genai-prices`, falling back to `models.toml`) and summed; runs stop for approval near the floor, on HIGH-complexity tasks, or over the per-call threshold.
- **`UsageLimits`** — one hard token ceiling per request (`request_token_limit`), a tighter one for routing.
- **Progressive-disclosure Skills** (`skills/*/*/SKILL.md`) — only name + description cost tokens until a skill is actually loaded. Add a folder + SKILL.md; discovered automatically.
- **Free web search by default** (`[search] mode = "local"` → DuckDuckGo); flip to `"native"` for provider-billed search.
- **CodeMode** on the Builder — the model chains N tool calls in one sandboxed `run_code` round trip.

## Day-to-day

- Check spend: `uv run python -c "from core.config import load_settings; from tools.budget_ledger import Ledger; s=load_settings(); print(Ledger(s.budget, s).remaining())"`
- Routing evals (run before trusting any prompt change): `uv run python evals/run.py`
- Tests (offline, no keys needed): `uv run python -m pytest tests -q`
- The Builder only touches `./workspace/`; `git push` is always yours to run.

## Layout

```
config/    models.toml + prompts.toml (edit these)
core/      config loader, model registry (tier -> model), schemas
agents/    orchestrator, research + creative, builder, critic
tools/     budget_ledger (SQLite)
skills/    SKILL.md folders per agent category
evals/     routing dataset + one-command eval runner
tests/     43 offline tests (TestModel — zero API cost)
main.py    full lifecycle CLI
```
