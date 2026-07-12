"""Evals — run the routing dataset from the UI.

Run this after any prompt or model change before trusting it with real tasks.
The whole set runs on the nano tier (well under a cent).
"""

from __future__ import annotations

import asyncio

import pandas as pd
import streamlit as st

from core.model_registry import available_providers
from ui.state import get_ledger, get_settings

st.title("Evals")

settings = get_settings()
ledger = get_ledger()

if not any(available_providers(settings).values()):
    st.error("No provider API keys — evals need a live model (nano tier, <1¢ for the whole set).")
    st.stop()

from evals.run import load_dataset  # noqa: E402  (import after key check — it's cheap either way)

dataset = load_dataset()
st.caption(
    f"{len(dataset.cases)} routing cases from evals/datasets/core_tasks.yaml — grow it from your own "
    "real tasks. Cost: fractions of a cent (nano tier)."
)

if st.button(f"Run {len(dataset.cases)} cases", type="primary"):
    from agents.orchestrator import ROUTING_LIMITS, OrchestratorDeps, build_orchestrator

    orchestrator = build_orchestrator(settings)
    deps = OrchestratorDeps(ledger=ledger)

    async def run_all():
        rows = []
        for case in dataset.cases:
            result = await orchestrator.run(case.inputs, deps=deps, usage_limits=ROUTING_LIMITS)
            ledger.record_usage("orchestrator-eval", settings.tiers["nano"].model, result.usage)
            expected = case.expected_output or {}
            rows.append({
                "case": case.name,
                "input": case.inputs,
                "expected": f"{expected.get('task_type')}/{expected.get('complexity')}",
                "got": f"{result.output.task_type}/{result.output.complexity}",
                "type ok": result.output.task_type == expected.get("task_type"),
                "complexity ok": result.output.complexity == expected.get("complexity"),
            })
        return rows

    with st.spinner("Routing every case…"):
        rows = asyncio.run(run_all())

    df = pd.DataFrame(rows)
    passed = int((df["type ok"] & df["complexity ok"]).sum())
    st.metric("Result", f"{passed}/{len(df)} cases fully correct")
    if passed < len(df):
        st.warning("Failures below — if the router's reasoning looks right, fix the dataset expectation instead.")
    st.dataframe(df, use_container_width=True, hide_index=True)
