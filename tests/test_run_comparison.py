"""Tests for metrics/run_comparison.py.

Uses a tiny hand-built audit.db + matching CSV (via tmp_path) rather than
the repo's real data/audit.db -- this also proves the comparison works
correctly on a small/partial case set, not just the eventual full batch.
"""

import csv

import pytest

from metrics.run_comparison import compute_comparison
from src import audit
from src.classifier import ClassificationResult
from src.policy import PolicyDecision


def _seed_case(db_path, transaction_id, amount, cause, action, execution_status, is_stop=False, reference_id=None):
    case = {
        "transaction_id": transaction_id,
        "customer_id": "cust_test0000",
        "amount": amount,
        "currency": "INR",
        "created_at": 1786425550,
    }
    audit.record_classification(case, ClassificationResult(cause=cause, path="deterministic"), db_path=db_path)
    audit.record_decision(
        PolicyDecision(transaction_id=transaction_id, cause=cause, action=action, is_stop=is_stop, scheduled_at=1786425550),
        db_path=db_path,
    )
    audit.record_execution(
        audit.ExecutionResult(transaction_id=transaction_id, status=execution_status, attempted=not is_stop, reference_id=reference_id),
        db_path=db_path,
    )


def _write_true_causes_csv(path, rows):
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["transaction_id", "true_cause"])
        for transaction_id, true_cause in rows:
            writer.writerow([transaction_id, true_cause])


def test_compute_comparison_on_empty_audit_trail_returns_zeros(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    csv_path = str(tmp_path / "batch.csv")
    _write_true_causes_csv(csv_path, [])

    result = compute_comparison(db_path=db_path, csv_path=csv_path)

    assert result.case_count == 0
    assert result.real_recovered_rupees == 0.0
    assert result.baseline_recovered_rupees == 0.0
    assert result.delta_rupees == 0.0
    assert result.real_retry_attempts == 0
    assert result.baseline_retry_attempts == 0


def test_amounts_are_converted_from_paise_to_rupees_exactly_once(tmp_path):
    # A single case worth 99900 paise = Rs 999.00, issuer_downtime + a real
    # executed retry (probability 0.70) => Rs 699.30 recovered.
    # Guards both failure modes: Rs 69,930.00 would mean paise were summed
    # as if they were rupees (no conversion), Rs 6.99 would mean the
    # conversion was applied twice.
    db_path = str(tmp_path / "audit_test.db")
    csv_path = str(tmp_path / "batch.csv")

    _seed_case(db_path, "pay_A", amount=99900, cause="issuer_downtime", action="single_retry", execution_status="executed", reference_id="plink_A")
    _write_true_causes_csv(csv_path, [("pay_A", "issuer_downtime")])

    result = compute_comparison(db_path=db_path, csv_path=csv_path)

    assert result.real_recovered_rupees == pytest.approx(699.30)
    assert result.baseline_recovered_rupees == pytest.approx(699.30)


def test_compute_comparison_math_across_three_cases(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    csv_path = str(tmp_path / "batch.csv")

    # Case A: correctly diagnosed, real retry succeeds.
    _seed_case(db_path, "pay_A", amount=100000, cause="issuer_downtime", action="single_retry", execution_status="executed", reference_id="plink_A")
    # Case B: mandate_revoked, correctly stopped -- 0 real recovery.
    _seed_case(db_path, "pay_B", amount=50000, cause="mandate_revoked", action="stop", execution_status="stopped", is_stop=True)
    # Case C: a guardrail forced a stop despite an otp_timeout diagnosis --
    # real recovery must be 0 (structural), baseline still blindly retries it.
    _seed_case(db_path, "pay_C", amount=20000, cause="otp_timeout", action="stop", execution_status="stopped", is_stop=True)

    _write_true_causes_csv(
        csv_path,
        [
            ("pay_A", "issuer_downtime"),
            ("pay_B", "mandate_revoked"),
            ("pay_C", "otp_timeout"),
        ],
    )

    result = compute_comparison(db_path=db_path, csv_path=csv_path)

    assert result.case_count == 3
    # Real: 1000*0.70 + 500*0 + 200*0 = 700
    assert result.real_recovered_rupees == pytest.approx(700.0)
    # Baseline: 1000*0.70 + 500*0 + 200*0.60 = 700 + 0 + 120 = 820
    assert result.baseline_recovered_rupees == pytest.approx(820.0)
    assert result.delta_rupees == pytest.approx(700.0 - 820.0)
    assert result.real_retry_attempts == 1  # only case A used a real retry action
    assert result.baseline_retry_attempts == 9  # 3 cases * 3 blind attempts each
