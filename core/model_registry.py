"""Resolves logical model tiers (nano/mini/mid/frontier) to pydantic-ai models.

- Native providers (openai, openrouter, anthropic, google, groq, ...) pass
  through as "provider:model" strings — pydantic-ai handles them directly.
- Providers configured with a base_url in models.toml become OpenAI-compatible
  `OpenAIChatModel` instances (DeepSeek, Ollama, Azure, any gateway).
- A tier with usable fallbacks becomes a `FallbackModel` chain, so a provider
  outage or missing key degrades instead of failing.
"""

from __future__ import annotations

import os

from pydantic_ai.models import Model

from core.config import Settings


def provider_of(spec: str) -> str:
    """'openai:gpt-5.4-mini' -> 'openai'. Bare model names -> 'openai'."""
    return spec.split(":", 1)[0] if ":" in spec else "openai"


def model_name_of(spec: str) -> str:
    """'openrouter:openai/gpt-5.4' -> 'gpt-5.4' (bare name, for pricing)."""
    name = spec.split(":", 1)[1] if ":" in spec else spec
    return name.rsplit("/", 1)[-1]


def is_usable(spec: str, settings: Settings) -> bool:
    """True if the spec's provider has an API key (or needs none)."""
    provider = provider_of(spec)
    cfg = settings.providers.get(provider)
    if cfg is not None:
        return cfg.has_key
    # Provider not declared in models.toml — fall back to pydantic-ai's
    # conventional env var name.
    return bool(os.environ.get(f"{provider.upper()}_API_KEY"))


def available_providers(settings: Settings) -> dict[str, bool]:
    return {name: cfg.has_key for name, cfg in settings.providers.items()}


def build_model(spec: str, settings: Settings) -> str | Model:
    """One model spec -> something Agent() accepts."""
    provider = provider_of(spec)
    cfg = settings.providers.get(provider)
    if cfg is not None and cfg.base_url is not None:
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.openai import OpenAIProvider

        return OpenAIChatModel(
            spec.split(":", 1)[1],
            provider=OpenAIProvider(
                base_url=cfg.base_url,
                api_key=os.environ.get(cfg.env_key, "not-required") if cfg.env_key else "not-required",
            ),
        )
    return spec


def resolve_tier(tier: str, settings: Settings) -> str | Model:
    """Tier name -> model (with fallback chain when alternatives are usable).

    Specs whose provider has no key are skipped. If nothing is usable the
    primary spec is returned anyway so tests (which override the model) still
    construct agents, and live runs fail with the provider's own clear error.
    """
    try:
        tier_cfg = settings.tiers[tier]
    except KeyError:
        raise KeyError(f"Unknown tier {tier!r} — define it in config/models.toml (have: {sorted(settings.tiers)})") from None

    specs = [tier_cfg.model, *tier_cfg.fallbacks]
    usable = [s for s in specs if is_usable(s, settings)]
    if not usable:
        return build_model(tier_cfg.model, settings)
    if len(usable) == 1:
        return build_model(usable[0], settings)

    from pydantic_ai.models.fallback import FallbackModel

    first, *rest = (build_model(s, settings) for s in usable)
    return FallbackModel(first, *rest)
