"""Models & Budget — edit models.toml with guardrail analysis before save.

Raw-text editing on purpose: it preserves your comments and keeps one honest
source of truth (docs/ARCHITECTURE.md §5). Blocking issues disable Save;
warnings save anyway — your call, made with eyes open.
"""

from __future__ import annotations

import streamlit as st

from core.config import CONFIG_DIR
from ui.guardrails import check_models_toml, has_blockers

st.title("Models & Budget")
st.caption(
    "Any `provider:model` works — OpenAI, OpenRouter, Anthropic, Google, Groq, or any "
    "OpenAI-compatible endpoint added under [providers] with a base_url. Changes apply to the next run."
)

PATH = CONFIG_DIR / "models.toml"
current = PATH.read_text(encoding="utf-8")

edited = st.text_area("config/models.toml", value=current, height=520, label_visibility="collapsed")

findings = check_models_toml(edited)
blocked = has_blockers(findings)

for f in findings:
    if f.level == "block":
        st.error(f"⛔ {f.message}")
    elif f.level == "warn":
        st.warning(f"⚠️ {f.message}")
    else:
        st.info(f"💡 {f.message}")

if not findings:
    st.success("No issues found.")

c1, c2 = st.columns([1, 3])
if c1.button("Save", type="primary", disabled=blocked or edited == current):
    PATH.write_text(edited, encoding="utf-8")
    st.session_state.pop("_settings_cache", None)
    st.success("Saved — active on the next run.")
    st.rerun()
if blocked:
    c2.caption("Fix the blocking issue(s) above to enable Save.")
elif edited == current:
    c2.caption("No changes yet.")
