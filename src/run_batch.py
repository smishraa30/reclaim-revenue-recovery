"""Pipes every row of data/synthetic_batch.csv through
classify_case -> decide -> execute -> audit, in order.

Safe to re-run: audit.has_been_executed() is checked up front per row, so a
re-run skips re-classifying/re-deciding already-executed cases too (no
wasted Anthropic-API calls on the LLM-fallback cases) -- execute() also
re-checks idempotency itself regardless, per CLAUDE.md's "idempotency check
before every execute step."

Both output files are committed: data/audit.db (the fixture that lets the
dashboard run without API keys) and the human-readable data/audit_trail.csv
this script exports at the end of the run. Re-running therefore shows up as
a change to tracked files -- that is expected, not a mistake.
"""

import time

import pandas as pd

from src import audit
from src.classifier import classify_case
from src.executor import execute
from src.policy import decide

CSV_PATH = "data/synthetic_batch.csv"
REAL_API_ACTIONS = {"single_retry", "immediate_retry"}
RATE_LIMIT_DELAY_SECONDS = 5.0  # bumped from 1.0s after a real run hit "Too many requests" at 1.0s;
# still a placeholder, not a documented Razorpay test-mode figure. executor.py
# also retries individual 429s with backoff, independent of this inter-call delay.


def _to_native_case(row):
    # pandas hands back numpy scalar types for numeric columns; sqlite3 and
    # our dataclasses expect plain Python types.
    case = row.to_dict()
    for key in ("amount", "created_at", "prior_attempt_count"):
        case[key] = int(case[key])
    return case


def run(csv_path=CSV_PATH, db_path=audit.DEFAULT_DB_PATH):
    df = pd.read_csv(csv_path)

    for _, row in df.iterrows():
        case = _to_native_case(row)
        transaction_id = case["transaction_id"]

        if audit.has_been_executed(transaction_id, db_path=db_path):
            print(f"{transaction_id}: already executed, skipping")
            continue

        classification = classify_case(case)
        audit.record_classification(case, classification, db_path=db_path)

        # Real prior-charge history for this customer, so the
        # one-charge-per-customer-per-day guardrail actually has something to
        # check. Passing nothing here would silently make that guardrail a
        # permanent no-op.
        attempt_history = audit.get_customer_attempt_history(
            case["customer_id"], db_path=db_path, exclude_transaction_id=transaction_id
        )

        decision = decide(case, classification, attempt_history=attempt_history)
        audit.record_decision(decision, db_path=db_path)

        result = execute(case, classification, decision, db_path=db_path)
        print(f"{transaction_id}: {classification.cause} -> {decision.action} -> {result.status}")

        if decision.action in REAL_API_ACTIONS:
            time.sleep(RATE_LIMIT_DELAY_SECONDS)

    audit.export_audit_csv(db_path=db_path)
    print("Wrote data/audit_trail.csv")


if __name__ == "__main__":
    run()
