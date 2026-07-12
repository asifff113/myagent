"""Customization guardrails — pure functions, no Streamlit imports.

Policy (docs/ARCHITECTURE.md §4): the user can change almost anything, but the
UI never silently lets a change degrade performance or cost.

- BLOCK: breaks the system — save is refused.
- WARN:  allowed, but visibly costed — the user decides with eyes open.
- HINT:  suggestion — informational only.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from typing import Literal

Level = Literal["block", "warn", "hint"]

REQUIRED_TIERS = ("nano", "mini", "mid", "frontier")
REQUIRED_PROMPTS = ("orchestrator", "research", "creative", "builder", "critic")

# models whose per-token price makes them wasteful on cheap-tier duties
_EXPENSIVE_MARKERS = ("gpt-5.5", "gpt-5.6-sol", "opus", "sol", "-pro")

MAX_HEALTHY_PROMPT_CHARS = 600
MAX_HEALTHY_REQUEST_TOKENS = 150_000
MIN_HEALTHY_FLOOR_USD = 2.0

_FORMAT_WORDS = ("json", "schema", "format your", "output format", "respond with a list")


@dataclass(frozen=True)
class Finding:
    level: Level
    message: str


def _blocks(findings: list[Finding]) -> bool:
    return any(f.level == "block" for f in findings)


# ---------------------------------------------------------------------------
# models.toml
# ---------------------------------------------------------------------------

def check_models_toml(raw_text: str) -> list[Finding]:
    findings: list[Finding] = []
    try:
        data = tomllib.loads(raw_text)
    except tomllib.TOMLDecodeError as e:
        return [Finding("block", f"Invalid TOML — not saved: {e}")]

    budget = data.get("budget", {})
    tiers = data.get("tiers", {})
    providers = data.get("providers", {})
    pricing = data.get("pricing", {})

    # --- BLOCK: structural breakage -----------------------------------------
    for tier in REQUIRED_TIERS:
        if tier not in tiers:
            findings.append(Finding("block", f"Tier [tiers.{tier}] is missing — agents reference it by name."))
        elif ":" not in str(tiers[tier].get("model", "")):
            findings.append(Finding(
                "block", f"[tiers.{tier}] model must be a 'provider:model' spec, got {tiers[tier].get('model')!r}."
            ))

    total = float(budget.get("total_usd", 0) or 0)
    floor = float(budget.get("floor_usd", 0) or 0)
    if floor >= total > 0:
        findings.append(Finding("block", f"Budget floor (${floor}) must be below the total budget (${total})."))
    if total <= 0:
        findings.append(Finding("block", "budget.total_usd must be a positive number."))

    if _blocks(findings):
        return findings

    # --- WARN: legal but performance/cost-degrading --------------------------
    for tier in ("nano", "mini"):
        model = str(tiers[tier]["model"])
        if any(m in model.lower() for m in _EXPENSIVE_MARKERS):
            findings.append(Finding(
                "warn",
                f"[tiers.{tier}] uses an expensive model ({model}). The {tier} tier runs on EVERY request — "
                "this multiplies the cost of the whole system for little routing/scoring gain.",
            ))

    req_limit = int(budget.get("request_token_limit", 0) or 0)
    if req_limit > MAX_HEALTHY_REQUEST_TOKENS:
        findings.append(Finding(
            "warn",
            f"request_token_limit={req_limit:,} is very high — one runaway request could cost several dollars "
            "before the ledger floor kicks in.",
        ))

    if 0 < floor < MIN_HEALTHY_FLOOR_USD:
        findings.append(Finding(
            "warn",
            f"Budget floor ${floor:.2f} leaves little headroom to stop overspend — ${MIN_HEALTHY_FLOOR_USD:.0f}+ recommended.",
        ))

    ws_root = str(data.get("workspace", {}).get("root", "workspace"))
    from pathlib import Path

    ws = Path(ws_root).expanduser()
    if ws.is_absolute():
        if str(ws) == ws.anchor:
            findings.append(Finding(
                "warn",
                f"Workspace root is a drive root ({ws}) — the coding agent gets read/write/shell "
                "access to the ENTIRE drive. Point it at a projects folder instead.",
            ))
        elif ws == Path.home():
            findings.append(Finding(
                "warn",
                "Workspace root is your home directory — the coding agent can touch everything you own "
                "(documents, credentials, browser profiles). Use a dedicated projects folder.",
            ))
        else:
            findings.append(Finding(
                "hint",
                f"Workspace root points outside the repo ({ws}) — everything under it is editable and "
                "shell-reachable by the coding agent.",
            ))

    if data.get("search", {}).get("mode") == "native":
        findings.append(Finding(
            "warn",
            "Native web search is billed per call by the provider (roughly $10+/1k calls). "
            "Local mode is free — switch back if research volume grows.",
        ))

    # --- HINT: suggestions ----------------------------------------------------
    for tier in REQUIRED_TIERS:
        if not tiers[tier].get("fallbacks"):
            findings.append(Finding(
                "hint", f"[tiers.{tier}] has no fallbacks — a provider outage stops this tier entirely."
            ))

    keyed = [
        name for name, p in providers.items()
        if (p.get("env_key") and os.environ.get(str(p["env_key"]))) or (not p.get("env_key") and p.get("base_url"))
    ]
    if len(keyed) == 1:
        findings.append(Finding(
            "hint", f"Only one provider has a key ({keyed[0]}) — fallback chains can't activate without a second."
        ))

    for tier in REQUIRED_TIERS:
        bare = str(tiers[tier]["model"]).split(":", 1)[-1].rsplit("/", 1)[-1]
        if bare not in pricing:
            findings.append(Finding(
                "hint",
                f"No [pricing.\"{bare}\"] entry — if genai-prices doesn't know this model, "
                "the ledger will record $0 for its calls.",
            ))

    return findings


# ---------------------------------------------------------------------------
# prompts.toml
# ---------------------------------------------------------------------------

def check_prompts_toml(raw_text: str) -> list[Finding]:
    findings: list[Finding] = []
    try:
        data = tomllib.loads(raw_text)
    except tomllib.TOMLDecodeError as e:
        return [Finding("block", f"Invalid TOML — not saved: {e}")]

    for agent in REQUIRED_PROMPTS:
        entry = data.get(agent, {})
        prompt = str(entry.get("prompt", "")).strip()
        if not prompt:
            findings.append(Finding("block", f"[{agent}] prompt is missing or empty — the agent cannot start."))
            continue

        if len(prompt) > MAX_HEALTHY_PROMPT_CHARS:
            findings.append(Finding(
                "warn",
                f"[{agent}] prompt is {len(prompt)} chars (~{len(prompt) // 4} tokens). Long prompts are paid on "
                "EVERY call and dilute instruction-following — keep behavioral rules only.",
            ))

        lower = prompt.lower()
        if any(w in lower for w in _FORMAT_WORDS):
            findings.append(Finding(
                "hint",
                f"[{agent}] prompt mentions output format — Pydantic schemas already enforce structure, "
                "so format instructions are wasted tokens.",
            ))

    if "orchestrator" in data:
        p = str(data["orchestrator"].get("prompt", "")).upper()
        missing = [t for t in ("RESEARCH", "CREATIVE", "BUILD", "REVIEW", "MIXED") if t not in p]
        if missing:
            findings.append(Finding(
                "warn",
                f"Orchestrator prompt no longer describes task type(s) {missing} — routing accuracy will drop. "
                "Re-run the evals page after saving.",
            ))

    return findings


# ---------------------------------------------------------------------------
# model settings (temperatures live in code; checked for the settings page)
# ---------------------------------------------------------------------------

def check_temperature(agent: str, temperature: float) -> list[Finding]:
    if agent in ("orchestrator", "builder", "critic") and temperature >= 0.5:
        return [Finding(
            "warn",
            f"{agent} at temperature {temperature} — routing, code changes, and scoring should be "
            "repeatable (≤0.2). High temperature here degrades consistency, not creativity.",
        )]
    if agent == "creative" and temperature < 0.5:
        return [Finding(
            "hint",
            f"creative at temperature {temperature} will produce safe, similar ideas — 0.8–1.0 recommended.",
        )]
    return []


def has_blockers(findings: list[Finding]) -> bool:
    return _blocks(findings)
