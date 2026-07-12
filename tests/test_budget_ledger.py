"""Phase 2 checks: ledger recording, pricing, and gating with fake calls."""

import pytest

from core.config import load_settings
from tools.budget_ledger import Ledger


@pytest.fixture()
def ledger(tmp_path):
    settings = load_settings()
    return Ledger(budget=settings.budget, settings=settings, db_path=tmp_path / "test-ledger.sqlite3")


def test_starts_empty(ledger):
    assert ledger.spent() == 0
    assert ledger.remaining() == ledger.budget.total_usd


def test_record_three_fake_calls(ledger):
    ledger.record("orchestrator", "openai:gpt-5.4-nano", 600, 150, 0.0003)
    ledger.record("builder", "openai:gpt-5.4", 4000, 700, 0.02)
    ledger.record("critic", "openai:gpt-5.4-mini", 1000, 200, 0.0017)
    assert ledger.spent() == pytest.approx(0.022, rel=1e-3)
    assert ledger.remaining() == pytest.approx(ledger.budget.total_usd - 0.022, rel=1e-3)


def test_cost_of_known_model_from_toml_fallback(ledger):
    # gpt-5.4: $2.50/1M in, $15/1M out (genai-prices may or may not know it;
    # either path must land in a sane range)
    cost = ledger.cost_of("openai:gpt-5.4", 1_000_000, 0)
    assert 0 < cost < 10


def test_cost_of_unknown_model_is_zero_not_crash(ledger):
    assert ledger.cost_of("someprovider:totally-unknown-model-xyz", 1000, 1000) == 0.0


def test_cached_tokens_are_cheaper(ledger):
    full = ledger.cost_of("openai:gpt-5.4", 100_000, 0, cache_read_tokens=0)
    cached = ledger.cost_of("openai:gpt-5.4", 100_000, 0, cache_read_tokens=100_000)
    assert cached < full


def test_gate_blocks_high_stakes(ledger):
    assert ledger.gate(0.01, high_stakes=True) is False


def test_gate_blocks_expensive_single_call(ledger):
    assert ledger.gate(ledger.budget.per_call_checkpoint_usd + 0.01) is False


def test_gate_blocks_near_floor(ledger):
    ledger.record("builder", "openai:gpt-5.4", 0, 0, ledger.budget.total_usd - ledger.budget.floor_usd)
    assert ledger.gate(0.10) is False


def test_gate_allows_cheap_reversible_call(ledger):
    assert ledger.gate(0.01) is True
