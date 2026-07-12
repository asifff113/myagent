# Personal Agentic Engineering System — README

**Status:** v1.0 — Implementation Specification (expands the reviewed draft plan into build-ready detail)
**Stack:** PydanticAI v2 (Core + Capabilities + Harness) · OpenAI models · MCP · Agent Skills · pydantic-evals · SQLite

This document is meant to be dropped at the root of the project and used directly to implement it — section 7 is written at module level (real file paths, real function signatures) specifically so it can drive implementation.

## Table of Contents

0. [Executive Summary](#0-executive-summary)
1. [Philosophy](#1-philosophy)
2. [Architecture](#2-architecture)
3. [Repository Structure](#3-repository-structure)
4. [Environment & Setup](#4-environment--setup)
5. [Core Implementation Guide](#5-core-implementation-guide)
6. [Determinism vs. Creativity](#6-determinism-vs-creativity)
7. [Cost & Token Strategy](#7-cost--token-strategy)
8. [Implementation Checklist](#8-implementation-checklist)
9. [Testing & Validation Checklist](#9-testing--validation-checklist)
10. [Operating the System Day-to-Day](#10-operating-the-system-day-to-day)
11. [Extension Roadmap](#11-extension-roadmap)
12. [Feedback & Next Steps](#12-feedback--next-steps)

---

## 0. Executive Summary

A five-way router (**Orchestrator**) sits in front of four capability-scoped agents — **Research**, **Creative/Ideation**, **Builder**, **Critic** — each running on the cheapest OpenAI model tier that can honestly do its job. Specialized know-how lives in **Skills** (`SKILL.md` folders, loaded progressively so you only pay tokens for what you actually use), external systems are reached through **MCP servers**, and every run is capped by both a custom SQLite spend ledger and PydanticAI's own `UsageLimits`. Creativity is a per-call temperature setting inside a structured schema, not a separate "unstructured mode" — the system stays deterministic in its container even when the content inside it is deliberately divergent. Nothing here is chaotic: every path through the flowchart in §2 either produces a typed, validated result or stops for you.

---

## 1. Philosophy

1. **Determinism lives in code, not prose.** Branching logic belongs in Python, not in a system prompt hoping to be read carefully.
2. **Every model call is a priced decision, made in code**, not a global default. *(→ token efficiency)*
3. **Discovery is cheap; depth loads on demand.** Skill metadata is always visible; full instructions load only on use. *(→ token efficiency)*
4. **Structured in, structured out, everywhere** — including creative output. A brainstorm is still a validated list of scored `IdeaCard`s, not free text. *(→ deterministic, not chaotic)*
5. **Creativity is a knob, not a mode.** Temperature and skill selection vary per call; the schema around the output never does. *(→ 10x/creative, without giving up determinism — see §6)*
6. **One well-tooled agent beats five chatty ones.** A new agent is added only when a task needs a genuinely separate context and toolset — not for org-chart aesthetics.
7. **Human sign-off scales with blast radius.** Cheap, reversible actions run unattended; anything that spends real money, pushes code, or deletes/overwrites files stops for you.
8. **If it isn't measured, it isn't optimized.** Every run is logged and cost-tracked; nothing is trusted with real budget until it passes the eval set in §5.11.

---

## 2. Architecture

### 2.1 Request lifecycle, end to end

```mermaid
flowchart TD
    U[You — CLI input] --> O[Orchestrator]
    O --> G{Budget Governor}
    G -->|ok| O
    G -->|near limit or HIGH stakes| HCP[Human checkpoint]
    O -->|RESEARCH| R[Research Agent]
    O -->|CREATIVE| CR[Creative / Ideation Agent]
    O -->|BUILD| B[Builder Agent]
    O -->|REVIEW| C[Critic Agent]
    R --> RT[Search / Fetch MCP / Research Skills]
    CR --> CRT[Creative Skills — higher temperature]
    B --> BT[CodeMode / Filesystem+Git+GitHub MCP / Builder Skills]
    R --> C
    CR --> C
    B --> C
    C -->|PASS| OUT[Structured result to you]
    C -->|REVISE| O
    C -->|FAIL| HCP
    O --> LOG[(Logfire + spend ledger)]
```

In words: you give it a task → **Orchestrator** (cheapest model) classifies `task_type` + `complexity` and checks the budget gate before doing anything else → the right specialist runs with only the tools/Skills it needs → **Critic** scores the result against an explicit rubric → `PASS` returns to you, `REVISE` loops back once, `FAIL` stops and asks you rather than looping forever. Every hop's token usage rolls up into one running total for the whole request.

### 2.2 Agent roster

| Agent | Model (see §7 for constants) | Job | Temperature | Capabilities |
|---|---|---|---|---|
| **Orchestrator** | `MODEL_NANO` (`gpt-5.4-nano`) | Classify, gate on budget, dispatch. Never answers the task itself. | 0.1 (routing should be boring) | Budget-check tool, `UsageLimits` |
| **Research** | `MODEL_MID` (`gpt-5.6-terra`) | Fact-finding, comparisons, lookups | 0.2 | `WebSearch`/DuckDuckGo, Fetch MCP, Research Skills |
| **Creative / Ideation** | `MODEL_MID` | Brainstorming, open-ended exploration, "10x idea" requests | 0.9 | Creative Skills, no external tools by default |
| **Builder** | `MODEL_MID`, escalate to `MODEL_FRONTIER` on repeated failure | Write/edit/test code, repo ops | 0.2 | `CodeMode`, Filesystem+Git+GitHub MCP, Builder Skills |
| **Critic** | `MODEL_MINI` (`gpt-5.4-mini`) | Score any of the above against a rubric | 0.0 | None — pure judgment call on given text |

No fifth "DevOps" agent — deploying, containerizing, and CI wiring are **Skills the Builder loads on demand**, not a separate agent burning its own routing overhead.

### 2.3 Capability & tool inventory

| Capability | Source | Notes |
|---|---|---|
| `WebSearch` | `pydantic_ai.capabilities` (Core) | Billed per-call by OpenAI on top of tokens |
| `MCP(url, native=True)` | `pydantic_ai.capabilities` (Core) | Uniform tool access; native flag skips a local round trip where supported |
| `CodeMode` | `pydantic-ai-harness` | Model writes Python to chain tool calls in one round trip instead of one model turn per call — the biggest single token-saver for Builder |
| `SkillsCapability` | `pydantic-ai-skills` (community, `agentskills.io`-compliant) | Progressive-disclosure capability packages |
| Filesystem MCP | `@modelcontextprotocol/server-filesystem` | Scoped to `./workspace` only, never your home directory |
| Git MCP | `mcp-server-git` | Local repo operations |
| GitHub MCP (hosted) | `https://api.githubcopilot.com/mcp/` | PRs, issues, code search, CI status |
| Fetch MCP | `@modelcontextprotocol/server-fetch` | Clean web page/doc retrieval for Research |
| `mcp-run-python` *(alt to CodeMode)* | Pydantic team | Sandboxed Python execution as its own MCP server |

### 2.4 Guardrails

- Skills only from sources you wrote or explicitly trust — a Skill is instructions *and code*.
- Filesystem MCP scoped to one explicit workspace directory.
- GitHub token scoped to minimum repo permissions.
- Human-in-the-loop tool approval (PydanticAI Core feature) gated on: spend beyond a per-call threshold, any `git push`/PR merge, any destructive filesystem operation.
- The budget ledger is a hard stop, `UsageLimits` is the second, framework-enforced backstop.

---

## 3. Repository Structure

```
personal-agent/
├── config.py                      # model tier constants, budget constants
├── schemas.py                     # every Pydantic model shared across agents
├── main.py                        # CLI entry point — full request lifecycle
├── agents/
│   ├── orchestrator.py
│   ├── research.py                 # research_agent + creative_agent
│   ├── builder.py
│   └── critic.py
├── tools/
│   ├── budget_ledger.py            # SQLite-backed spend ledger
│   └── mcp_config.json             # multi-server MCP config
├── skills/
│   ├── research/web-research/SKILL.md
│   ├── creative/brainstorm-remix/SKILL.md
│   └── builder/{dockerize-service,deploy-vps}/SKILL.md
├── evals/
│   ├── datasets/core_tasks.yaml
│   └── run.py
├── workspace/                      # the ONLY directory Filesystem/Git MCP can touch
├── ledger.sqlite3                  # generated at runtime
├── pyproject.toml
├── .env.example
└── README.md                       # this file
```

---

## 4. Environment & Setup

```bash
# Phase 0 — scaffold
curl -LsSf https://astral.sh/uv/install.sh | sh   # if uv isn't installed yet
uv init personal-agent && cd personal-agent
mkdir -p agents tools skills/research skills/creative skills/builder evals/datasets workspace

# dependencies — confirm exact extras against the current package before running, they move fast
uv add "pydantic-ai-slim[openai,mcp,fastmcp,logfire]"
uv add pydantic-ai-harness pydantic-ai-skills pydantic-evals

git init && cat > .gitignore <<'EOF'
.env
ledger.sqlite3
__pycache__/
.venv/
EOF
```

`.env.example`:
```
OPENAI_API_KEY=
GITHUB_PERSONAL_ACCESS_TOKEN=
```

`pyproject.toml` (essentials):
```toml
[project]
name = "personal-agent"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "pydantic-ai-slim[openai,mcp,fastmcp,logfire]",
    "pydantic-ai-harness",
    "pydantic-ai-skills",
    "pydantic-evals",
]
```

---

## 5. Core Implementation Guide

### 5.1 `config.py` — single source of truth for models and budget

```python
MODEL_NANO = "openai:gpt-5.4-nano"        # routing — effectively free
MODEL_MINI = "openai:gpt-5.4-mini"        # critic, light tasks
MODEL_MID = "openai:gpt-5.6-terra"        # default specialist work
MODEL_FRONTIER = "openai:gpt-5.6-sol"     # escalation only — hard bugs, real architecture calls

BUDGET_USD = 120.0
BUDGET_FLOOR_USD = 5.0   # automated calls never push remaining budget below this
```

### 5.2 `schemas.py` — every structured contract in the system

```python
from typing import Literal
from pydantic import BaseModel

class RouteDecision(BaseModel):
    task_type: Literal["RESEARCH", "BUILD", "REVIEW", "CREATIVE", "MIXED"]
    complexity: Literal["LOW", "MEDIUM", "HIGH"]
    reason: str

class ResearchBrief(BaseModel):
    summary: str
    key_findings: list[str]
    sources: list[str]
    confidence: Literal["LOW", "MEDIUM", "HIGH"]

class IdeaCard(BaseModel):
    title: str
    description: str
    novelty_score: int      # 1–10, self-rated
    feasibility_score: int  # 1–10, self-rated
    est_effort: Literal["HOURS", "DAYS", "WEEKS"]

class CreativeOutput(BaseModel):
    ideas: list[IdeaCard]
    recommended: str        # title of the recommended idea
    rationale: str

class BuildResult(BaseModel):
    summary: str
    files_changed: list[str]
    tests_run: bool
    tests_passed: bool | None
    follow_ups: list[str]

class CriticVerdict(BaseModel):
    verdict: Literal["PASS", "REVISE", "FAIL"]
    score: int               # 0–100
    issues: list[str]
    must_fix: list[str]
```

Nothing crosses an agent boundary that isn't one of these. This is what "deterministic" means mechanically in this system.

### 5.3 `tools/budget_ledger.py` — the hard stop

```python
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone

@dataclass
class Ledger:
    budget_usd: float
    db_path: str = "ledger.sqlite3"

    def _conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""CREATE TABLE IF NOT EXISTS calls (
            ts TEXT, agent TEXT, model TEXT,
            input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL
        )""")
        return conn

    def record(self, agent: str, model: str, input_tokens: int, output_tokens: int, cost_usd: float) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO calls VALUES (?, ?, ?, ?, ?, ?)",
                (datetime.now(timezone.utc).isoformat(), agent, model, input_tokens, output_tokens, cost_usd),
            )

    def spent(self) -> float:
        with self._conn() as conn:
            return conn.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM calls").fetchone()[0]

    def remaining(self) -> float:
        return self.budget_usd - self.spent()

    def gate(self, estimated_cost: float, high_stakes: bool = False) -> bool:
        """True = proceed without a human checkpoint."""
        if high_stakes:
            return False
        from config import BUDGET_FLOOR_USD
        return self.remaining() - estimated_cost > BUDGET_FLOOR_USD
```

### 5.4 `agents/orchestrator.py`

```python
from dataclasses import dataclass
from pydantic_ai import Agent, RunContext
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import UsageLimits
from config import MODEL_NANO
from schemas import RouteDecision
from tools.budget_ledger import Ledger

@dataclass
class OrchestratorDeps:
    ledger: Ledger

orchestrator = Agent(
    MODEL_NANO,
    deps_type=OrchestratorDeps,
    output_type=RouteDecision,
    model_settings=ModelSettings(temperature=0.1),
    instructions=(
        "ROLE: task router for a personal engineering + creative agent system. "
        "You do not answer tasks yourself — only classify and return the schema.\n"
        "RESEARCH: lookups, comparisons, fact-finding.\n"
        "CREATIVE: brainstorming, ideation, open-ended exploration.\n"
        "BUILD: writing/editing/testing code, repo operations.\n"
        "REVIEW: scoring or auditing something that already exists.\n"
        "MIXED: genuinely needs more than one of the above in sequence.\n"
        "Pick the LOWEST complexity that honestly fits — do not default to HIGH."
    ),
)

@orchestrator.tool
async def check_budget(ctx: RunContext[OrchestratorDeps]) -> str:
    """Call before returning HIGH complexity. Reports remaining budget."""
    return f"${ctx.deps.ledger.remaining():.2f} remaining"

DEFAULT_LIMITS = UsageLimits(total_tokens_limit=5_000)
```

### 5.5 `agents/research.py` — Research and Creative/Ideation live here together, split only by temperature and Skills

```python
from pydantic_ai import Agent
from pydantic_ai.settings import ModelSettings
from pydantic_ai_skills import SkillsCapability
from config import MODEL_MID
from schemas import ResearchBrief, CreativeOutput

research_agent = Agent(
    MODEL_MID,
    output_type=ResearchBrief,
    model_settings=ModelSettings(temperature=0.2),
    instructions="You are a careful researcher. Every claim in key_findings needs a matching entry in sources.",
    capabilities=[SkillsCapability(directories=["./skills/research"])],
)

creative_agent = Agent(
    MODEL_MID,
    output_type=CreativeOutput,
    model_settings=ModelSettings(temperature=0.9),
    instructions=(
        "Generate genuinely different ideas — different mechanism, audience, or medium — "
        "not five variations on one theme. Score every idea honestly; low feasibility is data, not failure. "
        "Always recommend exactly one and say why."
    ),
    capabilities=[SkillsCapability(directories=["./skills/creative"])],
)
```

### 5.6 `agents/builder.py`

```python
from pydantic_ai import Agent
from pydantic_ai.settings import ModelSettings
from pydantic_ai.mcp import MCPServerStdio, MCPServerStreamableHTTP
from pydantic_ai_harness import CodeMode
from pydantic_ai_skills import SkillsCapability
from config import MODEL_MID
from schemas import BuildResult
import os

filesystem_mcp = MCPServerStdio("npx", args=["-y", "@modelcontextprotocol/server-filesystem", "./workspace"])
git_mcp = MCPServerStdio("uvx", args=["mcp-server-git", "--repository", "./workspace"])
github_mcp = MCPServerStreamableHTTP(
    "https://api.githubcopilot.com/mcp/",
    headers={"Authorization": f"Bearer {os.environ.get('GITHUB_PERSONAL_ACCESS_TOKEN', '')}"},
)

builder_agent = Agent(
    MODEL_MID,
    output_type=BuildResult,
    model_settings=ModelSettings(temperature=0.2),
    instructions=(
        "Make the smallest correct change that solves the problem. "
        "Always run tests before reporting tests_passed — never guess at that field."
    ),
    capabilities=[CodeMode(), SkillsCapability(directories=["./skills/builder"])],
    toolsets=[filesystem_mcp, git_mcp, github_mcp],
)
```

### 5.7 `agents/critic.py`

```python
from pydantic_ai import Agent
from pydantic_ai.settings import ModelSettings
from config import MODEL_MINI
from schemas import CriticVerdict

critic_agent = Agent(
    MODEL_MINI,
    output_type=CriticVerdict,
    model_settings=ModelSettings(temperature=0.0),
    instructions=(
        "Score the given output against: correctness, completeness, and whether it actually answers "
        "the original request. REVISE if fixable in one more pass; FAIL only if the approach itself is wrong. "
        "must_fix must be specific — 'improve quality' is not acceptable feedback. "
        "If verdict is PASS, must_fix must be empty."
    ),
)
```

### 5.8 A complete Skill — `skills/research/web-research/SKILL.md`

```markdown
---
name: web-research
description: Structured approach to conducting thorough, source-grounded web research on a topic
version: 1.0.0
category: research
---

# Web Research Skill

## When to use
Whenever the task requires finding, comparing, or verifying information rather than reasoning from what you already know.

## Process
1. State the specific question(s), not the general topic.
2. Search narrow before broad; at least 2 differently-worded queries per sub-question.
3. Prefer primary sources (official docs, first-party pricing pages) over aggregators.
4. Note which source backs every claim that will end up in the output.
5. If sources disagree, say so explicitly rather than picking one silently.

## Output
Always a `ResearchBrief` — summary, key_findings (one fact each), sources, honest confidence rating.
```

### 5.9 A complete Skill — `skills/creative/brainstorm-remix/SKILL.md`

```markdown
---
name: brainstorm-remix
description: Generate genuinely divergent ideas by recombining constraints, not by listing minor variations
version: 1.0.0
category: creative
---

# Brainstorm / Remix Skill

## When to use
Open-ended ideation — "give me project ideas," "what's an unusual angle on X," "how else could this work."

## Process
1. Write down the real constraints (time, skills, budget, audience) before generating anything.
2. Generate at least 5 ideas that differ on a *structural* axis (mechanism, audience, or medium) — not restatements of one idea.
3. Score novelty and feasibility independently and honestly.
4. Recommend one, and say why.

## Output
Always a `CreativeOutput` — a list of `IdeaCard`s plus one recommended pick with rationale.
```

### 5.10 `main.py` — the whole lifecycle wired together

```python
import asyncio
from agents.orchestrator import orchestrator, OrchestratorDeps, DEFAULT_LIMITS
from agents.research import research_agent, creative_agent
from agents.builder import builder_agent
from agents.critic import critic_agent
from tools.budget_ledger import Ledger
from config import BUDGET_USD

SPECIALISTS = {
    "RESEARCH": research_agent,
    "CREATIVE": creative_agent,
    "BUILD": builder_agent,
}

async def handle(task: str, ledger: Ledger):
    route = await orchestrator.run(task, deps=OrchestratorDeps(ledger=ledger), usage_limits=DEFAULT_LIMITS)
    decision = route.output
    print(f"[router] {decision.task_type} / {decision.complexity} — {decision.reason}")

    if decision.complexity == "HIGH" and not ledger.gate(estimated_cost=0.50, high_stakes=True):
        print("[stop] HIGH-complexity task — confirm before continuing.")
        return None

    specialist = SPECIALISTS.get(decision.task_type, research_agent)
    result = await specialist.run(task, usage=route.usage())

    verdict = await critic_agent.run(str(result.output), usage=route.usage())
    print(f"[critic] {verdict.output.verdict} ({verdict.output.score}/100)")
    if verdict.output.verdict == "FAIL":
        print("[stop] Critic failed this output — needs your eyes, not another auto-retry.")

    return result.output, verdict.output

if __name__ == "__main__":
    ledger = Ledger(budget_usd=BUDGET_USD)
    task = input("Task: ")
    asyncio.run(handle(task, ledger))
```

### 5.11 `evals/datasets/core_tasks.yaml` — routing sanity checks (grow this from your own real tasks)

```yaml
cases:
  - name: route_simple_research_task
    inputs: "What's the current price of gpt-5.6-terra?"
    expected_output: { task_type: RESEARCH, complexity: LOW }
    metadata: { category: routing }

  - name: route_creative_task
    inputs: "Give me five unusual weekend project ideas using a Raspberry Pi"
    expected_output: { task_type: CREATIVE, complexity: MEDIUM }
    metadata: { category: routing }

  - name: route_build_task
    inputs: "Add retry logic with exponential backoff to the HTTP client"
    expected_output: { task_type: BUILD, complexity: MEDIUM }
    metadata: { category: routing }
```

`evals/run.py` loads this dataset with `pydantic_evals.Dataset`, runs each case's `inputs` through `orchestrator`, and asserts `task_type`/`complexity` match `expected_output` — one command, printed pass/fail report, per the Evals framework's own `evaluate_sync()` + `EvaluationReport.print()` pattern.

---

## 6. Determinism vs. Creativity

This is the direct answer to "creative and 10x, but not chaotic":

- **The container is always deterministic.** Every agent's `output_type` is a fixed Pydantic schema. A brainstorm session can never degrade into unstructured rambling — it's always a validated `CreativeOutput` with scored `IdeaCard`s, whether the underlying idea is safe or wild.
- **Divergence is a per-call `temperature`, not a system property.** Orchestrator/Builder/Critic run at 0.0–0.2 because routing and code changes should be boring and repeatable. The Creative agent runs at 0.9 because idea generation should *not* be repeatable — but its output shape never changes.
- **The Critic still checks creative output.** A `CreativeOutput` still goes through the same rubric pass as everything else — it just gets judged on "did you actually diverge, did you score honestly," not "is this code correct."
- **Practical effect:** you can ask this system for something genuinely unconventional and get back a structured, comparable, saved artifact — not a wall of prose you have to re-read to extract the one useful line.

---

## 7. Cost & Token Strategy

| Tier | Model | Input/1M | Cached/1M | Output/1M | Use |
|---|---|---|---|---|---|
| Nano | `gpt-5.4-nano` | $0.20 | $0.02 | $1.25 | Orchestrator |
| Mini | `gpt-5.4-mini` | $0.75 | $0.075 | $4.50 | Critic |
| Mid | `gpt-5.6-terra` | $2.50 | $0.25 | $15.00 | Research, Creative, Builder |
| Frontier | `gpt-5.6-sol` | $5.00 | $0.50 | $30.00 | Escalation only |

- **Batch API** (-50%, ~24h) for anything non-interactive — bulk skill drafting, overnight research digests.
- **Cached input** (~-90% on repeated prefixes) rewards tight iteration sessions; the window is short, so it helps most within one active sitting.
- **Local code execution is free** — `CodeMode`'s sandbox or `mcp-run-python` run on your own machine instead of OpenAI's billed container.
- **Illustrative math:** a full request (route + specialist + critic) lands around **$0.05–0.10** at the Mid tier. $120 at that rate is comfortably several hundred to low-thousands of complete requests — rebuild this estimate once you have real Logfire numbers.

---

## 8. Implementation Checklist

**Phase 0 — Environment**
- [ ] `uv init`, Python 3.12+, repo structure from §3
- [ ] Dependencies installed (§4)
- [ ] `.env` populated, gitignored
- [ ] One raw PydanticAI call against `gpt-5.4-nano` succeeds

**Phase 1 — Schemas & Config**
- [ ] `config.py` with all four model constants + budget constants
- [ ] `schemas.py` with all six models from §5.2
- [ ] Each schema validates against one hand-written example dict

**Phase 2 — Budget Ledger**
- [ ] `tools/budget_ledger.py` implemented per §5.3
- [ ] `record()` / `spent()` / `remaining()` / `gate()` unit-tested with 3 fake calls

**Phase 3 — Orchestrator**
- [ ] `agents/orchestrator.py` per §5.4, all 5 task types in the instructions
- [ ] `check_budget` tool wired, `UsageLimits` set
- [ ] Logfire instrumented (`logfire.configure()` + `logfire.instrument_pydantic_ai()`)
- [ ] 5 varied sample tasks route to sensible `task_type`/`complexity`

**Phase 4 — Research & Creative**
- [ ] `agents/research.py` — both agents, correct temperatures
- [ ] `skills/research/web-research/SKILL.md`, `skills/creative/brainstorm-remix/SKILL.md`
- [ ] Search tool wired (DuckDuckGo for routine, `WebSearch` reserved for high-value lookups)
- [ ] One research task returns a valid `ResearchBrief` with real sources
- [ ] One creative task returns 5 structurally distinct `IdeaCard`s, not 5 rewordings

**Phase 5 — Builder**
- [ ] `agents/builder.py` — `CodeMode` + Filesystem/Git/GitHub MCP, scoped to `./workspace`
- [ ] At least one real Skill under `skills/builder/` built from something you actually repeat
- [ ] Builder makes one trivial real change to a scratch repo and reports `BuildResult` accurately

**Phase 6 — Critic**
- [ ] `agents/critic.py` per §5.7
- [ ] Feed it one deliberately broken output — confirm it catches the break and `must_fix` is non-empty

**Phase 7 — Wiring & CLI**
- [ ] `main.py` per §5.10 — full lifecycle, usage roll-up confirmed end to end
- [ ] `HIGH` complexity + low remaining budget correctly triggers a human checkpoint
- [ ] Critic `FAIL` stops the loop instead of auto-retrying forever

**Phase 8 — Observability & Governance**
- [ ] Logfire project live, every agent instrumented
- [ ] Ledger total cross-checked against OpenAI's own usage dashboard after a real session
- [ ] One task type routed through Batch for a genuine non-urgent job

**Phase 9 — Evals**
- [ ] `evals/datasets/core_tasks.yaml` grown to 15–30 cases from your own real tasks
- [ ] `evals/run.py` — one command, pass/fail report
- [ ] All green before trusting any prompt/schema change with real budget

**Phase 10 — Optional / Stretch**
- [ ] DBOS wrap for anything expected to run long/unattended
- [ ] Packaged CLI entry point (`pip install -e .`)
- [ ] Decide what, if anything, gets open-sourced

---

## 9. Testing & Validation Checklist

Quick, concrete "is this phase actually done" checks:

- [ ] **Phase 0:** `python -c "import pydantic_ai; print(pydantic_ai.__version__)"` runs clean
- [ ] **Phase 3:** Logfire trace for a routing call shows total tokens under ~1,000
- [ ] **Phase 4:** Logfire trace shows Skill *metadata only* in context until `load_skill` actually fires — proves progressive disclosure is working, not just configured
- [ ] **Phase 5:** each MCP server answers a trivial call (list files, `git status`, list open PRs) before Builder is trusted with a real task
- [ ] **Phase 7:** a full request round-trips Orchestrator → specialist → Critic and the parent run's total usage equals the sum of its children's
- [ ] **Phase 9:** `evals/run.py` exits 0 before any prompt change is considered "done"

---

## 10. Operating the System Day-to-Day

```bash
python main.py
Task: <type anything — research question, "give me ideas for...", a coding task>
```

- Check spend any time: `python -c "from tools.budget_ledger import Ledger; print(Ledger(120.0).remaining())"`
- Add a new Skill: create a folder + `SKILL.md` under the right `skills/<category>/` directory — no code changes needed, it's discovered automatically.
- Force escalation on a stuck Builder task: re-run with `MODEL_FRONTIER` passed explicitly as an override rather than waiting on automatic escalation logic (keep this manual in v1 — automatic escalation is a Phase 10 idea, not a v1 one).
- A `REVISE` verdict loops once automatically; a second `REVISE` or any `FAIL` should land in front of you, not retry silently.

---

## 11. Extension Roadmap

- **DBOS durable execution** for tasks that should survive a crash mid-run.
- **Pydantic AI Gateway** (via Logfire, BYOK) if a second model provider gets added later.
- **Richer memory** — right now, persistence is just `result.all_messages()` + the ledger serialized to SQLite after each run; a proper memory layer is a legitimate later project, not a v1 requirement.
- **Packaging & sharing** — if the "popularity" goal matters to you, this is the natural point to write it up or open-source the Skills packs, once the eval set proves it's actually reliable.

---

## 12. Feedback & Next Steps

This expands the reviewed architecture into build-ready detail — nothing here is implemented yet. Redline whatever's wrong (model choices, schema shapes, the Creative/temperature split, anything), and once you sign off, implementation proceeds phase by phase against §8, checked off against §9 as it goes.
