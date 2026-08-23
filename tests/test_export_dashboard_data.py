"""Tests for metrics/export_dashboard_data.py -- the static JSON snapshot
that the React frontend reads.

The frontend has no backend, so anything wrong in this file surfaces as a
broken or silently-empty UI. The two things worth pinning are that the
snapshot is valid with zero recorded cases (same requirement
audit.load_dataframe() already carries) and that amounts arrive in rupees,
converted exactly once.
"""

import csv
import json

from metrics import export_dashboard_data
from src import audit
from src.classifier import ClassificationResult
from src.policy import PolicyDecision

# The real batch CSV: only its row count is read, for the "N of 175" label.
CSV_PATH = "data/synthetic_batch.csv"


def _write_batch_csv(tmp_path, transaction_ids, true_cause="otp_timeout"):
    """A stand-in for data/synthetic_batch.csv covering the seeded ids.

    compute_comparison() looks up every audited transaction_id in the batch
    CSV to get the baseline's ground-truth cause, so a case in the audit DB
    with no matching CSV row raises KeyError. Real behaviour worth keeping --
    audit rows only ever come from the batch -- so the tests supply a CSV
    that matches what they seed rather than weakening the lookup.
    """
    path = tmp_path / "batch.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["transaction_id", "true_cause"])
        writer.writeheader()
        for transaction_id in transaction_ids:
            writer.writerow({"transaction_id": transaction_id, "true_cause": true_cause})
    return str(path)


def _seed(db_path, transaction_id="pay_test000001", amount=99900, status="executed"):
    case = {
        "transaction_id": transaction_id,
        "customer_id": "cust_test01",
        "amount": amount,
        "currency": "INR",
        "created_at": 1786425550,
    }
    audit.record_classification(
        case, ClassificationResult(cause="otp_timeout", path="deterministic"), db_path=db_path
    )
    audit.record_decision(
        PolicyDecision(
            transaction_id=transaction_id,
            cause="otp_timeout",
            action="immediate_retry",
            is_stop=False,
        ),
        db_path=db_path,
    )
    audit.record_execution(
        audit.ExecutionResult(
            transaction_id=transaction_id, status=status, attempted=True, reference_id="plink_X"
        ),
        db_path=db_path,
    )


def test_snapshot_is_valid_with_zero_cases(tmp_path):
    snapshot = export_dashboard_data.build_snapshot(
        db_path=str(tmp_path / "empty.db"), csv_path=CSV_PATH
    )

    assert snapshot["cases"] == []
    assert snapshot["cause_breakdown"] == []
    assert snapshot["batch"]["completed"] == 0
    assert snapshot["batch"]["total"] > 0
    assert snapshot["batch"]["is_partial"] is True
    assert snapshot["comparison"]["real_recovered_rupees"] == 0.0
    assert snapshot["comparison"]["delta_rupees"] == 0.0

    # Must still be writable -- an empty run cannot produce invalid JSON.
    json.dumps(snapshot)


def test_amounts_are_exported_in_rupees_not_paise(tmp_path):
    db_path = str(tmp_path / "audit.db")
    _seed(db_path, amount=99900)  # 99900 paise == Rs 999.00
    csv_path = _write_batch_csv(tmp_path, ["pay_test000001"])

    snapshot = export_dashboard_data.build_snapshot(db_path=db_path, csv_path=csv_path)

    assert snapshot["cases"][0]["amount_rupees"] == 999.00
    assert snapshot["cause_breakdown"][0]["total_amount_rupees"] == 999.00


def test_each_case_carries_its_audit_trail_narrative(tmp_path):
    db_path = str(tmp_path / "audit.db")
    _seed(db_path)
    csv_path = _write_batch_csv(tmp_path, ["pay_test000001"])

    case = export_dashboard_data.build_snapshot(db_path=db_path, csv_path=csv_path)["cases"][0]

    # The frontend expands a row using this text alone, with no backend.
    assert "pay_test000001" in case["audit_trail"]
    assert "otp_timeout" in case["audit_trail"]
    assert "₹999.00" in case["audit_trail"]
    assert case["execution_status"] == "executed"


def test_export_writes_json_and_creates_missing_directories(tmp_path):
    db_path = str(tmp_path / "audit.db")
    _seed(db_path)
    csv_path = _write_batch_csv(tmp_path, ["pay_test000001"])
    out_path = tmp_path / "nested" / "dir" / "dashboard.json"

    export_dashboard_data.export(out_path=str(out_path), db_path=db_path, csv_path=csv_path)

    written = json.loads(out_path.read_text(encoding="utf-8"))
    assert written["cases"][0]["transaction_id"] == "pay_test000001"


def test_snapshot_is_fully_json_serializable_from_real_data():
    """pandas hands back numpy scalars and NaN; both break json.dump."""
    snapshot = export_dashboard_data.build_snapshot()

    dumped = json.dumps(snapshot)
    assert "NaN" not in dumped  # would be invalid JSON for the browser
