"""One-command routing eval: python evals/run.py

Runs every case in datasets/core_tasks.yaml through the real Orchestrator
(nano tier — costs fractions of a cent for the whole set) and reports
task_type / complexity accuracy. Requires a provider key in .env.

Run this before trusting any prompt or schema change with real budget.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml
from pydantic_evals import Case, Dataset
from pydantic_evals.evaluators import Evaluator, EvaluatorContext

from agents.orchestrator import ROUTING_LIMITS, OrchestratorDeps, build_orchestrator
from core.config import load_settings
from core.schemas import RouteDecision
from tools.budget_ledger import Ledger

DATASET_PATH = Path(__file__).parent / "datasets" / "core_tasks.yaml"


class RouteMatches(Evaluator[str, RouteDecision, dict]):
    """Scores task_type (must match) and complexity (should match)."""

    def evaluate(self, ctx: EvaluatorContext[str, RouteDecision, dict]) -> dict[str, bool]:
        expected = ctx.expected_output or {}
        return {
            "task_type": ctx.output.task_type == expected.get("task_type"),
            "complexity": ctx.output.complexity == expected.get("complexity"),
        }


def load_dataset() -> Dataset:
    raw = yaml.safe_load(DATASET_PATH.read_text(encoding="utf-8"))
    cases = [
        Case(name=c["name"], inputs=c["inputs"], expected_output=c["expected_output"])
        for c in raw["cases"]
    ]
    return Dataset(name="core_tasks", cases=cases, evaluators=[RouteMatches()])


def main() -> int:
    settings = load_settings()
    ledger = Ledger(budget=settings.budget, settings=settings)
    orchestrator = build_orchestrator(settings)
    deps = OrchestratorDeps(ledger=ledger)

    async def route(task: str) -> RouteDecision:
        result = await orchestrator.run(task, deps=deps, usage_limits=ROUTING_LIMITS)
        ledger.record_usage("orchestrator-eval", settings.tiers["nano"].model, result.usage)
        return result.output

    report = load_dataset().evaluate_sync(route)
    report.print(include_input=True, include_output=True)

    failures = [
        case.name
        for case in report.cases
        if not all(a.value for a in case.assertions.values())
    ]
    if failures:
        print(f"\nFAILED routing cases: {failures}")
        return 1
    print("\nAll routing cases passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
