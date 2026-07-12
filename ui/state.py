"""Shared UI resources: settings with mtime-based reload, ledger, run history.

Streamlit reruns the whole script on every interaction — settings must be
cheap to fetch (no re-parse per widget click) but never stale (config edits
apply to the next run).
"""

from __future__ import annotations

from importlib import reload

import streamlit as st

import core.config as config
from tools.budget_ledger import Ledger

_MODELS_PATH = config.CONFIG_DIR / "models.toml"
_PROMPTS_PATH = config.CONFIG_DIR / "prompts.toml"


def _config_mtimes() -> tuple[float, float]:
    return (_MODELS_PATH.stat().st_mtime, _PROMPTS_PATH.stat().st_mtime)


def get_settings() -> config.Settings:
    """Reload settings only when a config file actually changed."""
    mtimes = _config_mtimes()
    cached = st.session_state.get("_settings_cache")
    if cached is None or cached[0] != mtimes:
        config_module = reload(config)
        st.session_state["_settings_cache"] = (mtimes, config_module.load_settings())
    return st.session_state["_settings_cache"][1]


def get_ledger() -> Ledger:
    settings = get_settings()
    return Ledger(budget=settings.budget, settings=settings)


def run_history() -> list:
    """Completed RunReports for this session (newest first)."""
    return st.session_state.setdefault("run_history", [])
