"""Every structured contract in the system.

Nothing crosses an agent boundary that isn't one of these models — this is
what "deterministic" means mechanically here.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

TaskType = Literal["RESEARCH", "BUILD", "REVIEW", "CREATIVE", "MIXED"]
Complexity = Literal["LOW", "MEDIUM", "HIGH"]


class RouteDecision(BaseModel):
    task_type: TaskType
    complexity: Complexity
    reason: str


class ResearchBrief(BaseModel):
    summary: str
    key_findings: list[str]
    sources: list[str]
    confidence: Literal["LOW", "MEDIUM", "HIGH"]


class IdeaCard(BaseModel):
    title: str
    description: str
    novelty_score: int = Field(ge=1, le=10)
    feasibility_score: int = Field(ge=1, le=10)
    est_effort: Literal["HOURS", "DAYS", "WEEKS"]


class CreativeOutput(BaseModel):
    ideas: list[IdeaCard]
    recommended: str  # title of the recommended idea
    rationale: str


class BuildResult(BaseModel):
    summary: str
    files_changed: list[str]
    tests_run: bool
    tests_passed: bool | None
    follow_ups: list[str]


class CriticVerdict(BaseModel):
    verdict: Literal["PASS", "REVISE", "FAIL"]
    score: int = Field(ge=0, le=100)
    issues: list[str]
    must_fix: list[str]
