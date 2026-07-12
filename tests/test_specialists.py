"""Phase 4-6 checks: specialist agents build and produce their schemas via TestModel."""

import pytest
from pydantic_ai.models.test import TestModel

from agents.research import build_creative_agent, build_research_agent
from core.config import load_settings
from core.schemas import CreativeOutput, ResearchBrief

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture()
def settings():
    return load_settings()


async def test_research_agent_returns_brief(settings):
    agent = build_research_agent(
        settings,
        model=TestModel(
            custom_output_args={
                "summary": "s",
                "key_findings": ["f1"],
                "sources": ["https://example.com"],
                "confidence": "MEDIUM",
            },
            # Don't auto-call tools: TestModel invents string args, and
            # load_skill would fail on a made-up skill name.
            call_tools=[],
        ),
    )
    result = await agent.run("What does gpt-5.4 cost?")
    assert isinstance(result.output, ResearchBrief)
    assert result.output.sources


async def test_research_agent_exposes_skill_tools(settings):
    tm = TestModel(call_tools=[], custom_output_args={
        "summary": "s", "key_findings": [], "sources": [], "confidence": "LOW"})
    agent = build_research_agent(settings, model=tm)
    await agent.run("anything")
    tool_names = [t.name for t in tm.last_model_request_parameters.function_tools]
    # progressive disclosure entry points from pydantic-ai-skills
    assert any("skill" in name for name in tool_names), f"no skill tools in {tool_names}"
    # local web search fallback must be present when native isn't supported
    assert any("search" in name for name in tool_names), f"no search tool in {tool_names}"


async def test_creative_agent_returns_structured_ideas(settings):
    idea = {
        "title": "t",
        "description": "d",
        "novelty_score": 7,
        "feasibility_score": 4,
        "est_effort": "DAYS",
    }
    agent = build_creative_agent(
        settings,
        model=TestModel(
            custom_output_args={"ideas": [idea], "recommended": "t", "rationale": "r"},
            call_tools=[],
        ),
    )
    result = await agent.run("Weekend project ideas with a Raspberry Pi")
    assert isinstance(result.output, CreativeOutput)
    assert result.output.ideas[0].novelty_score == 7
