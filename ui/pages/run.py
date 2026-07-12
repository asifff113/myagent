"""Run Task page — submit a task, watch it route, render the typed result."""

from __future__ import annotations

import streamlit as st

from core.model_registry import available_providers
from core.schemas import BuildResult, CreativeOutput, ResearchBrief
from ui.runner import needs_approval, run_task
from ui.state import get_ledger, get_settings, run_history

st.title("Run Task")

settings = get_settings()
ledger = get_ledger()

if not any(available_providers(settings).values()):
    st.error("No provider API keys found — copy `.env.example` to `.env`, add a key, and restart.")
    st.stop()


def render_output(output: object) -> None:
    if isinstance(output, ResearchBrief):
        st.subheader("Research Brief")
        st.write(output.summary)
        for finding in output.key_findings:
            st.markdown(f"- {finding}")
        with st.expander(f"Sources ({len(output.sources)}) · confidence: {output.confidence}"):
            for src in output.sources:
                st.markdown(f"- {src}")
    elif isinstance(output, CreativeOutput):
        st.subheader("Ideas")
        for idea in output.ideas:
            marker = "⭐ " if idea.title == output.recommended else ""
            with st.container(border=True):
                st.markdown(f"**{marker}{idea.title}**  ·  effort: {idea.est_effort}")
                st.write(idea.description)
                c1, c2 = st.columns(2)
                c1.progress(idea.novelty_score / 10, text=f"novelty {idea.novelty_score}/10")
                c2.progress(idea.feasibility_score / 10, text=f"feasibility {idea.feasibility_score}/10")
        st.markdown(f"**Recommended:** {output.recommended} — {output.rationale}")
    elif isinstance(output, BuildResult):
        st.subheader("Build Result")
        st.write(output.summary)
        if output.files_changed:
            st.markdown("**Files changed:** " + ", ".join(f"`{f}`" for f in output.files_changed))
        tests = "not run" if not output.tests_run else ("passed ✓" if output.tests_passed else "FAILED ✗")
        st.markdown(f"**Tests:** {tests}")
        for f in output.follow_ups:
            st.markdown(f"- follow-up: {f}")
    elif output is not None:
        st.json(output.model_dump() if hasattr(output, "model_dump") else str(output))


def render_report(report) -> None:
    st.caption(
        f"route: {report.route.task_type} / {report.route.complexity} — {report.route.reason}"
    )
    if report.stopped:
        st.warning(report.stopped)
    render_output(report.output)
    if report.verdict is not None:
        badge = {"PASS": "✅", "REVISE": "🔁", "FAIL": "❌"}[report.verdict.verdict]
        st.markdown(f"{badge} **Critic: {report.verdict.verdict}** ({report.verdict.score}/100)")
        for item in report.verdict.must_fix:
            st.markdown(f"- must fix: {item}")
    st.caption(f"cost: ${report.cost_usd:.4f} — budget remaining: ${ledger.remaining():.2f}")


task = st.text_area(
    "Task",
    placeholder="A research question, 'give me ideas for…', or a coding task for the workspace",
    height=100,
)

if st.button("Run", type="primary", disabled=not task.strip()):
    st.session_state.pop("pending_approval", None)
    with st.spinner("Routing → specialist → critic…"):
        report = run_task(task.strip(), settings, ledger)
    if needs_approval(report):
        st.session_state["pending_approval"] = task.strip()
        st.session_state["pending_reason"] = report.stopped
    else:
        run_history().insert(0, report)
        render_report(report)

if "pending_approval" in st.session_state:
    st.warning(f"⏸ {st.session_state['pending_reason']}")
    c1, c2 = st.columns(2)
    if c1.button("Approve & run", type="primary"):
        pending = st.session_state.pop("pending_approval")
        st.session_state.pop("pending_reason", None)
        with st.spinner("Running with approval…"):
            report = run_task(pending, settings, ledger, approved=True)
        run_history().insert(0, report)
        render_report(report)
    if c2.button("Cancel"):
        st.session_state.pop("pending_approval", None)
        st.session_state.pop("pending_reason", None)
        st.info("Cancelled — nothing beyond routing was spent.")

history = run_history()
if history:
    st.divider()
    st.subheader(f"This session ({len(history)})")
    for i, past in enumerate(history):
        label = f"{past.route.task_type} · ${past.cost_usd:.4f}"
        if past.verdict:
            label += f" · {past.verdict.verdict}"
        with st.expander(label, expanded=False):
            render_report(past)
