# Personal Engineering Agent — PydanticAI Build Plan

**Status:** Draft v0.1 — for your review, nothing implemented yet.
**Stack:** PydanticAI v2 (Core + Capabilities + Harness) · OpenAI models · MCP · Agent Skills · pydantic-evals

---

## 0. TL;DR

One cheap **Orchestrator** agent routes every incoming task to one of a small number of **specialist agents** (Research, Builder, Critic), each running on the cheapest OpenAI model tier that can actually do the job. Capabilities — web search, MCP tools, sandboxed code execution — are attached as reusable, composable **Capabilities**, not copy-pasted into every prompt. Specialized know-how (your own recurring workflows) lives in **Skills**: small `SKILL.md` folders whose one-line description is always visible to the model, but whose full instructions only get loaded — and only cost tokens — the moment they're actually used. Every run is capped by a hard token/spend limit enforced by the framework itself, not by hoping the model behaves. Nothing gets built until you've redlined this document.

Budget assumption: I'm reading "120 lots of credits" as **≈$120 USD** in OpenAI API credit. The architecture doesn't depend on the exact figure — only the arithmetic in §5 would need rescaling if that's wrong.

---

## 1. Philosophy

Seven principles this plan is built around. If you disagree with any of these, that disagreement should change the architecture, not just the prompts — flag it in your review.

1. **Determinism lives in code, not in prose.** A Pydantic `output_type` schema and a typed tool constrain what a model *can* say and do. Branching logic ("if the task is X, do Y") belongs in Python or in `pydantic_graph`, never in a system prompt sentence hoping the model reads it carefully.
2. **Every model call is a priced decision.** There's no such thing as a "default model" in this system — the Orchestrator picks a tier per task, in code, based on declared complexity.
3. **Discovery is cheap; depth is loaded on demand.** This is the literal mechanism behind Agent Skills' progressive disclosure — pay a few tokens to know a capability exists, pay the rest only when it's actually invoked.
4. **Structured in, structured out — everywhere.** No regex-scraping model text. If it isn't a Pydantic model, it isn't a contract, and it doesn't cross an agent boundary.
5. **One well-tooled agent beats five chatty ones.** Multi-agent delegation is used only where a genuine separation of concerns earns back the extra round-trip tokens it costs — never as decoration.
6. **Human sign-off scales with blast radius.** Cheap, reversible actions run unattended. Anything that spends real money, pushes code, or deletes/overwrites files gets a checkpoint.
7. **If it isn't measured, it isn't optimized.** Every run logs cost. Nothing gets trusted with real budget until it passes an eval set built from your own real tasks.

---

## 2. Assumptions & Defaults

Flagging these explicitly so your review can correct any of them in one pass:

- **Budget:** ≈$120 USD, OpenAI only for now. The framework is model-agnostic by design, so adding Anthropic/Gemini later is a one-line model-string change, not a rewrite — but nothing in v1 depends on that.
- **Where this runs:** your own machine, CLI-first (fastest to build, zero hosting cost eating into the credit budget). Given your DevOps background, containerizing it for remote/scheduled runs is a natural *later* phase, not a v1 requirement.
- **Language/tooling:** Python 3.12+, `uv` for environment and dependency management.
- **No hosted extras in v1:** no durable-execution engine, no multi-provider gateway, no managed database. These exist in the ecosystem (§4.5) and are named as optional Phase 7 add-ons — adding them now would spend budget on infrastructure instead of on the thing the infrastructure is supposed to produce.
- **Keys:** you supply `OPENAI_API_KEY` and, if you wire in the GitHub MCP server, a scoped `GITHUB_PERSONAL_ACCESS_TOKEN`, as environment variables — never hardcoded.

---

## 3. Current State of the Stack (checked before designing this)

You asked me to actually research PydanticAI before proposing anything — here's what's load-bearing for this plan, in plain terms.

