"""SQLite-backed spend ledger — the hard stop behind every model call.

Cost per call is computed from Pydantic's maintained genai-prices database
when it knows the model, else from the [pricing] table in config/models.toml,
else recorded as 0 with a warning so unknown models are visible, not silent.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from core.config import PROJECT_ROOT, Budget, Settings
from core.model_registry import model_name_of, provider_of

logger = logging.getLogger(__name__)

DEFAULT_DB = PROJECT_ROOT / "ledger.sqlite3"


@dataclass
class Ledger:
    budget: Budget
    settings: Settings
    db_path: Path = field(default=DEFAULT_DB)

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """CREATE TABLE IF NOT EXISTS calls (
                ts TEXT, agent TEXT, model TEXT,
                input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL
            )"""
        )
        return conn

    # -- pricing ------------------------------------------------------------

    def cost_of(self, model_spec: str, input_tokens: int, output_tokens: int, cache_read_tokens: int = 0) -> float:
        bare = model_name_of(model_spec)
        try:
            from genai_prices import Usage, calc_price

            calc = calc_price(
                Usage(
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cache_read_tokens=cache_read_tokens,
                ),
                bare,
                provider_id=provider_of(model_spec),
            )
            return float(calc.total_price)
        except Exception:
            pass

        pricing = self.settings.pricing.get(bare)
        if pricing is None:
            logger.warning("No pricing for model %r — recording $0. Add it to config/models.toml [pricing].", model_spec)
            return 0.0
        cached_rate = pricing.cached_input if pricing.cached_input is not None else pricing.input
        uncached = max(input_tokens - cache_read_tokens, 0)
        return (
            uncached * pricing.input + cache_read_tokens * cached_rate + output_tokens * pricing.output
        ) / 1_000_000

    # -- recording ----------------------------------------------------------

    def record(self, agent: str, model_spec: str, input_tokens: int, output_tokens: int, cost_usd: float) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO calls VALUES (?, ?, ?, ?, ?, ?)",
                (datetime.now(timezone.utc).isoformat(), agent, model_spec, input_tokens, output_tokens, cost_usd),
            )

    def record_usage(self, agent: str, model_spec: str, usage) -> float:
        """Record a pydantic-ai RunUsage; returns the computed cost."""
        input_tokens = usage.input_tokens or 0
        output_tokens = usage.output_tokens or 0
        cache_read = getattr(usage, "cache_read_tokens", 0) or 0
        cost = self.cost_of(model_spec, input_tokens, output_tokens, cache_read)
        self.record(agent, model_spec, input_tokens, output_tokens, cost)
        return cost

    # -- gating -------------------------------------------------------------

    def history(self) -> list[tuple[str, str, str, int, int, float]]:
        """All calls, newest first: (ts, agent, model, input_tokens, output_tokens, cost_usd)."""
        with self._conn() as conn:
            return conn.execute(
                "SELECT ts, agent, model, input_tokens, output_tokens, cost_usd FROM calls ORDER BY ts DESC"
            ).fetchall()

    def spend_by_agent(self) -> list[tuple[str, int, float]]:
        """(agent, calls, total_cost_usd) aggregates."""
        with self._conn() as conn:
            return conn.execute(
                "SELECT agent, COUNT(*), COALESCE(SUM(cost_usd), 0) FROM calls GROUP BY agent ORDER BY 3 DESC"
            ).fetchall()

    def spent(self) -> float:
        with self._conn() as conn:
            return conn.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM calls").fetchone()[0]

    def remaining(self) -> float:
        return self.budget.total_usd - self.spent()

    def gate(self, estimated_cost: float, high_stakes: bool = False) -> bool:
        """True = proceed without a human checkpoint."""
        if high_stakes:
            return False
        if estimated_cost > self.budget.per_call_checkpoint_usd:
            return False
        return self.remaining() - estimated_cost > self.budget.floor_usd
