"""Audit trail for the recovery pipeline.

SQLite at data/audit.db, one row per transaction_id (not append-only) --
see CLAUDE.md's "Record" stage and the "survives a re-run" requirement on
has_been_executed(). Every record_*() call is an UPSERT that only touches
the columns owned by its pipeline stage, so calling record_decision()
after record_classification() never clobbers the classification columns,
and a duplicate-execution skip never overwrites a real first-run outcome
(see the dedicated duplicate_skip_count/last_duplicate_skip_at columns).

data/audit.db is a generated artifact, but it IS committed -- as a fixture,
so a fresh clone with no API keys can still run the dashboard against real
recorded output. It contains only synthetic cases. export_audit_csv() also
writes data/audit_trail.csv, the human-readable copy a judge can open
without a SQLite tool.
"""

import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

DEFAULT_DB_PATH = "data/audit.db"

# Statuses that mean "this case is done, never touch it again." A transient
# failure (rate limit, network blip) or a delay_retry case still pending its
# out-of-scope scheduler is NOT terminal -- both must remain eligible for
# retry on the next run_batch.py invocation.
TERMINAL_EXECUTION_STATUSES = {"executed", "simulated", "stopped", "skipped_duplicate"}

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS audit_log (
    transaction_id           TEXT PRIMARY KEY,

    customer_id               TEXT,
    amount                     INTEGER,
    currency                   TEXT,
    created_at                 INTEGER,

    classification_cause       TEXT,
    classification_path        TEXT,
    classification_reasoning   TEXT,
    classified_at               INTEGER,

    decision_action              TEXT,
    decision_is_stop              INTEGER,
    decision_stop_reason          TEXT,
    decision_scheduled_at         INTEGER,
    decision_tone                  TEXT,
    decided_at                     INTEGER,

    execution_status                TEXT,
    execution_attempted              INTEGER,
    execution_reference_id           TEXT,
    execution_error                   TEXT,
    executed_at                        INTEGER,

    duplicate_skip_count                INTEGER NOT NULL DEFAULT 0,
    last_duplicate_skip_at              INTEGER
);
"""


@dataclass
class ExecutionResult:
    transaction_id: str
    status: str  # "stopped" | "executed" | "simulated" | "scheduled" | "failed" | "skipped_duplicate"
    attempted: bool
    reference_id: Optional[str] = None
    error: Optional[str] = None


def _connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute(_CREATE_TABLE)
    return conn


def record_classification(case, classification, db_path=DEFAULT_DB_PATH):
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO audit_log (
                transaction_id, customer_id, amount, currency, created_at,
                classification_cause, classification_path, classification_reasoning, classified_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(transaction_id) DO UPDATE SET
                customer_id = excluded.customer_id,
                amount = excluded.amount,
                currency = excluded.currency,
                created_at = excluded.created_at,
                classification_cause = excluded.classification_cause,
                classification_path = excluded.classification_path,
                classification_reasoning = excluded.classification_reasoning,
                classified_at = excluded.classified_at
            """,
            (
                case["transaction_id"],
                case.get("customer_id"),
                case.get("amount"),
                case.get("currency"),
                case.get("created_at"),
                classification.cause,
                classification.path,
                classification.reasoning,
                int(time.time()),
            ),
        )


