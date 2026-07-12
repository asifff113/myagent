"""Phase 1 checks: config loading, prompt lookup, tier resolution. No network."""

import pytest

from core.config import load_settings
from core.model_registry import (
    available_providers,
    build_model,
    is_usable,
    model_name_of,
    provider_of,
    resolve_tier,
)


@pytest.fixture(scope="module")
def settings():
    return load_settings()


def test_budget_loaded(settings):
    assert settings.budget.total_usd == 120.0
    assert 0 < settings.budget.floor_usd < settings.budget.total_usd


def test_all_four_tiers_exist(settings):
    assert set(settings.tiers) >= {"nano", "mini", "mid", "frontier"}
    for tier in settings.tiers.values():
        assert ":" in tier.model, "tier models must be provider:model specs"


def test_all_agent_prompts_exist_and_are_small(settings):
    for agent in ["orchestrator", "research", "creative", "builder", "critic"]:
        prompt = settings.prompt_for(agent)
        assert prompt, f"{agent} prompt empty"
        assert len(prompt) < 800, f"{agent} prompt too long — keep prompts small"


def test_prompt_for_unknown_agent_raises(settings):
    with pytest.raises(KeyError, match="prompts.toml"):
        settings.prompt_for("nonexistent")


def test_spec_parsing():
    assert provider_of("openai:gpt-5.4-mini") == "openai"
    assert provider_of("openrouter:openai/gpt-5.4") == "openrouter"
    assert model_name_of("openrouter:openai/gpt-5.4") == "gpt-5.4"
    assert model_name_of("anthropic:claude-sonnet-5") == "claude-sonnet-5"


def test_key_detection_via_env(settings, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert not is_usable("openai:gpt-5.4", settings)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert is_usable("openai:gpt-5.4", settings)
    assert available_providers(settings)["openai"] is True


def test_resolve_tier_without_any_keys_returns_primary(settings, monkeypatch):
    for cfg in settings.providers.values():
        if cfg.env_key:
            monkeypatch.delenv(cfg.env_key, raising=False)
    resolved = resolve_tier("nano", settings)
    assert resolved == settings.tiers["nano"].model


def test_resolve_tier_with_multiple_keys_builds_fallback(settings, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    resolved = resolve_tier("nano", settings)
    from pydantic_ai.models.fallback import FallbackModel

    assert isinstance(resolved, FallbackModel)


def test_unknown_tier_raises(settings):
    with pytest.raises(KeyError, match="models.toml"):
        resolve_tier("mega", settings)


def test_openai_compatible_base_url_builds_chat_model(settings, monkeypatch):
    import dataclasses

    from pydantic_ai.models.openai import OpenAIChatModel

    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-ds-test")
    custom = dict(settings.providers)
    from core.config import ProviderConfig

    custom["deepseek"] = ProviderConfig(env_key="DEEPSEEK_API_KEY", base_url="https://api.deepseek.com")
    patched = dataclasses.replace(settings, providers=custom)
    model = build_model("deepseek:deepseek-chat", patched)
    assert isinstance(model, OpenAIChatModel)
