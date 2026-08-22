"""End-to-end tests for src/run_batch.py.

These drive the real pipeline (classify -> decide -> execute -> record)
over a tiny hand-built CSV, with the Razorpay call faked out via a
monkeypatched executor client. No network, no real audit.db.
"""

import csv
import sqlite3
import types
from datetime import datetime, timezone

import pytest

from src import audit, run_batch

# Two cases for the SAME customer, on the SAME UTC day, both otp_timeout
# (which the deterministic classifier resolves without any LLM call, so
# these tests never touch the Anthropic API).
SAME_DAY_MORNING = int(datetime(2026, 3, 10, 9, 0, tzinfo=timezone.utc).timestamp())
SAME_DAY_AFTERNOON = int(datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc).timestamp())
NEXT_DAY = int(datetime(2026, 3, 11, 9, 0, tzinfo=timezone.utc).timestamp())

COLUMNS = [
    "transaction_id", "customer_id", "amount", "currency", "created_at",
    "payment_method", "mandate_type", "prior_attempt_count",
    "error_code", "error_reason", "error_description", "true_cause",
]


def _row(transaction_id, customer_id, created_at):
    return {
        "transaction_id": transaction_id,
        "customer_id": customer_id,
        "amount": 99900,
        "currency": "INR",
        "created_at": created_at,
        "payment_method": "card",
        "mandate_type": "card_mandate",
        "prior_attempt_count": 0,
        "error_code": "BAD_REQUEST_ERROR",
        "error_reason": "otp_timeout",
        "error_description": "OTP validation timed out.",
        "true_cause": "otp_timeout",
    }


def _write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def no_network(monkeypatch):
    """Fake the Razorpay client and remove the inter-call sleep."""
    created = []

    def _create(data):
        created.append(data)
        return {"id": f"plink_{len(created)}"}

    monkeypatch.setattr(
        "src.executor._build_client",
        lambda: types.SimpleNamespace(payment_link=types.SimpleNamespace(create=_create)),
    )
    monkeypatch.setattr(run_batch.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(audit, "export_audit_csv", lambda **kwargs: None)
    return created


def _statuses(db_path):
    with sqlite3.connect(db_path) as conn:
        return dict(
            conn.execute(
                "SELECT transaction_id, execution_status FROM audit_log ORDER BY transaction_id"
            )
        )


def _stop_reasons(db_path):
    with sqlite3.connect(db_path) as conn:
        return dict(
            conn.execute("SELECT transaction_id, decision_stop_reason FROM audit_log")
        )


def test_second_same_day_charge_for_one_customer_is_stopped(no_network, tmp_path):
    db_path = str(tmp_path / "audit.db")
    csv_path = str(tmp_path / "batch.csv")
    _write_csv(csv_path, [
        _row("pay_first", "cust_shared", SAME_DAY_MORNING),
        _row("pay_second", "cust_shared", SAME_DAY_AFTERNOON),
    ])

    run_batch.run(csv_path=csv_path, db_path=db_path)

    statuses = _statuses(db_path)
    assert statuses["pay_first"] == "executed"
    assert statuses["pay_second"] == "stopped"
    assert _stop_reasons(db_path)["pay_second"] == "daily_attempt_limit_reached"

    # Only ONE real Razorpay call was made across both cases.
    assert len(no_network) == 1


def test_same_customer_on_different_days_both_proceed(no_network, tmp_path):
    db_path = str(tmp_path / "audit.db")
    csv_path = str(tmp_path / "batch.csv")
    _write_csv(csv_path, [
        _row("pay_day1", "cust_shared", SAME_DAY_MORNING),
        _row("pay_day2", "cust_shared", NEXT_DAY),
    ])

    run_batch.run(csv_path=csv_path, db_path=db_path)

    statuses = _statuses(db_path)
    assert statuses["pay_day1"] == "executed"
    assert statuses["pay_day2"] == "executed"
    assert len(no_network) == 2


def test_different_customers_same_day_both_proceed(no_network, tmp_path):
    db_path = str(tmp_path / "audit.db")
    csv_path = str(tmp_path / "batch.csv")
    _write_csv(csv_path, [
        _row("pay_a", "cust_a", SAME_DAY_MORNING),
        _row("pay_b", "cust_b", SAME_DAY_AFTERNOON),
    ])

    run_batch.run(csv_path=csv_path, db_path=db_path)

    statuses = _statuses(db_path)
    assert statuses["pay_a"] == "executed"
    assert statuses["pay_b"] == "executed"
    assert len(no_network) == 2


# -- the history query itself ------------------------------------------------

def test_attempt_history_counts_only_real_executed_charges(tmp_path):
    db_path = str(tmp_path / "audit.db")

    def seed(transaction_id, action, status, created_at=SAME_DAY_MORNING):
        case = {
            "transaction_id": transaction_id,
            "customer_id": "cust_shared",
            "amount": 99900,
            "currency": "INR",
            "created_at": created_at,
        }
        from src.classifier import ClassificationResult
        from src.policy import PolicyDecision

        audit.record_classification(case, ClassificationResult(cause="otp_timeout", path="deterministic"), db_path=db_path)
        audit.record_decision(
            PolicyDecision(transaction_id=transaction_id, cause="otp_timeout", action=action, is_stop=False),
            db_path=db_path,
        )
        audit.record_execution(
            audit.ExecutionResult(transaction_id=transaction_id, status=status, attempted=True),
            db_path=db_path,
        )

    seed("pay_charge", "immediate_retry", "executed")       # counts
    seed("pay_notify", "send_update_card_link", "simulated")  # notification, not a charge
    seed("pay_failed", "single_retry", "failed")              # errored before any charge existed
    seed("pay_sched", "delay_retry", "scheduled")             # never fired

    history = audit.get_customer_attempt_history("cust_shared", db_path=db_path)

    assert history == [SAME_DAY_MORNING]


def test_attempt_history_excludes_the_case_being_evaluated(tmp_path):
    db_path = str(tmp_path / "audit.db")
    case = {
        "transaction_id": "pay_self",
        "customer_id": "cust_shared",
        "amount": 99900,
        "currency": "INR",
        "created_at": SAME_DAY_MORNING,
    }
    from src.classifier import ClassificationResult
    from src.policy import PolicyDecision

    audit.record_classification(case, ClassificationResult(cause="otp_timeout", path="deterministic"), db_path=db_path)
    audit.record_decision(
        PolicyDecision(transaction_id="pay_self", cause="otp_timeout", action="immediate_retry", is_stop=False),
        db_path=db_path,
    )
    audit.record_execution(
        audit.ExecutionResult(transaction_id="pay_self", status="executed", attempted=True),
        db_path=db_path,
    )

    assert audit.get_customer_attempt_history("cust_shared", db_path=db_path) == [SAME_DAY_MORNING]
    assert audit.get_customer_attempt_history(
        "cust_shared", db_path=db_path, exclude_transaction_id="pay_self"
    ) == []


def test_attempt_history_empty_for_unknown_customer(tmp_path):
    db_path = str(tmp_path / "audit.db")

    assert audit.get_customer_attempt_history("cust_nobody", db_path=db_path) == []
