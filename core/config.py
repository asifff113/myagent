"""Loads config/models.toml + config/prompts.toml into typed settings.

Everything user-tunable lives in those two files; code reads them through
`load_settings()` and never hardcodes a model name, price, or prompt.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"

load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class TierConfig:
    model: str
    fallbacks: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProviderConfig:
    env_key: str
    base_url: str | None = None

    @property
    def has_key(self) -> bool:
        # base_url providers with env_key="" (e.g. local Ollama) need no key
        if not self.env_key:
            return self.base_url is not None
        return bool(os.environ.get(self.env_key))


@dataclass(frozen=True)
class ModelPricing:
    """USD per 1M tokens — fallback when genai-prices doesn't know the model."""

    input: float
    output: float
    cached_input: float | None = None


@dataclass(frozen=True)
class Budget:
    total_usd: float
    floor_usd: float
    per_call_checkpoint_usd: float
    request_token_limit: int = 60_000


@dataclass(frozen=True)
class Settings:
    budget: Budget
    tiers: dict[str, TierConfig]
    providers: dict[str, ProviderConfig]
    pricing: dict[str, ModelPricing]
    prompts: dict[str, str]
    search_mode: str = "local"  # "local" (free DuckDuckGo) or "native" (billed)
    workspace_root: str = "workspace"

    def workspace_path(self) -> Path:
        p = Path(self.workspace_root).expanduser()
        return p if p.is_absolute() else PROJECT_ROOT / p

    def prompt_for(self, agent_name: str) -> str:
        try:
            return self.prompts[agent_name]
        except KeyError:
            raise KeyError(
                f"No prompt for agent {agent_name!r} in config/prompts.toml "
                f"(have: {sorted(self.prompts)})"
            ) from None


def workspace_path(settings: Settings) -> Path:
    p = Path(settings.workspace_root).expanduser()
    return p if p.is_absolute() else PROJECT_ROOT / p


def load_settings(config_dir: Path = CONFIG_DIR) -> Settings:
    models_raw = tomllib.loads((config_dir / "models.toml").read_text(encoding="utf-8"))
    prompts_raw = tomllib.loads((config_dir / "prompts.toml").read_text(encoding="utf-8"))

    budget = Budget(
        total_usd=float(models_raw["budget"]["total_usd"]),
        floor_usd=float(models_raw["budget"]["floor_usd"]),
        per_call_checkpoint_usd=float(models_raw["budget"]["per_call_checkpoint_usd"]),
        request_token_limit=int(models_raw["budget"].get("request_token_limit", 60_000)),
    )
    tiers = {
        name: TierConfig(model=t["model"], fallbacks=tuple(t.get("fallbacks", [])))
        for name, t in models_raw.get("tiers", {}).items()
    }
    providers = {
        name: ProviderConfig(env_key=p.get("env_key", ""), base_url=p.get("base_url"))
        for name, p in models_raw.get("providers", {}).items()
    }
    pricing = {
        name: ModelPricing(
            input=float(p["input"]),
            output=float(p["output"]),
            cached_input=float(p["cached_input"]) if "cached_input" in p else None,
        )
        for name, p in models_raw.get("pricing", {}).items()
    }
    prompts = {name: entry["prompt"].strip() for name, entry in prompts_raw.items()}

    search_mode = models_raw.get("search", {}).get("mode", "local")

    return Settings(
        budget=budget,
        tiers=tiers,
        providers=providers,
        pricing=pricing,
        prompts=prompts,
        search_mode=search_mode,
        workspace_root=models_raw.get("workspace", {}).get("root", "workspace"),
    )
