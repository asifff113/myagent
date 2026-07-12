"""Phase 3 checks: orchestrator wiring via TestModel — zero API calls, no keys."""

import pytest
from pydantic_ai.models.test import TestModel
from pydantic_ai.usage import UsageLimitExceeded, UsageLimits

from agents.orchestrator import ROUTING_LIMITS, OrchestratorDeps, build_orchestrator
from core.config import load_settings
from core.schemas import RouteDecision
from tools.budget_ledger import Ledger

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture()
def settings():
    return load_settings()


@pytest.fixture()
def deps(settings, tmp_path):
    return OrchestratorDeps(
        ledger=Ledger(budget=settings.budget, settings=settings, db_path=tmp_path / "ledger.sqlite3")
    )


def routing_model(**kwargs) -> TestModel:
    args = {"task_type": "BUILD", "complexity": "LOW", "reason": "code"} | kwargs
    return TestModel(custom_output_args=args)


async def test_returns_route_decision(settings, deps):
    agent = build_orchestrator(settings, model=routing_model())
    result = await agent.run("Add retry logic to the HTTP client", deps=deps, usage_limits=ROUTING_LIMITS)
    assert isinstance(result.output, RouteDecision)
    assert result.output.task_type == "BUILD"


async def test_budget_tool_is_wired(settings, deps):
    # TestModel calls every tool once before responding — proves check_budget
    # executes against the real ledger without erroring.
    agent = build_orchestrator(settings, model=routing_model(task_type="RESEARCH"))
    result = await agent.run("What does gpt-5.4 cost?", deps=deps, usage_limits=ROUTING_LIMITS)
    assert isinstance(result.output, RouteDecision)


async def test_usage_limits_enforced(settings, deps):
    agent = build_orchestrator(settings, model=routing_model())
    with pytest.raises(UsageLimitExceeded):
        await agent.run("task", deps=deps, usage_limits=UsageLimits(request_limit=0))


def test_instructions_come_from_prompts_toml(settings):
    assert "task router" in settings.prompt_for("orchestrator")