- **PydanticAI reached v2 in June 2026.** Every extension point — tools, instructions, lifecycle hooks, model settings — now collapses into one primitive called a **Capability**, attached via `capabilities=[...]`. The Core package stays small and only ships what needs deep provider integration (`Thinking`, `WebSearch`, `MCP`). Everything else — sandboxed code execution, memory helpers, guardrails, managed prompts — lives in a separately-versioned add-on package that the Pydantic team named, literally, **`pydantic-ai-harness`** ("batteries for your agent"). So "harness engineering," as a design discipline, maps directly onto real, current tooling here — not just a trend word.
- **"Skills" already exists.** The `pydantic-ai-skills` package implements the same open **Agent Skills** standard (`agentskills.io`) that Anthropic published in December 2025 and that has since been adopted by Microsoft, OpenAI, GitHub, and others. `SKILL.md` folders, four discovery tools (`list_skills`, `load_skill`, `read_skill_resource`, `run_skill_script`), metadata pre-loaded, full instructions loaded only on use. This is a community package (not published under the `pydantic` GitHub org) but it's featured directly in PydanticAI's own toolset docs.
- **MCP is genuinely two-way.** PydanticAI agents can consume MCP servers as tools (stdio, Streamable HTTP, SSE — via `MCPToolset` or the higher-level `MCP` capability, which can also delegate to a model provider's *native* server-side MCP support via `native=True`), and can themselves be wrapped as MCP servers/tools for other clients.
- **Multi-agent isn't a special mode — it's plain Python.** *Delegation*: one agent's tool function calls another agent's `.run()` and waits for the result (pass `usage=ctx.usage` so the child's token spend rolls up into the parent's total — this is the mechanism the budget governor in §4 relies on). *Programmatic hand-off*: your own code decides which agent runs next. *Graph-based control*: for real cycles, drop to `pydantic_graph` — the same finite-state-machine library every single `Agent` already runs on internally.
- **`UsageLimits`** — hard caps on request tokens, response tokens, total tokens, and tool-call count — is called out repeatedly as PydanticAI's standout feature relative to LangGraph/CrewAI. It's the framework-level backstop this whole cost strategy leans on.
- **Durable execution exists but is optional**: DBOS (lightweight, runs in-process against SQLite/Postgres, no separate server), Temporal (heavier, needs a cluster), and Prefect are all natively supported. For a $120 personal project, none of these earn their complexity in v1 — DBOS is the one worth revisiting later if a task needs to survive a crash mid-run.
- **A Gateway product exists** (`pydantic-ai-gateway`, now folded into Pydantic Logfire) for unified multi-provider billing/observability. It supports BYOK, so it *could* still draw on your own OpenAI key — but for v1, calling OpenAI directly is simpler and keeps 100% of your $120 doing agent work instead of routing through another product's dashboard.
- **OpenAI's current lineup** (checked directly against OpenAI's own pricing page) gives a genuine cheap → mid → frontier ladder to route across, plus Batch (-50%), automatic prompt caching (~-90% on repeated prefixes), and Priority (~+2x) as separate, independent levers. Full table in §5. Fine-tuning is being wound down for new users as of mid-2026, so it's correctly out of scope here.

---

## 4. Architecture

### 4.1 Flow

```mermaid
flowchart TD
    U[You — CLI input] --> O[Orchestrator]
    O --> G{Budget Governor}
    G -->|ok, low/med complexity| O
    G -->|near limit or high stakes| H[Human checkpoint]
    O -->|RESEARCH| R[Research Agent]
    O -->|BUILD| B[Builder Agent]
    O -->|REVIEW| C[Critic Agent]
    R --> RT[Search / Fetch MCP / Skills]
    B --> BT[CodeMode / Filesystem+Git+GitHub MCP / Skills]
    R --> C
    B --> C
    C -->|pass| OUT[Structured result to you]
    C -->|fail, revise| O
    O --> LOG[(Logfire + spend ledger)]
```

### 4.2 Agent roster

| Agent | Default model | Job | Attached capabilities |
|---|---|---|---|
| **Orchestrator** | `gpt-5.4-nano` | Classify the task, pick a target agent, check the budget gate before dispatching. Never answers the task itself. | Budget ledger tool, `UsageLimits` |
| **Research** | `gpt-5.6-terra` | Web research, docs lookup, structured "idea scorecards" for the explore/discover goal | `WebSearch` (or a cheaper DuckDuckGo tool for routine lookups), Fetch MCP, Skills |
| **Builder** | `gpt-5.6-terra`, escalate to `gpt-5.6-sol` only on repeated failure | Write/edit/test code, run scripts, repo operations | `CodeMode` (Harness), Filesystem + Git + GitHub MCP, Skills |
| **Critic** | `gpt-5.4-mini` | Score Research/Builder output against an explicit rubric before it reaches you | Structured scoring `output_type`, no tools |

