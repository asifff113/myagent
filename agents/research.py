"""Research and Creative/Ideation agents — same tier, split by temperature and Skills."""

from __future__ import annotations

from pydantic_ai import Agent
from pydantic_ai.capabilities import WebSearch
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from pydantic_ai_skills import SkillsCapability

from core.config import PROJECT_ROOT, Settings
from core.model_registry import resolve_tier
from core.schemas import CreativeOutput, ResearchBrief

SKILLS_DIR = PROJECT_ROOT / "skills"


def _web_search(settings: Settings) -> WebSearch:
    if settings.search_mode == "native":
        # Provider's billed native search where supported, free local fallback
        # otherwise; max_uses caps per-run search billing.
        return WebSearch(local=True, max_uses=5)
    # Free DuckDuckGo search — zero per-call cost, works with every provider.
    return WebSearch(native=False, local=True)


def build_research_agent(settings: Settings, model: Model | str | None = None) -> Agent[None, ResearchBrief]:
    return Agent(
        model if model is not None else resolve_tier("mid", settings),
        output_type=ResearchBrief,
        model_settings=ModelSettings(temperature=0.2),
        instructions=settings.prompt_for("research"),
        capabilities=[
            _web_search(settings),
            SkillsCapability(directories=[SKILLS_DIR / "research"]),
        ],
    )


def build_creative_agent(settings: Settings, model: Model | str | None = None) -> Agent[None, CreativeOutput]:
    return Agent(
        model if model is not None else resolve_tier("mid", settings),
        output_type=CreativeOutput,
        model_settings=ModelSettings(temperature=0.9),
        instructions=settings.prompt_for("creative"),
        # No external tools by default — divergence comes from the model,
        # structure from the schema.
        capabilities=[SkillsCapability(directories=[SKILLS_DIR / "creative"])],
    )