def record_decision(decision, db_path=DEFAULT_DB_PATH):
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO audit_log (
                transaction_id, decision_action, decision_is_stop, decision_stop_reason,
                decision_scheduled_at, decision_tone, decided_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(transaction_id) DO UPDATE SET
                decision_action = excluded.decision_action,
                decision_is_stop = excluded.decision_is_stop,
                decision_stop_reason = excluded.decision_stop_reason,
                decision_scheduled_at = excluded.decision_scheduled_at,
                decision_tone = excluded.decision_tone,
                decided_at = excluded.decided_at
            """,
            (
                decision.transaction_id,
                decision.action,
                int(decision.is_stop),
                decision.stop_reason,
                decision.scheduled_at,
                decision.tone,
                int(time.time()),
            ),
        )


def record_execution(result, db_path=DEFAULT_DB_PATH):
    with _connect(db_path) as conn:
        if result.status == "skipped_duplicate":
            # Never touch the real outcome columns -- a duplicate call must
            # not be able to destroy the first run's recorded result.
            conn.execute(
                """
                INSERT INTO audit_log (transaction_id, duplicate_skip_count, last_duplicate_skip_at)
                VALUES (?, 1, ?)
                ON CONFLICT(transaction_id) DO UPDATE SET
                    duplicate_skip_count = duplicate_skip_count + 1,
                    last_duplicate_skip_at = excluded.last_duplicate_skip_at
                """,
                (result.transaction_id, int(time.time())),
            )
            return

        conn.execute(
            """
            INSERT INTO audit_log (
                transaction_id, execution_status, execution_attempted,
                execution_reference_id, execution_error, executed_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(transaction_id) DO UPDATE SET
                execution_status = excluded.execution_status,
                execution_attempted = excluded.execution_attempted,
                execution_reference_id = excluded.execution_reference_id,
                execution_error = excluded.execution_error,
                executed_at = excluded.executed_at
            """,
            (
                result.transaction_id,
                result.status,
                int(result.attempted),
                result.reference_id,
                result.error,
                int(time.time()),
            ),
        )


# What counts as a "charge attempt" for the one-per-customer-per-day
# guardrail. CLAUDE.md's wording is "max one *charge* attempt per customer
# per day (mirrors real UPI Autopay constraint)" -- so this is deliberately
# narrower than "any action we took":
#
#   - single_retry / immediate_retry ARE charge attempts: they create a real
#     Razorpay payment link, i.e. an actual attempt to take money.
#   - send_update_card_link is NOT: it's a notification (and a simulated one
#     at that -- Razorpay has no notify endpoint). Asking a customer to
#     update their card never touches the rails, so counting it would
#     wrongly block a genuine charge the same day.
#   - delay_retry is NOT: it is only ever scheduled, never fired (see
#     executor.py), so no charge reaches anyone.
#   - stop is NOT: by definition nothing happened.
#
# Only execution_status == "executed" counts, not "failed". A failed call
# errored before a payment link existed (e.g. the rate limit we hit on
# Day 4), so no charge reached the customer -- and counting it would
# contradict the deliberate decision that transient failures stay
# retryable (see TERMINAL_EXECUTION_STATUSES above).
CHARGE_ATTEMPT_ACTIONS = ("single_retry", "immediate_retry")


def get_customer_attempt_history(customer_id, db_path=DEFAULT_DB_PATH, exclude_transaction_id=None):
    """Business-time timestamps of prior real charge attempts for a customer.

    Returns `created_at` values (not `executed_at`) because policy.decide()
    compares this history against the *case's* business timestamp, not
    wall-clock time -- mixing the two would compare unrelated clocks.

    `exclude_transaction_id` keeps a case from blocking itself when it is
    re-evaluated.
    """
    placeholders = ",".join("?" for _ in CHARGE_ATTEMPT_ACTIONS)
    sql = (
        "SELECT created_at FROM audit_log "
        f"WHERE customer_id = ? AND decision_action IN ({placeholders}) "
        "AND execution_status = 'executed' AND created_at IS NOT NULL"
    )
    params = [customer_id, *CHARGE_ATTEMPT_ACTIONS]

    if exclude_transaction_id is not None:
        sql += " AND transaction_id != ?"
        params.append(exclude_transaction_id)

    with _connect(db_path) as conn:
        return [row[0] for row in conn.execute(sql, params)]


def has_been_executed(transaction_id, db_path=DEFAULT_DB_PATH):
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT execution_status FROM audit_log WHERE transaction_id = ?",
            (transaction_id,),
        ).fetchone()
    return row is not None and row[0] in TERMINAL_EXECUTION_STATUSES


def format_rupees(amount_paise):
    """Paise -> a display string like '₹999.00'.

    The `amount` column is stored in paise (Razorpay's own unit, exactly as
    the API returns and expects it) and is converted to rupees in exactly
    one place per consumer -- here for display, and in
    metrics/run_comparison.py for the ₹ totals. Never convert upstream of
    those, or the numbers end up off by 100x.
    """
    if amount_paise is None:
        return "unknown amount"
    return f"₹{amount_paise / 100:,.2f}"


def format_timestamp(epoch_seconds):
    """Unix epoch (UTC) -> a readable string like '23 Aug 2026, 14:32'."""
    if epoch_seconds is None:
        return "unknown time"
    dt = datetime.fromtimestamp(epoch_seconds, tz=timezone.utc)
    return dt.strftime("%d %b %Y, %H:%M")


_EXECUTION_DESCRIPTIONS = {
    "stopped": lambda row: f"STOPPED ({row['decision_stop_reason']})",
    "executed": lambda row: f"EXECUTED -- created Razorpay payment link {row['execution_reference_id']}.",
    "simulated": lambda row: "SIMULATED -- update-card notification would be sent (Razorpay has no notify-customer API).",
    "scheduled": lambda row: (
        f"SCHEDULED -- retry deferred to {format_timestamp(row['decision_scheduled_at'])}, not fired this run."
    ),
    "failed": lambda row: f"FAILED -- Razorpay error: {row['execution_error']}",
    "skipped_duplicate": lambda row: "SKIPPED -- duplicate execution attempt.",
}


def get_audit_trail(transaction_id, db_path=DEFAULT_DB_PATH):
    with _connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM audit_log WHERE transaction_id = ?",
            (transaction_id,),
        ).fetchone()

    if row is None:
        return f"No audit record found for {transaction_id}."

    lines = [
        f"Transaction {row['transaction_id']} "
        f"(customer {row['customer_id']}, {format_rupees(row['amount'])})",
        f"Failed at {format_timestamp(row['created_at'])}.",
        "",
        f"Classification: {row['classification_cause']} ({row['classification_path']} path)",
    ]
    if row["classification_path"] == "llm" and row["classification_reasoning"]:
        lines.append(f"  Reasoning: {row['classification_reasoning']}")

    lines.append("")
    lines.append(
        f"Decision: {row['decision_action']}, scheduled for {format_timestamp(row['decision_scheduled_at'])}."
    )

    lines.append("")
    describe = _EXECUTION_DESCRIPTIONS.get(row["execution_status"])
    if describe is not None:
        lines.append(f"Execution: {describe(row)}")
    else:
        lines.append("Execution: not yet recorded.")

    if row["duplicate_skip_count"]:
        lines.append(
            f"\n{row['duplicate_skip_count']} duplicate execution attempt(s) suppressed, "
            f"most recently at {format_timestamp(row['last_duplicate_skip_at'])}."
        )

    return "\n".join(lines)


def export_audit_csv(db_path=DEFAULT_DB_PATH, out_path="data/audit_trail.csv"):
    import pandas as pd

    with _connect(db_path) as conn:
        df = pd.read_sql_query("SELECT * FROM audit_log", conn)
    df.to_csv(out_path, index=False)


def load_dataframe(db_path=DEFAULT_DB_PATH):
    """The full audit_log table as a DataFrame -- shared by metrics/run_comparison.py
    and dashboard/app.py so neither hand-rolls its own schema/connection
    logic. Returns an empty (but correctly-shaped) DataFrame if no cases
    have been recorded yet -- callers must handle zero rows, not assume
    the batch has finished."""
    import pandas as pd

    with _connect(db_path) as conn:
        return pd.read_sql_query("SELECT * FROM audit_log", conn)