Notice there's no separate "DevOps agent." Deploying, containerizing, wiring CI — these are better modeled as **Skills the Builder agent loads on demand** (`dockerize-service`, `deploy-vps`) than as a fifth agent burning its own routing overhead. Add agents only when a task genuinely needs an independent context window and toolset, not for org-chart aesthetics.

### 4.3 Capability & tool inventory

| Capability | Where it comes from | Why |
|---|---|---|
| `WebSearch` | `pydantic_ai.capabilities` (Core) | Fast lookups; billed per-call by OpenAI on top of tokens (see §5) |
| `MCP(url, native=True)` | `pydantic_ai.capabilities` (Core) | Uniform tool access; native flag skips a local round trip where the provider supports it |
| `CodeMode` | `pydantic-ai-harness` | Wraps every tool into one `run_code` tool so the model writes Python to orchestrate several calls in one round trip instead of one model turn per tool call — the single biggest token-saver in this plan for anything Builder does |
| `SkillsCapability` | `pydantic-ai-skills` (community, `agentskills.io`-compliant) | Progressive-disclosure capability packages, filesystem or programmatic |
| Filesystem MCP | `@modelcontextprotocol/server-filesystem` | Scoped read/write to an explicit allow-listed project directory — never your home directory |
| Git MCP | `mcp-server-git` | Local repo operations |
| GitHub MCP (hosted) | `https://api.githubcopilot.com/mcp/` | PRs, issues, code search, CI status — no separate token cost beyond normal context tokens |
| Fetch MCP | `@modelcontextprotocol/server-fetch` | Pull and clean up web pages/docs for Research |
| Playwright MCP *(optional)* | Microsoft | Real interactive browsing (clicking, forms, JS-heavy pages) — add only if Fetch/Search genuinely isn't enough |
| `mcp-run-python` *(alternative to CodeMode)* | Pydantic team | Sandboxed Python execution as its own MCP server |

Example multi-server MCP config (`load_mcp_toolsets` reads this directly):

```json
{
  "mcpServers": {
    "filesystem": { "command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "/home/you/personal-agent/workspace"] },
    "git": { "command": "uvx", "args": ["mcp-server-git", "--repository", "/home/you/personal-agent/workspace"] },
    "github": { "command": "npx", "args": ["-y", "@modelcontextprotocol/server-github"], "env": { "GITHUB_PERSONAL_ACCESS_TOKEN": "<token>" } }
  }
}
```

### 4.4 Illustrative skeleton (not the implementation — just making the architecture concrete)

```python
from typing import Literal
from pydantic import BaseModel
from pydantic_ai import Agent, RunContext
from pydantic_ai.usage import UsageLimits
from pydantic_ai_skills import SkillsCapability

class RouteDecision(BaseModel):
    task_type: Literal["RESEARCH", "BUILD", "REVIEW", "MIXED"]
    complexity: Literal["LOW", "MEDIUM", "HIGH"]
    reason: str

orchestrator = Agent(
    "openai:gpt-5.4-nano",
    output_type=RouteDecision,
    instructions=(
        "ROLE: task router. You do not answer tasks yourself.\n"
        "Classify the incoming task and return only the RouteDecision schema. "
        "No prose outside the schema."
    ),
)

builder = Agent(
    "openai:gpt-5.6-terra",
    instructions="You are a careful senior engineer. Make the smallest change that solves the problem.",
    capabilities=[SkillsCapability(directories=["./skills/builder"])],
)

@orchestrator.tool
async def dispatch_to_builder(ctx: RunContext[None], task: str) -> str:
    result = await builder.run(task, usage=ctx.usage)  # child usage rolls into parent total
    return result.output

result = orchestrator.run_sync(
    "Add input validation to the CSV importer",
    usage_limits=UsageLimits(total_tokens_limit=20_000),
)
```

