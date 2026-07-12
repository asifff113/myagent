"""Orchestrator — classifies every task and gates on budget. Never answers."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic_ai import Agent, RunContext
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import UsageLimits

from pydantic_ai.models import Model

from core.config import Settings
from core.model_registry import resolve_tier
from core.schemas import RouteDecision
from tools.budget_ledger import Ledger

# Routing must stay tiny: nano model, hard token ceiling, few tool calls.
ROUTING_LIMITS = UsageLimits(total_tokens_limit=5_000, tool_calls_limit=2)


@dataclass
class OrchestratorDeps:
    ledger: Ledger


def build_orchestrator(settings: Settings, model: Model | str | None = None) -> Agent[OrchestratorDeps, RouteDecision]:
    agent = Agent(
        model if model is not None else resolve_tier("nano", settings),
        deps_type=OrchestratorDeps,
        output_type=RouteDecision,
        model_settings=ModelSettings(temperature=0.1),
        instructions=settings.prompt_for("orchestrator"),
    )

    @agent.tool
    async def check_budget(ctx: RunContext[OrchestratorDeps]) -> str:
        """Report remaining budget in USD. Call before returning HIGH complexity."""
        return f"${ctx.deps.ledger.remaining():.2f} remaining"

    return agent
