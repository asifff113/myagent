"""Dashboard — budget headline, spend breakdowns, full call history."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ui.state import get_ledger, get_settings

st.title("Dashboard")

settings = get_settings()
ledger = get_ledger()

# Headline numbers are stat tiles, not charts.
spent = ledger.spent()
c1, c2, c3 = st.columns(3)
c1.metric("Total budget", f"${settings.budget.total_usd:.2f}")
c2.metric("Spent", f"${spent:.4f}")
c3.metric("Remaining", f"${ledger.remaining():.2f}")

if ledger.remaining() < settings.budget.floor_usd * 2:
    st.warning("Budget is approaching the floor — automated runs will start stopping for approval.")

history = ledger.history()
if not history:
    st.info("No calls recorded yet — run a task first.")
    st.stop()

df = pd.DataFrame(history, columns=["ts", "agent", "model", "input_tokens", "output_tokens", "cost_usd"])
df["ts"] = pd.to_datetime(df["ts"])

# Single-hue bars: one measure (USD) compared across categories — magnitude,
# not identity, so one color and no legend.
ACCENT = "#4C78A8"

left, right = st.columns(2)
with left:
    st.subheader("Spend by agent")
    by_agent = df.groupby("agent")["cost_usd"].sum().sort_values(ascending=False)
    st.bar_chart(by_agent, color=ACCENT, horizontal=True, x_label="USD", y_label="")
with right:
    st.subheader("Spend by day")
    by_day = df.set_index("ts").resample("D")["cost_usd"].sum()
    st.bar_chart(by_day, color=ACCENT, x_label="", y_label="USD")

st.subheader("Tokens by agent")
tokens = df.groupby("agent")[["input_tokens", "output_tokens"]].sum()
st.dataframe(tokens, use_container_width=True)

st.subheader(f"Call history ({len(df)})")
st.dataframe(df, use_container_width=True, hide_index=True)