This is the whole pattern: structured routing, `instructions` (scoped to the current agent only — use `system_prompt` instead only if you deliberately want it echoed across a delegated agent's own history), Skills attached as a capability, delegation with usage roll-up, and a hard token ceiling. Everything else in this plan is this pattern repeated with different models and tool sets.

### 4.5 Guardrails

- **Skills only from sources you wrote or explicitly trust.** A skill is instructions *and code* — a malicious one can direct the agent to misuse a legitimate tool. This is the Skills ecosystem's own stated warning, not just mine.
- **Filesystem MCP scoped to one explicit project directory**, never your home directory or `/`.
- **GitHub token scoped to the minimum repo permissions needed.**
- **Human-in-the-loop tool approval** (a real PydanticAI Core feature) gated on: any spend beyond a per-call threshold, any `git push` / PR merge, any destructive filesystem operation.
- **The budget governor is a hard stop, not a suggestion** — paired with `UsageLimits` as a second, framework-enforced backstop in case the governor tool itself is skipped.

### 4.6 Proposed repo layout

```
personal-agent/
├── agents/
│   ├── orchestrator.py
│   ├── research.py
│   ├── builder.py
│   └── critic.py
├── skills/
│   ├── research/web-research/SKILL.md
│   └── builder/{dockerize-service,deploy-vps}/SKILL.md
├── tools/
│   ├── budget_ledger.py
│   └── mcp_config.json
├── evals/datasets/core_tasks.yaml
├── main.py
├── pyproject.toml
└── .env.example
```

### 4.7 What's deliberately *not* here (statelessness)

PydanticAI agents are stateless by default — each `.run()` is isolated unless you pass `message_history` explicitly, and there's no built-in persistence layer. That's a real gap for anything you want to feel like an ongoing assistant rather than one-off calls. v1 handles this with the simplest thing that works: serialize `result.all_messages()` and the budget ledger to a local SQLite file after each run. A richer memory layer is a legitimate Phase 7 idea, not a v1 requirement.

---

## 5. Cost & Token Strategy

### 5.1 Model ladder (OpenAI, standard tier, short context, per 1M tokens — checked against OpenAI's pricing page)

| Model | Input | Cached input | Output | Use for |
|---|---|---|---|---|
| `gpt-5.4-nano` | $0.20 | $0.02 | $1.25 | Orchestrator routing — this is effectively free at the volumes this project needs |
| `gpt-5.4-mini` | $0.75 | $0.075 | $4.50 | Critic; light Research/Skill tasks |
| `gpt-5.6-luna` | $1.00 | $0.10 | $6.00 | Optional middle ground if terra feels like overkill |
| `gpt-5.4` / `gpt-5.6-terra` | $2.50 | $0.25 | $15.00 | Default for Research and Builder — same price, terra is the newer generation |
| `gpt-5.3-codex` | $1.75 | $0.175 | $14.00 | Alternative Builder model if you want a coding-tuned model over general terra |
| `gpt-5.5` / `gpt-5.6-sol` | $5.00 | $0.50 | $30.00 | Escalation only — hard bugs, real architecture decisions |
| `*-pro` variants | $30.00 | — | $180.00 | Not used in this plan — not worth it at this budget |

**Batch API** (50% off both columns, ~24h turnaround, no live interaction) — route anything non-urgent here: nightly research digests, a full-repo review pass, bulk skill drafting.
**Priority tier** (~2x standard) — skip; nothing in this plan is latency-critical enough to justify it.
**Cached input** (~90% off, applies automatically to repeated prefixes like your system prompt + Skill metadata + tool schemas) — the more a session reuses the same prefix, the cheaper every subsequent turn gets. Note the cache window is short (minutes, not hours), so it rewards tight iteration loops, not once-a-day check-ins.
**Local code execution is free.** Run the Builder's code through `CodeMode`'s sandbox or the `mcp-run-python` MCP server (both run on your own machine) instead of OpenAI's hosted code-interpreter container — given your own dev setup, there's no reason to pay OpenAI's per-session container fee for something your machine already does for nothing.
**Web search tool calls are billed separately** from tokens (~$10 per 1,000 calls). For routine lookups, a plain DuckDuckGo tool (PydanticAI ships a `duckduckgo` extra) costs nothing; reserve the paid, higher-quality `WebSearch` capability for Research tasks where result quality actually matters.

### 5.2 Worked example (illustrative — rebuild this with your own numbers once you have real usage data)

- Orchestrator call (~600 in / ~150 out, `nano`): **≈$0.0003** — negligible.
- Specialist call (~4,000 in / ~700 out, `terra`): **≈$0.02**.
- One "unit of work" ≈ orchestrator + 3 specialist round-trips + 1 critic pass ≈ **≈$0.07**.
- $120 ÷ $0.07 ≈ **~1,700 units** under these exact assumptions.

Real sessions have growing context and occasional escalation to the frontier tier, so treat the honest range as **a few hundred to low thousands of completed, substantial tasks** — not a guarantee, but comfortably enough to build and iterate on this for weeks to months if the tiering discipline holds.

---

## 6. Implementation Plan (phased)

- **Phase 0 — Environment.** `uv` project, Python 3.12+, install PydanticAI + Harness + Skills + Evals + Logfire, `.env` with keys, git init.
- **Phase 1 — One deterministic agent.** A single `Agent` with a real `output_type`, `UsageLimits` wired, Logfire instrumented, one smoke-test eval case.
- **Phase 2 — Tools & first Skills.** 2–3 hand-written tools; your first 2–3 real `SKILL.md` folders, built from something you actually do repeatedly — not hypothetical ones.
- **Phase 3 — MCP.** Filesystem + Git locally, GitHub hosted server, Playwright only if you hit a wall Fetch can't clear.
- **Phase 4 — Multi-agent.** Split into Orchestrator/Research/Builder/Critic via delegation; wire usage roll-up and the budget ledger.
- **Phase 5 — Cost governance.** Logfire dashboard, Batch routing for anything non-urgent, a persisted spend ledger you can actually read.
- **Phase 6 — Eval harness.** A `pydantic-evals` dataset built from 15–30 *real* tasks pulled from your own past mini/bigger projects, custom Evaluators, run before you trust any change with real budget.
- **Phase 7 — Optional/stretch.** DBOS durable execution for long-running tasks, Pydantic AI Gateway if you add a second provider, packaging as an installable CLI, open-sourcing the Skills packs if you want the "popularity" goal to have a real vehicle.

---

## 7. Checklist

**Phase 0 — Environment**
- [ ] Install `uv`, scaffold project, Python 3.12+
- [ ] `uv add "pydantic-ai-slim[openai,mcp,fastmcp,logfire]"` *(confirm exact extras against the current package — they move fast)*
- [ ] `uv add pydantic-ai-harness pydantic-ai-skills pydantic-evals`
- [ ] `.env.example` with `OPENAI_API_KEY`, `GITHUB_PERSONAL_ACCESS_TOKEN`
- [ ] Git init, `.gitignore` for `.env` and any local SQLite state

**Phase 1 — Core agent**
- [ ] Define first `output_type` Pydantic model for a real task you do often
- [ ] Single `Agent` on `gpt-5.4-mini`, `instructions=` (not `system_prompt=`)
- [ ] Wire `logfire.configure()` + `logfire.instrument_pydantic_ai()`
- [ ] Set `UsageLimits` on every `run_sync`/`run` call, no exceptions
- [ ] One `pydantic_evals.Case` proving the schema validates on a real input

**Phase 2 — Tools & Skills**
- [ ] Write 2–3 `@agent.tool` functions for your most repeated small tasks
- [ ] Draft first `SKILL.md` (frontmatter + instructions) for one real recurring workflow
- [ ] Wire `SkillsCapability(directories=[...])` into the relevant agent
- [ ] Confirm progressive disclosure actually happens (check Logfire trace: metadata-only until `load_skill` fires)

**Phase 3 — MCP**
- [ ] Filesystem MCP scoped to one explicit workspace directory
- [ ] Git MCP against that same workspace
- [ ] GitHub hosted MCP server, token scoped to minimum permissions
- [ ] *(optional)* Playwright MCP if Fetch/Search proves insufficient

**Phase 4 — Multi-agent**
- [ ] Orchestrator with `RouteDecision`-style structured output
- [ ] Research and Builder agents, each with their own `capabilities=[...]`
- [ ] Delegation tool functions passing `usage=ctx.usage`
- [ ] Critic agent with an explicit scoring rubric as its `output_type`
- [ ] Budget ledger dependency injected via `deps_type`, checked before every dispatch above the cheap tier

**Phase 5 — Cost governance**
- [ ] Logfire dashboard showing cost per run
- [ ] Batch-routed path for anything non-interactive
- [ ] Local, human-readable spend ledger (even a flat file is fine)
- [ ] Hard stop wired when remaining budget crosses an agreed threshold (e.g., last $10)

**Phase 6 — Evals**
- [ ] Dataset of 15–30 real cases from your own past projects
- [ ] At least one custom `Evaluator` beyond string/structural matching
- [ ] A one-command local script that runs the eval set and prints a report
- [ ] Re-run the eval set after any prompt/tool change before trusting it with real tasks

**Phase 7 — Optional**
- [ ] DBOS-wrapped agent for any task expected to run long/unattended
- [ ] Gateway evaluation if a second model provider gets added
- [ ] Packaged CLI entry point
- [ ] Decide if/what gets open-sourced

---

## 8. Goal Evaluation

Mapping what you told me you want against what this architecture actually delivers — including the honest gaps, so the review isn't just me agreeing with everything.

| Your goal | What this gives you | The honest gap — still on you |
|---|---|---|
| Automate yourself | Orchestrator + Skills absorb the repeatable parts of your workflow once they're written down as Skills | Only compounds if you route real recurring tasks through it instead of falling back to raw chat out of habit — budget the first week or two for "teaching" it |
| Increase productivity and smartness | Tiered models mean routine work doesn't wait on or pay for a frontier model; the Critic can be told to show its reasoning, not just its verdict | Faster isn't the same as smarter — if you want the second, read the Critic's reasoning, not just the final diff |
| Explore and discover unique ideas | Research agent + a scoring skill turns idea generation into something you can actually compare, not just a pile of chat transcripts | Ideas are cheap to generate and expensive to execute — the bottleneck is the Builder agent and your own follow-through, not idea supply |
| Build complex projects into reality | Builder agent with real filesystem/git/code-execution access is the actual mechanism — this is where budget should concentrate | "Complex" doesn't mean "unsupervised" — expect to stay in the loop for architecture calls |
| Industrial, economic benefit | A tool that reliably saves you measurable hours per week has real, if indirect, economic value | $120 of inference doesn't create value by existing — pick one concrete output early rather than letting this stay a generic assistant forever |
| Business and popularity | A genuinely well-documented, novel reference build is a legitimate way developers get visibility | Nothing here markets itself — visibility is a writing/publishing task, not an engineering one, and it's outside what an API budget buys |
| "What 1% of people do" | Most usage is one-off chat. Routing logic, progressive-disclosure Skills, an eval harness, and a spend ledger before the first real feature — that discipline is what's actually rare | Easy for one afternoon; the rare part is still doing it in month three. Phase 6 is what keeps that honest |

---

## 9. Open Questions (for your review pass)

- Confirm the budget figure — ~$120, or something else?
- CLI-only, or do you want this reachable remotely (phone/browser) later?
- Which 2–3 of your own past projects should become the first Skills? They only pay off when built from something you actually repeat.
- Local sandboxed execution (free) vs. OpenAI's hosted code interpreter (per-session fee) for the Builder agent — I defaulted to local given your setup; flag if you'd rather have OpenAI manage the sandbox.
- Any must-have MCP servers beyond Filesystem/Git/GitHub/Fetch?

---

## 10. Next Steps

You review this end to end, redline whatever's wrong, and send it back with feedback. Nothing in §4–§7 gets implemented until that pass is done.

---

### Sources checked while writing this

- PydanticAI docs — https://ai.pydantic.dev/
- `pydantic-ai-harness` — https://github.com/pydantic/pydantic-ai-harness
- `pydantic-ai-skills` — https://dougtrajano.github.io/pydantic-ai-skills/
- Agent Skills open standard — https://agentskills.io
- OpenAI API pricing — https://developers.openai.com/api/docs/pricing
- Model Context Protocol servers — https://github.com/modelcontextprotocol/servers
- GitHub's official MCP server — https://github.com/github/github-mcp-server
