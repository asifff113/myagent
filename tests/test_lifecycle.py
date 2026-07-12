"""Phase 5-6 checks: full request lifecycle on TestModel — no keys, no network."""

import pytest
from pydantic_ai.models.test import TestModel

from core.config import load_settings
from core.schemas import CreativeOutput, CriticVerdict, ResearchBrief
from main import handle
from tools.budget_ledger import Ledger

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture()
def settings():
    return load_settings()


@pytest.fixture()
def ledger(settings, tmp_path):
    return Ledger(budget=settings.budget, settings=settings, db_path=tmp_path / "ledger.sqlite3")


def route_model(task_type="RESEARCH", complexity="LOW"):
    return TestModel(
        call_tools=[],
        custom_output_args={"task_type": task_type, "complexity": complexity, "reason": "test"},
    )


def research_model():
    return TestModel(
        call_tools=[],
        custom_output_args={
            "summary": "s", "key_findings": ["f"], "sources": ["https://x"], "confidence": "HIGH",
        },
    )


def critic_model(verdict="PASS", score=90, must_fix=()):
    return TestModel(
        call_tools=[],
        custom_output_args={
            "verdict": verdict, "score": score, "issues": list(must_fix), "must_fix": list(must_fix),
        },
    )


async def test_full_pass_lifecycle(settings, ledger):
    report = await handle(
        "What does gpt-5.4 cost?",
        settings,
        ledger,
        models={"orchestrator": route_model(), "research": research_model(), "critic": critic_model()},
    )
    assert report.stopped is None
    assert isinstance(report.output, ResearchBrief)
    assert report.verdict is not None and report.verdict.verdict == "PASS"
    # every hop must be in the ledger: orchestrator, research, critic
    with ledger._conn() as conn:
        agents = [r[0] for r in conn.execute("SELECT agent FROM calls").fetchall()]
    assert agents == ["orchestrator", "research", "critic"]


async def test_high_complexity_stops_without_approval(settings, ledger):
    report = await handle(
        "Rearchitect everything",
        settings,
        ledger,
        models={"orchestrator": route_model(task_type="BUILD", complexity="HIGH")},
    )
    assert report.stopped is not None
    assert report.output is None


async def test_high_complexity_proceeds_with_approval(settings, ledger):
    report = await handle(
        "Big research task",
        settings,
        ledger,
        models={
            "orchestrator": route_model(complexity="HIGH"),
            "research": research_model(),
            "critic": critic_model(),
        },
        approve=lambda reason: True,
    )
    assert report.stopped is None
    assert isinstance(report.output, ResearchBrief)


async def test_critic_fail_stops(settings, ledger):
    report = await handle(
        "task",
        settings,
        ledger,
        models={
            "orchestrator": route_model(),
            "research": research_model(),
            "critic": critic_model(verdict="FAIL", score=10, must_fix=["wrong approach"]),
        },
    )
    assert report.stopped is not None and "FAIL" in report.stopped
    assert report.verdict.verdict == "FAIL"


async def test_double_revise_stops(settings, ledger):
    report = await handle(
        "task",
        settings,
        ledger,
        models={
            "orchestrator": route_model(),
            "research": research_model(),
            "critic": critic_model(verdict="REVISE", score=50, must_fix=["be specific"]),
        },
    )
    assert report.stopped is not None and "REVISE" in report.stopped
    # revision pass ran: research appears twice, critic twice
    with ledger._conn() as conn:
        agents = [r[0] for r in conn.execute("SELECT agent FROM calls").fetchall()]
    assert agents.count("research") == 2
    assert agents.count("critic") == 2


async def test_creative_route_uses_creative_agent(settings, ledger):
    idea = {"title": "t", "description": "d", "novelty_score": 8, "feasibility_score": 3, "est_effort": "WEEKS"}
    report = await handle(
        "give me unusual ideas",
        settings,
        ledger,
        models={
            "orchestrator": route_model(task_type="CREATIVE"),
            "creative": TestModel(
                call_tools=[],
                custom_output_args={"ideas": [idea], "recommended": "t", "rationale": "r"},
            ),
            "critic": critic_model(),
        },
    )
    assert isinstance(report.output, CreativeOutput)


async def test_builder_agent_constructs_with_testmodel(settings):
    # Builder pulls in FileSystem/Shell/CodeMode — proving construction +
    # a run works offline is the Phase 5 wiring check.
    from agents.builder import build_builder_agent

    tm = TestModel(
        call_tools=[],
        custom_output_args={
            "summary": "s", "files_changed": [], "tests_run": False,
            "tests_passed": None, "follow_ups": [],
        },
    )
    agent = build_builder_agent(settings, model=tm)
    result = await agent.run("create a hello.py in the workspace")
    tool_names = [t.name for t in tm.last_model_request_parameters.function_tools]
    assert any("run_code" in n for n in tool_names), f"CodeMode missing: {tool_names}"
