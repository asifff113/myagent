"""Guardrail policy tests — every rule level, offline."""

from core.config import CONFIG_DIR
from ui.guardrails import (
    check_models_toml,
    check_prompts_toml,
    check_temperature,
    has_blockers,
)

VALID_MODELS = (CONFIG_DIR / "models.toml").read_text(encoding="utf-8")
VALID_PROMPTS = (CONFIG_DIR / "prompts.toml").read_text(encoding="utf-8")


# --- models.toml -----------------------------------------------------------

def test_shipped_models_config_has_no_blockers():
    assert not has_blockers(check_models_toml(VALID_MODELS))


def test_invalid_toml_blocks():
    findings = check_models_toml("this is [ not toml")
    assert has_blockers(findings)


def test_missing_tier_blocks():
    broken = VALID_MODELS.replace("[tiers.nano]", "[tiers.nano_renamed]")
    findings = check_models_toml(broken)
    assert any(f.level == "block" and "tiers.nano" in f.message for f in findings)


def test_model_without_provider_prefix_blocks():
    broken = VALID_MODELS.replace(
        'model = "groq:llama-3.3-70b-versatile"', 'model = "llama-3.3-70b-versatile"'
    )
    assert broken != VALID_MODELS, "fixture drift: nano tier model string changed"
    assert has_blockers(check_models_toml(broken))


def test_floor_above_total_blocks():
    broken = VALID_MODELS.replace("floor_usd = 5.0", "floor_usd = 500.0")
    assert has_blockers(check_models_toml(broken))


def test_expensive_model_on_nano_tier_warns_but_saves():
    tweaked = VALID_MODELS.replace(
        'model = "groq:llama-3.3-70b-versatile"', 'model = "openai:gpt-5.6-sol"', 1
    )
    assert tweaked != VALID_MODELS, "fixture drift: nano tier model string changed"
    findings = check_models_toml(tweaked)
    assert not has_blockers(findings)
    assert any(f.level == "warn" and "expensive" in f.message for f in findings)


def test_huge_request_limit_warns():
    tweaked = VALID_MODELS.replace("request_token_limit = 60000", "request_token_limit = 500000")
    findings = check_models_toml(tweaked)
    assert any(f.level == "warn" and "request_token_limit" in f.message for f in findings)


def test_native_search_warns_about_billing():
    tweaked = VALID_MODELS.replace('mode = "local"', 'mode = "native"')
    findings = check_models_toml(tweaked)
    assert any(f.level == "warn" and "billed" in f.message for f in findings)


def test_no_fallbacks_hints():
    tweaked = VALID_MODELS.replace(
        'fallbacks = ["openai:gpt-5.4-nano", "openrouter:openai/gpt-5.4-nano"]', "fallbacks = []", 1
    )
    assert tweaked != VALID_MODELS, "fixture drift: nano tier fallbacks changed"
    findings = check_models_toml(tweaked)
    assert any(f.level == "hint" and "fallbacks" in f.message for f in findings)


# --- prompts.toml ----------------------------------------------------------

def test_shipped_prompts_have_no_blockers():
    assert not has_blockers(check_prompts_toml(VALID_PROMPTS))


def test_empty_prompt_blocks():
    import re

    broken = re.sub(r"\[critic\]\nprompt = \"\"\"[\s\S]*?\"\"\"", "[critic]\nprompt = \"\"", VALID_PROMPTS)
    assert has_blockers(check_prompts_toml(broken))


def test_long_prompt_warns():
    long_prompt = VALID_PROMPTS.replace(
        "ROLE: senior engineer.", "ROLE: senior engineer. " + "Be very careful. " * 60
    )
    findings = check_prompts_toml(long_prompt)
    assert any(f.level == "warn" and "chars" in f.message for f in findings)


def test_format_instructions_hint():
    tweaked = VALID_PROMPTS.replace(
        "ROLE: careful researcher.", "ROLE: careful researcher. Respond with a list in JSON."
    )
    findings = check_prompts_toml(tweaked)
    assert any(f.level == "hint" and "format" in f.message for f in findings)


def test_removing_task_type_from_orchestrator_warns():
    tweaked = VALID_PROMPTS.replace("CREATIVE: brainstorming, ideation, open-ended exploration.\n", "")
    findings = check_prompts_toml(tweaked)
    assert any(f.level == "warn" and "CREATIVE" in f.message for f in findings)


# --- temperature -----------------------------------------------------------

def test_hot_builder_warns():
    assert any(f.level == "warn" for f in check_temperature("builder", 0.9))


def test_cold_creative_hints():
    assert any(f.level == "hint" for f in check_temperature("creative", 0.1))


def test_normal_temperatures_pass():
    assert check_temperature("builder", 0.2) == []
    assert check_temperature("creative", 0.9) == []
