"""Streamlit entry point — `streamlit run app.py`.

Sidebar (all pages): budget, provider keys, and a guardrail health badge for
the active config. Pages live under ui/pages/ (docs/ARCHITECTURE.md §3).
"""

from __future__ import annotations

import streamlit as st

st.set_page_config(page_title="MyAgent", page_icon="🤖", layout="wide")

try:  # observability must never block the UI
    import logfire

    logfire.configure(send_to_logfire="if-token-present")
    logfire.instrument_pydantic_ai()
except Exception:
    pass

from core.config import CONFIG_DIR
from core.model_registry import available_providers
from ui.guardrails import check_models_toml, check_prompts_toml
from ui.state import get_ledger, get_settings

settings = get_settings()
ledger = get_ledger()

with st.sidebar:
    st.metric("Budget remaining", f"${ledger.remaining():.2f}", delta=f"-${ledger.spent():.2f} spent")

    providers = available_providers(settings)
    keyed = sorted(p for p, ok in providers.items() if ok)
    if keyed:
        st.caption("Providers with keys: " + ", ".join(keyed))
    else:
        st.error("No provider API keys — add one to .env")

    findings = check_models_toml((CONFIG_DIR / "models.toml").read_text(encoding="utf-8"))
    findings += check_prompts_toml((CONFIG_DIR / "prompts.toml").read_text(encoding="utf-8"))
    blocks = sum(f.level == "block" for f in findings)
    warns = sum(f.level == "warn" for f in findings)
    if blocks:
        st.error(f"Config health: {blocks} blocking issue(s) — see config pages")
    elif warns:
        st.warning(f"Config health: {warns} performance warning(s)")
    else:
        st.caption("Config health: ✓ no issues")

pages = [
    st.Page("ui/pages/run.py", title="Run Task", icon="🚀", default=True),
    st.Page("ui/pages/code.py", title="Code", icon="💻"),
    st.Page("ui/pages/dashboard.py", title="Dashboard", icon="📊"),
    st.Page("ui/pages/models_config.py", title="Models & Budget", icon="🧩"),
    st.Page("ui/pages/prompts_config.py", title="Prompts", icon="📝"),
    st.Page("ui/pages/skills.py", title="Skills", icon="🎓"),
    st.Page("ui/pages/evals.py", title="Evals", icon="✅"),
]

st.navigation(pages).run()
