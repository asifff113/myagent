"""Phase 7 checks: the token-optimization mechanics actually engage.

1. Progressive disclosure — skill *metadata* (name + one-line description) is
   visible to the model up front, but the full SKILL.md body costs tokens only
   after load_skill fires.
2. Prompt stability — instructions come verbatim from prompts.toml, so provider
   prompt-caching gets a stable prefix.
"""

import pytest
from pydantic_ai.messages import ModelRequest
from pydantic_ai.models.test import TestModel

from agents.research import build_research_agent
from core.config import load_settings

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture()
def settings():
    return load_settings()


def _request_instructions(messages) -> str:
    parts = []
    for m in messages:
        if isinstance(m, ModelRequest) and m.instructions:
            parts.append(m.instructions)
    return "\n".join(parts)


async def test_skill_metadata_visible_but_body_not_loaded(settings):
    tm = TestModel(call_tools=[], custom_output_args={
        "summary": "s", "key_findings": [], "sources": [], "confidence": "LOW"})
    agent = build_research_agent(settings, model=tm)
    result = await agent.run("anything")
    instructions = _request_instructions(result.all_messages())

    # metadata: the skill is discoverable by name
    assert "web-research" in instructions, "skill metadata missing from instructions"
    # progressive disclosure: the SKILL.md body must NOT be in context yet
    assert "Search narrow before broad" not in instructions, (
        "full SKILL.md body leaked into instructions — progressive disclosure broken"
    )


async def test_agent_instructions_match_prompts_toml_verbatim(settings):
    tm = TestModel(call_tools=[], custom_output_args={
        "summary": "s", "key_findings": [], "sources": [], "confidence": "LOW"})
    agent = build_research_agent(settings, model=tm)
    result = await agent.run("anything")
    instructions = _request_instructions(result.all_messages())
    # stable, verbatim prefix -> provider prompt-cache hits
    assert settings.prompt_for("research") in instructions
