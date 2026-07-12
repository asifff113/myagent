"""Phase 1 checks: every schema validates a realistic example dict."""

import pytest
from pydantic import ValidationError

from core.schemas import (
    BuildResult,
    CreativeOutput,
    CriticVerdict,
    IdeaCard,
    ResearchBrief,
    RouteDecision,
)


def test_route_decision():
    d = RouteDecision(task_type="BUILD", complexity="MEDIUM", reason="code change requested")
    assert d.task_type == "BUILD"
    with pytest.raises(ValidationError):
        RouteDecision(task_type="DANCE", complexity="LOW", reason="x")


def test_research_brief():
    b = ResearchBrief(
        summary="s",
        key_findings=["gpt-5.4 costs $2.50/1M input"],
        sources=["https://developers.openai.com/api/docs/pricing"],
        confidence="HIGH",
    )
    assert b.confidence == "HIGH"


def test_idea_card_score_bounds():
    IdeaCard(title="t", description="d", novelty_score=10, feasibility_score=1, est_effort="DAYS")
    with pytest.raises(ValidationError):
        IdeaCard(title="t", description="d", novelty_score=11, feasibility_score=1, est_effort="DAYS")


def test_creative_output():
    card = IdeaCard(title="t", description="d", novelty_score=5, feasibility_score=5, est_effort="HOURS")
    out = CreativeOutput(ideas=[card], recommended="t", rationale="only option")
    assert out.recommended == "t"


def test_build_result_allows_unknown_test_state():
    r = BuildResult(summary="s", files_changed=[], tests_run=False, tests_passed=None, follow_ups=[])
    assert r.tests_passed is None


def test_critic_verdict_score_bounds():
    CriticVerdict(verdict="PASS", score=100, issues=[], must_fix=[])
    with pytest.raises(ValidationError):
        CriticVerdict(verdict="PASS", score=101, issues=[], must_fix=[])
