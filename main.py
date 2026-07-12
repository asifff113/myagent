"""CLI entry point — one full request lifecycle:

    task -> Orchestrator (route + budget gate) -> specialist -> Critic
         -> PASS returns, REVISE loops once, FAIL stops for you.

Every hop shares one RunUsage so the whole request sits under a single hard
token ceiling, and every hop is priced into the SQLite ledger.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Callable

from pydantic_ai.models import Model
from pydantic_ai.usage import RunUsage, UsageLimits

from agents.builder import build_builder_agent
from agents.critic import build_critic_agent
from agents.orchestrator import ROUTING_LIMITS, OrchestratorDeps, build_orchestrator
from agents.research import build_creative_agent, build_research_agent
from core.config import Settings, load_settings
from core.schemas import CriticVerdict, RouteDecision
from tools.budget_ledger import Ledger

logger = logging.getLogger(__name__)

SPECIALIST_BUILDERS = {
    "RESEARCH": build_research_agent,
    "CREATIVE": build_creative_agent,
    "BUILD": build_builder_agent,
    # REVIEW and MIXED fall back to research in v1 (see handle()).
}

# Rough per-request estimate used only for the budget gate; the ledger records
# the real cost afterwards.
ESTIMATED_REQUEST_COST_USD = 0.10


@dataclass
class RunReport:
    route: RouteDecision
    output: object | None
    verdict: CriticVerdict | None
    cost_usd: float
    stopped: str | None = None  # human-readable reason when the run halted early


def _decline(reason: str) -> bool:
    """Default approval callback: never proceed without a human."""
    return False


async def handle(
    task: str,
    settings: Settings,
    ledger: Ledger,
    *,
    models: dict[str, Model | str] | None = None,
    approve: Callable[[str], bool] = _decline,
) -> RunReport:
    models = models or {}
    usage = RunUsage()
    limits = UsageLimits(total_tokens_limit=settings.budget.request_token_limit)
    total_cost = 0.0
    prev_tokens = [0, 0]  # input, output — usage is cumulative across the request

    def record(agent_name: str, tier: str) -> None:
        nonlocal total_cost
        spec = settings.tiers[tier].model
        delta_in = (usage.input_tokens or 0) - prev_tokens[0]
        delta_out = (usage.output_tokens or 0) - prev_tokens[1]
        prev_tokens[0], prev_tokens[1] = usage.input_tokens or 0, usage.output_tokens or 0
        cost = ledger.cost_of(spec, delta_in, delta_out)
        ledger.record(agent_name, spec, delta_in, delta_out, cost)
        total_cost += cost

    # 1. Route
    orchestrator = build_orchestrator(settings, model=models.get("orchestrator"))
    route_result = await orchestrator.run(
        task, deps=OrchestratorDeps(ledger=ledger), usage=usage, usage_limits=ROUTING_LIMITS
    )
    route = route_result.output
    record("orchestrator", "nano")
    logger.info("[router] %s / %s — %s", route.task_type, route.complexity, route.reason)

    # 2. Budget gate — HIGH complexity or low remaining budget stops for a human
    high_stakes = route.complexity == "HIGH"
    if not ledger.gate(ESTIMATED_REQUEST_COST_USD, high_stakes=high_stakes):
        reason = (
            f"{'HIGH-complexity task' if high_stakes else 'budget guard'}: "
            f"${ledger.remaining():.2f} remaining — needs your approval"
        )
        if not approve(reason):
            return RunReport(route=route, output=None, verdict=None, cost_usd=total_cost, stopped=reason)

    # 3. Specialist (REVIEW/MIXED fall back to research in v1)
    kind = route.task_type if route.task_type in SPECIALIST_BUILDERS else "RESEARCH"
    specialist = SPECIALIST_BUILDERS[kind](settings, model=models.get(kind.lower()))

    result = await specialist.run(task, usage=usage, usage_limits=limits)
    record(kind.lower(), "mid")

    # 4. Critic — REVISE loops once, FAIL or second REVISE stops for you
    critic = build_critic_agent(settings, model=models.get("critic"))
    verdict: CriticVerdict | None = None
    for attempt in range(2):
        critic_result = await critic.run(
            f"ORIGINAL REQUEST:\n{task}\n\nOUTPUT TO REVIEW:\n{result.output}",
            usage=usage,
            usage_limits=limits,
        )
        verdict = critic_result.output
        record("critic", "mini")
        logger.info("[critic] %s (%s/100)", verdict.verdict, verdict.score)

        if verdict.verdict == "PASS":
            break
        if verdict.verdict == "FAIL":
            return RunReport(
                route=route, output=result.output, verdict=verdict, cost_usd=total_cost,
                stopped="Critic FAILed this output — needs your eyes, not another auto-retry.",
            )
        if attempt == 1:  # second REVISE — stop instead of looping forever
            return RunReport(
                route=route, output=result.output, verdict=verdict, cost_usd=total_cost,
                stopped="Two REVISE verdicts in a row — stopping for human review.",
            )
        # one automatic revision pass
        result = await specialist.run(
            f"{task}\n\nA reviewer flagged these issues — fix them:\n"
            + "\n".join(f"- {issue}" for issue in verdict.must_fix or verdict.issues),
            usage=usage,
            usage_limits=limits,
        )
        record(kind.lower(), "mid")

    return RunReport(route=route, output=result.output, verdict=verdict, cost_usd=total_cost)


def _cli_approve(reason: str) -> bool:
    return input(f"[checkpoint] {reason}. Proceed? [y/N] ").strip().lower() == "y"


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    try:
        import logfire

        logfire.configure(send_to_logfire="if-token-present")
        logfire.instrument_pydantic_ai()
    except Exception:  # observability must never block a run
        logger.warning("Logfire not configured — running without tracing")

    settings = load_settings()

    from core.model_registry import available_providers

    providers = available_providers(settings)
    if not any(providers.values()):
        print("No provider API keys found — copy .env.example to .env and add at least one key.")
        print(f"Configured providers: {', '.join(sorted(providers))}")
        return

    ledger = Ledger(budget=settings.budget, settings=settings)
    print(f"Budget remaining: ${ledger.remaining():.2f}")
    print(f"Providers with keys: {', '.join(sorted(p for p, ok in providers.items() if ok))}")

    task = input("Task: ").strip()
    if not task:
        return

    report = asyncio.run(handle(task, settings, ledger, approve=_cli_approve))

    print()
    if report.stopped:
        print(f"[stopped] {report.stopped}")
    if report.output is not None:
        print(report.output)
    if report.verdict is not None:
        print(f"\n[critic] {report.verdict.verdict} ({report.verdict.score}/100)")
    print(f"[cost] ${report.cost_usd:.4f} this run — ${ledger.remaining():.2f} remaining")


if __name__ == "__main__":
    main()
