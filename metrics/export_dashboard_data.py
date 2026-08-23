"""Export a static JSON snapshot of the audit trail for the React frontend.

    python -m metrics.export_dashboard_data

Reuses the same functions the Streamlit dashboard and the README metrics
already run on -- compute_comparison() and audit.load_dataframe() -- so the
polished view can never quietly disagree with the numbers the rest of the
project reports. There is no second implementation of the maths here.

Deliberately a static snapshot rather than a live API: see CHALLENGES.md.
Re-run this after any batch run to refresh web/public/data/dashboard.json.

Amounts are converted from paise to rupees exactly once, here, at the
boundary -- the same rule audit.format_rupees() and metrics/run_comparison.py
follow. The JSON carries rupees, so the frontend never divides by 100.
"""

import json
import math
import time
from pathlib import Path

import pandas as pd

from metrics.run_comparison import SYNTHETIC_BATCH_CSV, compute_comparison
from src import audit

OUT_PATH = "web/public/data/dashboard.json"


def _clean(value):
    """pandas/numpy scalar -> something json.dump can actually write.

    Empty audit columns come back as NaN (or NaT), and numeric columns as
    numpy scalars; neither is JSON-serializable. NaN becomes null rather
    than the string "nan", so the frontend can test for absence.
    """
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if value is pd.NaT or (pd.api.types.is_scalar(value) and pd.isna(value)):
        return None
    if hasattr(value, "item"):  # numpy scalar
        return value.item()
    return value


def _cause_breakdown(audit_df):
    if audit_df.empty:
        return []

    grouped = (
        audit_df.groupby("classification_cause")
        .agg(cases=("transaction_id", "count"), total_paise=("amount", "sum"))
        .reset_index()
        .sort_values("cases", ascending=False)
    )
    return [
        {
            "cause": _clean(row["classification_cause"]),
            "cases": int(row["cases"]),
            "total_amount_rupees": round(float(row["total_paise"]) / 100, 2),
        }
        for _, row in grouped.iterrows()
    ]


def _cases(audit_df, db_path):
    cases = []
    for _, row in audit_df.iterrows():
        transaction_id = _clean(row["transaction_id"])
        amount_paise = _clean(row["amount"])
        cases.append(
            {
                "transaction_id": transaction_id,
                "cause": _clean(row["classification_cause"]),
                "classification_path": _clean(row["classification_path"]),
                "amount_rupees": None if amount_paise is None else round(amount_paise / 100, 2),
                "execution_status": _clean(row["execution_status"]),
                "decision_action": _clean(row["decision_action"]),
                # The narrative the Streamlit view renders, precomputed so the
                # frontend needs no backend to expand a row.
                "audit_trail": audit.get_audit_trail(transaction_id, db_path=db_path),
            }
        )
    return cases


def build_snapshot(db_path=audit.DEFAULT_DB_PATH, csv_path=SYNTHETIC_BATCH_CSV):
    """The full snapshot as a plain dict. Valid with zero recorded cases."""
    audit_df = audit.load_dataframe(db_path)
    comparison = compute_comparison(db_path=db_path, csv_path=csv_path)
    total_batch_size = len(pd.read_csv(csv_path))
    completed = len(audit_df)

    return {
        "generated_at": int(time.time()),
        "batch": {
            "completed": completed,
            "total": total_batch_size,
            # Computed, never hardcoded -- this flips on its own once the
            # full batch has run, with no change to this file or the UI.
            "is_partial": completed < total_batch_size,
        },
        "comparison": {
            "real_recovered_rupees": round(comparison.real_recovered_rupees, 2),
            "baseline_recovered_rupees": round(comparison.baseline_recovered_rupees, 2),
            "delta_rupees": round(comparison.delta_rupees, 2),
            "real_retry_attempts": comparison.real_retry_attempts,
            "baseline_retry_attempts": comparison.baseline_retry_attempts,
        },
        "cause_breakdown": _cause_breakdown(audit_df),
        "cases": _cases(audit_df, db_path),
    }


def export(out_path=OUT_PATH, **kwargs):
    snapshot = build_snapshot(**kwargs)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")

    return snapshot


if __name__ == "__main__":
    result = export()
    batch = result["batch"]
    print(
        f"Wrote {OUT_PATH}: {batch['completed']} of {batch['total']} cases, "
        f"{len(result['cause_breakdown'])} causes."
    )
