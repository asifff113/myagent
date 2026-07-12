"""Prompts — edit each agent's system prompt with live cost/quality feedback.

Prompts are deliberately small: structure is enforced by Pydantic schemas in
code, so a prompt only needs behavioral rules. Every extra line is paid on
every call that agent makes.
"""

from __future__ import annotations

import tomllib

import streamlit as st

from core.config import CONFIG_DIR
from ui.guardrails import REQUIRED_PROMPTS, check_prompts_toml, has_blockers

st.title("Prompts")
st.caption("Edits apply to the next run — no restart needed. Re-run the Evals page after changing the orchestrator.")

PATH = CONFIG_DIR / "prompts.toml"

HEADER = '''# ============================================================================
# System prompts for every agent. Edit freely — changes apply on the next run,
# no code changes needed. (Managed by the Prompts page; comments here are
# regenerated on save.)
#
# Keep prompts SHORT. Output structure is already enforced by Pydantic schemas
# in code, so prompts only need behavioral rules, never format instructions.
# Stable wording also keeps provider prompt-caching effective.
# ============================================================================
'''


def assemble(prompts: dict[str, str]) -> str:
    parts = [HEADER]
    for agent, text in prompts.items():
        parts.append(f"[{agent}]\nprompt = '''\n{text.strip()}\n'''\n")
    return "\n".join(parts)


current = tomllib.loads(PATH.read_text(encoding="utf-8"))
prompts = {name: entry["prompt"].strip() for name, entry in current.items()}

edited: dict[str, str] = {}
tabs = st.tabs([name.capitalize() for name in REQUIRED_PROMPTS])
for tab, agent in zip(tabs, REQUIRED_PROMPTS):
    with tab:
        text = st.text_area(
            f"{agent} prompt",
            value=prompts.get(agent, ""),
            height=220,
            key=f"prompt_{agent}",
            label_visibility="collapsed",
        )
        edited[agent] = text
        approx_tokens = len(text) // 4
        st.caption(f"{len(text)} chars ≈ {approx_tokens} tokens, paid on every {agent} call")
        if "'''" in text:
            st.error("⛔ Prompts cannot contain ''' (TOML delimiter).")

# keep any extra agents the user added by hand
for extra, text in prompts.items():
    if extra not in edited:
        edited[extra] = text

candidate = assemble(edited)
findings = check_prompts_toml(candidate)
blocked = has_blockers(findings) or any("'''" in t for t in edited.values())

st.divider()
for f in findings:
    if f.level == "block":
        st.error(f"⛔ {f.message}")
    elif f.level == "warn":
        st.warning(f"⚠️ {f.message}")
    else:
        st.info(f"💡 {f.message}")

changed = any(edited.get(a, "") != prompts.get(a, "") for a in edited)
if st.button("Save all prompts", type="primary", disabled=blocked or not changed):
    PATH.write_text(candidate, encoding="utf-8")
    st.session_state.pop("_settings_cache", None)
    st.success("Saved — active on the next run.")
    st.rerun()
