"""Streamlit dashboard, reads straight from data/audit.db.

Run with: streamlit run dashboard/app.py

Shows the expected-recovery comparison (real policy vs. naive baseline), a
breakdown by cause class, and a searchable view of individual case audit
trails. The ₹ figures are *expected* recovery under src/outcomes.py's
pre-registered probability model, not observed cash -- labeled
"(simulated)" everywhere they are shown. The "N of TOTAL cases" label is
computed from the actual row
counts every time this runs -- never hardcoded -- so it keeps working
unchanged once the full 175-case batch has run.
"""

import os
import sys

# Streamlit puts only this script's own directory (dashboard/) on sys.path --
# never the repo root -- so `from src import ...` would fail under the
# documented `streamlit run dashboard/app.py` command. Add the repo root
# ourselves, before importing anything from src/ or metrics/.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import streamlit as st

from metrics.run_comparison import SYNTHETIC_BATCH_CSV, compute_comparison
from src import audit

st.set_page_config(page_title="Reclaim -- Revenue Recovery Dashboard", layout="wide")

st.title("Reclaim -- AI Revenue Recovery")

audit_df = audit.load_dataframe()
total_batch_size = len(pd.read_csv(SYNTHETIC_BATCH_CSV))
completed_count = len(audit_df)

if completed_count < total_batch_size:
    st.warning(f"{completed_count} of {total_batch_size} cases -- full batch pending")
else:
    st.success(f"{completed_count} of {total_batch_size} cases -- full batch complete")

if audit_df.empty:
    st.info("No cases recorded yet. Run `python -m src.run_batch` first.")
    st.stop()

# -- Expected-recovery comparison ------------------------------------------

comparison = compute_comparison()

col1, col2, col3 = st.columns(3)
col1.metric("Real policy expected recovery (simulated)", f"Rs {comparison.real_recovered_rupees:,.2f}")
col2.metric("Naive baseline expected recovery (simulated)", f"Rs {comparison.baseline_recovered_rupees:,.2f}")
col3.metric("Delta (real - baseline, simulated)", f"Rs {comparison.delta_rupees:,.2f}")

col4, col5 = st.columns(2)
col4.metric("Real policy retry attempts", comparison.real_retry_attempts)
col5.metric("Naive baseline retry attempts", comparison.baseline_retry_attempts)

# -- Breakdown by cause class ---------------------------------------------

st.header("Breakdown by cause")

breakdown = (
    audit_df.groupby("classification_cause")
    .agg(
        cases=("transaction_id", "count"),
        total_amount_rupees=("amount", lambda s: s.sum() / 100),
    )
    .reset_index()
    .rename(columns={"classification_cause": "cause"})
)
st.dataframe(breakdown, width='stretch')

execution_status_breakdown = (
    audit_df.groupby("execution_status")["transaction_id"].count().rename("cases").reset_index()
)
st.dataframe(execution_status_breakdown, width='stretch')

# -- Searchable individual case audit trail --------------------------------

st.header("Case audit trail")

search = st.text_input("Search by transaction_id (or part of it)")

matches = audit_df[audit_df["transaction_id"].str.contains(search, case=False, na=False)] if search else audit_df

selected = st.selectbox("Select a case", matches["transaction_id"].tolist()) if not matches.empty else None

if selected:
    st.text(audit.get_audit_trail(selected))
else:
    st.info("No matching cases.")
