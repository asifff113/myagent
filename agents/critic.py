"""Critic — scores specialist output against a rubric. No tools, pure judgment."""

from __future__ import annotations

from pydantic_ai import Agent
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings

from core.config import Settings
from core.model_registry import resolve_tier
from core.schemas import CriticVerdict


def build_critic_agent(settings: Settings, model: Model | str | None = None) -> Agent[None, CriticVerdict]:
    return Agent(
        model if model is not None else resolve_tier("mini", settings),
        output_type=CriticVerdict,
        model_settings=ModelSettings(temperature=0.0),
        instructions=settings.prompt_for("critic"),
    )
