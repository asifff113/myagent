"""Skills — browse, edit, and create SKILL.md files.

Skills are discovered automatically: a folder + SKILL.md under
skills/<category>/<name>/ is all it takes. Only the name + description cost
tokens until an agent actually loads the skill.
"""

from __future__ import annotations

import re

import streamlit as st

from core.config import PROJECT_ROOT

SKILLS_DIR = PROJECT_ROOT / "skills"
CATEGORIES = ("research", "creative", "builder")

TEMPLATE = """---
name: {name}
description: {description}
version: 1.0.0
---

# {title}

## When to use
Describe the trigger — what kind of task should load this skill.

## Process
1. Step one.
2. Step two.

## Output
What the result should contain.
"""

st.title("Skills")
st.warning(
    "⚠️ A skill is instructions **and** potentially scripts the agent will follow. "
    "Only add skills you wrote or explicitly trust — a malicious skill can direct "
    "the agent to misuse legitimate tools.",
    icon="🛡️",
)

existing = sorted(SKILLS_DIR.glob("*/*/SKILL.md"))

browse, create = st.tabs(["Browse & edit", "Create new"])

with browse:
    if not existing:
        st.info("No skills yet.")
    else:
        labels = [f"{p.parent.parent.name} / {p.parent.name}" for p in existing]
        choice = st.selectbox("Skill", labels)
        path = existing[labels.index(choice)]
        content = st.text_area("SKILL.md", value=path.read_text(encoding="utf-8"), height=420)
        if st.button("Save skill", type="primary", disabled=content == path.read_text(encoding="utf-8")):
            path.write_text(content, encoding="utf-8")
            st.success("Saved — discovered automatically on the next run.")
        st.caption(
            f"Token note: only this skill's name + description line are visible to the agent "
            f"up front; the full body ({len(content)} chars) is loaded only when used."
        )

with create:
    category = st.selectbox("Category (which agent can load it)", CATEGORIES)
    name = st.text_input("Skill name (kebab-case, e.g. deploy-vps)")
    description = st.text_input(
        "One-line description — this is the only part that always costs tokens, make it count"
    )
    valid_name = bool(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name or ""))
    if name and not valid_name:
        st.error("⛔ Name must be kebab-case: lowercase letters, digits, hyphens.")
    if st.button("Create skill", type="primary", disabled=not (valid_name and description.strip())):
        target = SKILLS_DIR / category / name / "SKILL.md"
        if target.exists():
            st.error(f"⛔ {category}/{name} already exists — edit it in the Browse tab.")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            title = name.replace("-", " ").title()
            target.write_text(
                TEMPLATE.format(name=name, description=description.strip(), title=title),
                encoding="utf-8",
            )
            st.success(f"Created skills/{category}/{name}/SKILL.md — edit it in the Browse tab.")
