"""Tests for src/audit.py. Every test uses tmp_path for db_path so the
real data/audit.db is never touched by pytest.
"""

import sqlite3
from datetime import datetime, timezone

from src import audit
from src.classifier import ClassificationResult
from src.policy import PolicyDecision


def _case(transaction_id="pay_test000000"):
    return {
        "transaction_id": transaction_id,
        "customer_id": "cust_test0000",
        "amount": 99900,
        "currency": "INR",
        "created_at": 1786425550,
    }


def _row_count(db_path, transaction_id):
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM audit_log WHERE transaction_id = ?",
            (transaction_id,),
        ).fetchone()[0]


def test_round_trip_record_then_retrieve(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    case = _case()
    classification = ClassificationResult(cause="otp_timeout", path="deterministic")
    decision = PolicyDecision(
        transaction_id=case["transaction_id"],
        cause="otp_timeout",
        action="immediate_retry",
        is_stop=False,
        scheduled_at=1786425550,
    )
    result = audit.ExecutionResult(
        transaction_id=case["transaction_id"],
        status="executed",
        attempted=True,
        reference_id="plink_ABC123",
    )

    audit.record_classification(case, classification, db_path=db_path)
    audit.record_decision(decision, db_path=db_path)
    audit.record_execution(result, db_path=db_path)

    trail = audit.get_audit_trail(case["transaction_id"], db_path=db_path)

    assert "otp_timeout" in trail
    assert "immediate_retry" in trail
    assert "plink_ABC123" in trail
    assert _row_count(db_path, case["transaction_id"]) == 1


# -- display formatting: paise -> rupees, epoch -> readable datetime -------

def test_format_rupees_converts_paise_exactly_once():
    # 99900 paise is Rs 999.00 -- not Rs 99,900 (no conversion) and not
    # Rs 9.99 (double conversion).
    assert audit.format_rupees(99900) == "₹999.00"
    assert audit.format_rupees(999900) == "₹9,999.00"
    assert audit.format_rupees(0) == "₹0.00"


def test_format_rupees_handles_missing_amount():
    assert audit.format_rupees(None) == "unknown amount"


def test_format_timestamp_renders_readable_datetime():
    epoch = int(datetime(2026, 8, 23, 14, 32, tzinfo=timezone.utc).timestamp())

    assert audit.format_timestamp(epoch) == "23 Aug 2026, 14:32"


def test_format_timestamp_handles_missing_timestamp():
    assert audit.format_timestamp(None) == "unknown time"


def test_audit_trail_shows_rupees_and_readable_dates_not_raw_values(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    failed_at = int(datetime(2026, 8, 23, 14, 32, tzinfo=timezone.utc).timestamp())
    case = {
        "transaction_id": "pay_test000000",
        "customer_id": "cust_test0000",
        "amount": 99900,  # paise
        "currency": "INR",
        "created_at": failed_at,
    }
    audit.record_classification(case, ClassificationResult(cause="otp_timeout", path="deterministic"), db_path=db_path)
    audit.record_decision(
        PolicyDecision(
            transaction_id="pay_test000000",
            cause="otp_timeout",
            action="immediate_retry",
            is_stop=False,
            scheduled_at=failed_at,
        ),
        db_path=db_path,
    )

    trail = audit.get_audit_trail("pay_test000000", db_path=db_path)

    assert "₹999.00" in trail
    assert "23 Aug 2026, 14:32" in trail
    # the raw stored forms must not leak into the narrative
    assert "99900" not in trail
    assert str(failed_at) not in trail
    assert "paise" not in trail


def test_get_audit_trail_missing_transaction_returns_message_not_exception(tmp_path):
    db_path = str(tmp_path / "audit_test.db")

    trail = audit.get_audit_trail("pay_never_seen", db_path=db_path)

    assert trail == "No audit record found for pay_never_seen."


# -- has_been_executed reflects real committed rows, not a cache -----------

def test_has_been_executed_false_before_any_record(tmp_path):
    db_path = str(tmp_path / "audit_test.db")

    assert audit.has_been_executed("pay_test000000", db_path=db_path) is False


def test_has_been_executed_still_false_after_only_classification(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    case = _case()
    classification = ClassificationResult(cause="otp_timeout", path="deterministic")

    audit.record_classification(case, classification, db_path=db_path)

    assert audit.has_been_executed(case["transaction_id"], db_path=db_path) is False


def test_has_been_executed_true_after_record_execution(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    case = _case()
    result = audit.ExecutionResult(transaction_id=case["transaction_id"], status="stopped", attempted=False)

    audit.record_execution(result, db_path=db_path)

    assert audit.has_been_executed(case["transaction_id"], db_path=db_path) is True


# -- idempotency: same transaction_id through record_execution twice -------

def test_record_execution_twice_same_transaction_id_yields_one_row(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    transaction_id = "pay_test000000"
    first = audit.ExecutionResult(transaction_id=transaction_id, status="executed", attempted=True, reference_id="plink_ABC123")
    second = audit.ExecutionResult(transaction_id=transaction_id, status="executed", attempted=True, reference_id="plink_ABC123")

    audit.record_execution(first, db_path=db_path)
    audit.record_execution(second, db_path=db_path)

    assert _row_count(db_path, transaction_id) == 1


def test_failed_execution_is_not_terminal_and_stays_eligible_for_retry(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    transaction_id = "pay_test000000"
    failed = audit.ExecutionResult(transaction_id=transaction_id, status="failed", attempted=True, error="Too many requests")

    audit.record_execution(failed, db_path=db_path)

    # A transient failure (rate limit, network blip) must not count as "done"
    # -- the case has to remain eligible for retry on the next run.
    assert audit.has_been_executed(transaction_id, db_path=db_path) is False


def test_executed_row_is_terminal_and_correctly_skipped(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    transaction_id = "pay_test000000"
    executed = audit.ExecutionResult(transaction_id=transaction_id, status="executed", attempted=True, reference_id="plink_ABC123")

    audit.record_execution(executed, db_path=db_path)

    assert audit.has_been_executed(transaction_id, db_path=db_path) is True


def test_skipped_duplicate_does_not_overwrite_real_execution_outcome(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    transaction_id = "pay_test000000"
    real = audit.ExecutionResult(transaction_id=transaction_id, status="executed", attempted=True, reference_id="plink_ABC123")
    duplicate_skip = audit.ExecutionResult(transaction_id=transaction_id, status="skipped_duplicate", attempted=False)

    audit.record_execution(real, db_path=db_path)
    audit.record_execution(duplicate_skip, db_path=db_path)

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT execution_status, execution_reference_id, duplicate_skip_count "
            "FROM audit_log WHERE transaction_id = ?",
            (transaction_id,),
        ).fetchone()

    assert row == ("executed", "plink_ABC123", 1)
    assert _row_count(db_path, transaction_id) == 1
