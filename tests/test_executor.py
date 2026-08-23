"""Tests for src/executor.py. No real Razorpay calls -- every path that
must not hit the API is tested with a client that fails loudly if called.
"""

import sqlite3
import types

import pytest

from src import audit
from src.classifier import ClassificationResult
from src.executor import execute
from src.policy import PolicyDecision


def _case(transaction_id="pay_test000000"):
    return {
        "transaction_id": transaction_id,
        "customer_id": "cust_test0000",
        "amount": 99900,
        "currency": "INR",
        "created_at": 1786425550,
    }


def _classification(cause="otp_timeout"):
    return ClassificationResult(cause=cause, path="deterministic")


def _decision(**overrides):
    base = dict(
        transaction_id="pay_test000000",
        cause="otp_timeout",
        action="immediate_retry",
        is_stop=False,
        scheduled_at=1786425550,
    )
    base.update(overrides)
    return PolicyDecision(**base)


def _unreachable_client():
    def _boom(**kwargs):
        raise AssertionError("Razorpay should not be called for this path")

    return types.SimpleNamespace(payment_link=types.SimpleNamespace(create=_boom))


def _fake_client(created_link):
    return types.SimpleNamespace(
        payment_link=types.SimpleNamespace(create=lambda data: created_link)
    )


def _row_count(db_path, transaction_id):
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM audit_log WHERE transaction_id = ?",
            (transaction_id,),
        ).fetchone()[0]


# -- stop path ---------------------------------------------------------------

def test_stop_path_makes_no_api_call(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    decision = _decision(action="stop", is_stop=True, stop_reason="mandate_revoked", scheduled_at=None)

    result = execute(_case(), _classification("mandate_revoked"), decision, client=_unreachable_client(), db_path=db_path)

    assert result.status == "stopped"
    assert result.attempted is False
    assert audit.has_been_executed("pay_test000000", db_path=db_path) is True


# -- real API path ------------------------------------------------------------

def test_real_retry_records_reference_id(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    client = _fake_client({"id": "plink_XYZ"})

    result = execute(_case(), _classification("otp_timeout"), _decision(), client=client, db_path=db_path)

    assert result.status == "executed"
    assert result.reference_id == "plink_XYZ"


def test_real_retry_api_failure_is_logged_not_raised(tmp_path):
    db_path = str(tmp_path / "audit_test.db")

    def _boom(data):
        raise RuntimeError("gateway unreachable")

    client = types.SimpleNamespace(payment_link=types.SimpleNamespace(create=_boom))

    result = execute(_case(), _classification("otp_timeout"), _decision(), client=client, db_path=db_path)

    assert result.status == "failed"
    assert result.attempted is True
    assert "gateway unreachable" in result.error


# -- simulated notification path ---------------------------------------------

def test_send_update_card_link_is_simulated_not_real(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    decision = _decision(action="send_update_card_link", scheduled_at=1786425550)

    result = execute(_case(), _classification("expired_card"), decision, client=_unreachable_client(), db_path=db_path)

    assert result.status == "simulated"
    assert result.attempted is True
    assert result.reference_id is None


# -- delay_retry -> scheduled, no API call, no simulated notification -------

def test_delay_retry_is_scheduled_not_executed(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    decision = _decision(action="delay_retry", scheduled_at=1786425550 + 3 * 24 * 3600)

    result = execute(_case(), _classification("insufficient_funds"), decision, client=_unreachable_client(), db_path=db_path)

    assert result.status == "scheduled"
    assert result.attempted is False
    assert result.reference_id is None


# -- unmapped action raises instead of defaulting ----------------------------

def test_unmapped_action_raises(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    decision = _decision(action="do_something_unspecified")

    with pytest.raises(ValueError):
        execute(_case(), _classification("otp_timeout"), decision, client=_unreachable_client(), db_path=db_path)


# -- rate-limit backoff-retry -------------------------------------------

def test_rate_limit_error_retries_and_succeeds_on_second_attempt(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    calls = []
    sleeps = []

    def _create(data):
        calls.append(data)
        if len(calls) == 1:
            raise RuntimeError("Too many requests")
        return {"id": "plink_XYZ"}

    client = types.SimpleNamespace(payment_link=types.SimpleNamespace(create=_create))

    result = execute(
        _case(),
        _classification("otp_timeout"),
        _decision(),
        client=client,
        db_path=db_path,
        sleep_fn=sleeps.append,
    )

    assert len(calls) == 2  # first call hit the rate limit, second succeeded
    assert len(sleeps) == 1  # backed off exactly once, didn't sleep after success
    assert result.status == "executed"
    assert result.reference_id == "plink_XYZ"


def test_non_rate_limit_error_fails_immediately_without_retry(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    calls = []
    sleeps = []

    def _create(data):
        calls.append(data)
        raise RuntimeError("card_expired: invalid request")

    client = types.SimpleNamespace(payment_link=types.SimpleNamespace(create=_create))

    result = execute(
        _case(),
        _classification("otp_timeout"),
        _decision(),
        client=client,
        db_path=db_path,
        sleep_fn=sleeps.append,
    )

    assert len(calls) == 1  # no retry attempted -- retrying wouldn't fix a malformed request
    assert len(sleeps) == 0
    assert result.status == "failed"


# -- duplicate execution: zero API calls, audit stays at one row ------------

def test_running_same_case_twice_makes_zero_second_api_calls_and_one_row(tmp_path):
    db_path = str(tmp_path / "audit_test.db")
    case = _case()
    classification = _classification("otp_timeout")
    decision = _decision()

    first_client = _fake_client({"id": "plink_XYZ"})
    first_result = execute(case, classification, decision, client=first_client, db_path=db_path)
    assert first_result.status == "executed"

    second_result = execute(case, classification, decision, client=_unreachable_client(), db_path=db_path)

    assert second_result.status == "skipped_duplicate"
    assert _row_count(db_path, case["transaction_id"]) == 1
