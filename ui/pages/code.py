"""Code — Cline/Roo-style agentic coding chat on your own projects.

Work on ANY folder: subprojects of the workspace root are discovered
automatically, and any other folder on disk can be registered with "Add
folder" (stored in config/projects.toml). The Builder is hard-scoped to the
chosen project, remembers the conversation across app restarts (SQLite), and
keeps durable per-project memory in <project>/.myagent/memory.md — which it
reads every session and extends via its remember tool.
"""

from __future__ import annotations

import asyncio

import streamlit as st
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.usage import RunUsage, UsageLimits

from agents.builder import build_builder_agent
from core.memory import (
    MEMORY_SOFT_LIMIT_CHARS,
    clear_session,
    load_session,
    read_memory,
    save_session,
    write_memory,
)
from core.config import workspace_path
from core.model_registry import available_providers
from core.projects import add_project, list_projects, registered_projects, remove_project
from core.schemas import BuildResult
from ui.state import get_ledger, get_settings

st.title("Code")

settings = get_settings()
ledger = get_ledger()

if not any(available_providers(settings).values()):
    st.error("No provider API keys — add one to .env and restart.")
    st.stop()

ws = workspace_path(settings)
ws.mkdir(parents=True, exist_ok=True)

# --- project picker + add-folder ---------------------------------------------
projects = list_projects(settings)

c1, c2 = st.columns([3, 2])
with c1:
    options = ["(workspace root)"] + list(projects)
    choice = st.selectbox("Project", options, help=f"Workspace: {ws} — external folders via Add folder →")
with c2:
    with st.popover("➕ Add folder", use_container_width=True):
        st.caption("Open any project folder on disk — like 'Open Folder' in an IDE.")
        folder = st.text_input("Absolute path", placeholder="D:/projects/my-app", key="add_folder_path")
        if st.button("Add", disabled=not folder.strip()):
            name, error = add_project(folder.strip())
            if error:
                st.error(error)
            else:
                st.success(f"Added '{name}'")
                st.rerun()
        new_name = st.text_input("…or create new in workspace", placeholder="my-app", key="new_proj_name")
        if st.button("Create", disabled=not new_name.strip()):
            (ws / new_name.strip()).mkdir(parents=True, exist_ok=True)
            st.rerun()

project_dir = ws if choice == "(workspace root)" else projects[choice]
st.caption(f"Agent scope: `{project_dir}` — files and shell commands cannot leave this folder.")

# --- session: session_state first, SQLite restore second ----------------------
sessions = st.session_state.setdefault("code_sessions", {})
key = str(project_dir)
if key not in sessions:
    restored = load_session(project_dir)
    sessions[key] = restored or {"messages": [], "display": [], "last_input_tokens": 0}
    if restored and restored["display"]:
        st.toast(f"Restored previous session ({len(restored['display']) // 2} exchanges)")
session = sessions[key]

# --- toolbar: new session, memory editor, remove external folder --------------
t1, t2, t3 = st.columns([1, 1, 3])
if t1.button("New session"):
    clear_session(project_dir)
    sessions[key] = {"messages": [], "display": [], "last_input_tokens": 0}
    st.rerun()

with t2.popover("🧠 Memory"):
    st.caption(f"`{project_dir}\\.myagent\\memory.md` — loaded into the agent every session.")
    mem_text = st.text_area("Project memory", value=read_memory(project_dir), height=220,
                            key=f"mem_{key}", label_visibility="collapsed",
                            placeholder="Durable notes the agent keeps about this project…")
    if len(mem_text) > MEMORY_SOFT_LIMIT_CHARS:
        st.warning(
            f"⚠️ {len(mem_text)} chars (~{len(mem_text) // 4} tokens) is paid on EVERY call — "
            "prune old notes to keep sessions cheap."
        )
    if st.button("Save memory", disabled=mem_text == read_memory(project_dir)):
        write_memory(project_dir, mem_text)
        st.success("Saved")

if choice.endswith("(external)"):
    reg_name = choice.removesuffix(" (external)")
    if reg_name in registered_projects() and t3.button("Remove from list", help="Unregisters the folder — files are untouched"):
        remove_project(reg_name)
        st.rerun()

if session["last_input_tokens"] > 30_000:
    st.warning(
        f"Context is {session['last_input_tokens']:,} tokens and grows every turn — save durable facts "
        "to memory and start a New session to cut cost."
    )

# --- render history ------------------------------------------------------------
for entry in session["display"]:
    with st.chat_message(entry["role"]):
        st.markdown(entry["text"])
        if entry.get("tools"):
            with st.expander(f"🔧 {len(entry['tools'])} tool call(s)"):
                for t in entry["tools"]:
                    st.code(t, language=None)
        if entry.get("meta"):
            st.caption(entry["meta"])

# --- handle new message ----------------------------------------------------------
prompt = st.chat_input(f"Ask the builder to work on {choice}…")
if prompt:
    session["display"].append({"role": "user", "text": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    agent = build_builder_agent(settings, project_dir=project_dir, with_memory=True)
    usage = RunUsage()
    # request_limit caps model round trips — a looping model fails fast instead
    # of burning the whole token budget on retries
    limits = UsageLimits(total_tokens_limit=settings.budget.request_token_limit, request_limit=25)

    with st.chat_message("assistant"), st.spinner("Working in the project…"):
        try:
            result = asyncio.run(
                agent.run(
                    prompt,
                    message_history=session["messages"] or None,
                    usage=usage,
                    usage_limits=limits,
                )
            )
        except Exception as e:
            session["display"].pop()  # keep display in sync with model history
            st.error(f"Run failed: {e}")
            st.stop()

        session["messages"] = result.all_messages()
        session["last_input_tokens"] = usage.input_tokens or 0
        cost = ledger.record_usage("builder-code", settings.tiers["mid"].model, usage)

        out: BuildResult = result.output
        text = out.summary
        if out.files_changed:
            text += "\n\n**Files changed:** " + ", ".join(f"`{f}`" for f in out.files_changed)
        if out.tests_run:
            text += f"\n\n**Tests:** {'passed ✓' if out.tests_passed else 'FAILED ✗'}"
        if out.follow_ups:
            text += "\n\n" + "\n".join(f"- follow-up: {f}" for f in out.follow_ups)

        tools = [
            f"{p.tool_name}({str(p.args)[:160]})"
            for m in result.new_messages()
            if isinstance(m, ModelResponse)
            for p in m.parts
            if isinstance(p, ToolCallPart)
        ]
        meta = f"${cost:.4f} · {usage.input_tokens or 0:,} in / {usage.output_tokens or 0:,} out tokens"

        st.markdown(text)
        if tools:
            with st.expander(f"🔧 {len(tools)} tool call(s)"):
                for t in tools:
                    st.code(t, language=None)
        st.caption(meta)

    session["display"].append({"role": "assistant", "text": text, "tools": tools, "meta": meta})
    save_session(project_dir, session["messages"], session["display"], session["last_input_tokens"])
