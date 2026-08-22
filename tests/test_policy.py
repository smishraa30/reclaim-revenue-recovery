"""Tests for src/policy.py. Pure functions, no mocking needed -- no LLM
call exists in this file at all.
"""

from datetime import datetime, timezone

import pytest

from src.classifier import ClassificationResult
from src.policy import MAX_TOTAL_ATTEMPTS, PolicyDecision, decide

# Fixed UTC noon reference instant -- outside quiet hours (9pm-8am) so
# cause-table tests aren't accidentally affected by the quiet-hours guardrail.
NOON_UTC = int(datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc).timestamp())


def _case(prior_attempt_count=0, created_at=NOON_UTC, transaction_id="pay_test000000"):
    return {
        "transaction_id": transaction_id,
        "customer_id": "cust_test0000",
        "created_at": created_at,
        "prior_attempt_count": prior_attempt_count,
    }


def _classification(cause):
    return ClassificationResult(cause=cause, path="deterministic")


# -- one test per cause's correct action -----------------------------------

def test_insufficient_funds_delays_retry_three_days():
    result = decide(_case(), _classification("insufficient_funds"))

    assert result.action == "delay_retry"
    assert result.is_stop is False
    assert result.tone is None
    assert result.scheduled_at == NOON_UTC + 3 * 24 * 3600


def test_issuer_downtime_single_retry_soft_tone():
    result = decide(_case(), _classification("issuer_downtime"))

    assert result.action == "single_retry"
    assert result.is_stop is False
    assert result.tone == "soft"
    assert result.scheduled_at == NOON_UTC + 4 * 3600


def test_expired_card_sends_update_link_no_retry():
    result = decide(_case(), _classification("expired_card"))

    assert result.action == "send_update_card_link"
    assert result.is_stop is False
    assert result.scheduled_at == NOON_UTC


def test_otp_timeout_allows_immediate_retry():
    result = decide(_case(), _classification("otp_timeout"))

    assert result.action == "immediate_retry"
    assert result.is_stop is False
    assert result.scheduled_at == NOON_UTC


def test_mandate_revoked_stops_with_reason_logged():
    result = decide(_case(), _classification("mandate_revoked"))

    assert result.is_stop is True
    assert result.action == "stop"
    assert result.stop_reason == "mandate_revoked"
    assert result.scheduled_at is None


# -- guardrails firing in isolation -----------------------------------------

def test_max_retries_guardrail_stops_regardless_of_cause():
    result = decide(_case(prior_attempt_count=MAX_TOTAL_ATTEMPTS), _classification("otp_timeout"))

    assert result.is_stop is True
    assert result.stop_reason == "max_retries_exceeded"


def test_max_retries_guardrail_does_not_fire_below_threshold():
    result = decide(_case(prior_attempt_count=MAX_TOTAL_ATTEMPTS - 1), _classification("otp_timeout"))

    assert result.is_stop is False
    assert result.action == "immediate_retry"


def test_daily_attempt_guardrail_stops_if_already_attempted_today():
    attempt_earlier_same_day = NOON_UTC - 3600  # 11am same UTC day
    result = decide(
        _case(),
        _classification("otp_timeout"),
        attempt_history=[attempt_earlier_same_day],
    )

    assert result.is_stop is True
    assert result.stop_reason == "daily_attempt_limit_reached"


def test_daily_attempt_guardrail_ignores_attempts_on_other_days():
    attempt_yesterday = NOON_UTC - 24 * 3600
    result = decide(
        _case(),
        _classification("otp_timeout"),
        attempt_history=[attempt_yesterday],
    )

    assert result.is_stop is False
    assert result.action == "immediate_retry"


def test_quiet_hours_guardrail_pushes_late_night_action_to_next_morning():
    late_night = int(datetime(2026, 1, 1, 23, 0, 0, tzinfo=timezone.utc).timestamp())
    result = decide(_case(created_at=late_night), _classification("otp_timeout"))

    expected = int(datetime(2026, 1, 2, 8, 0, 0, tzinfo=timezone.utc).timestamp())
    assert result.is_stop is False
    assert result.scheduled_at == expected


def test_quiet_hours_guardrail_pushes_early_morning_action_to_eight_am_same_day():
    early_morning = int(datetime(2026, 1, 1, 3, 0, 0, tzinfo=timezone.utc).timestamp())
    result = decide(_case(created_at=early_morning), _classification("otp_timeout"))

    expected = int(datetime(2026, 1, 1, 8, 0, 0, tzinfo=timezone.utc).timestamp())
    assert result.scheduled_at == expected


# -- guardrail overriding what the cause table would otherwise have said ---

def test_guardrail_overrides_cause_table_action():
    # insufficient_funds normally delays a retry -- but 3 prior attempts
    # must stop it regardless of what the cause table says.
    result = decide(_case(prior_attempt_count=MAX_TOTAL_ATTEMPTS), _classification("insufficient_funds"))

    assert result.is_stop is True
    assert result.action == "stop"
    assert result.stop_reason == "max_retries_exceeded"


def test_mandate_revoked_overrides_even_when_other_guardrails_would_allow_action():
    # Zero prior attempts, no same-day history -- every other guardrail
    # would allow an action. mandate_revoked must still win.
    result = decide(_case(prior_attempt_count=0), _classification("mandate_revoked"), attempt_history=[])

    assert result.is_stop is True
    assert result.stop_reason == "mandate_revoked"


# -- unknown-cause error case ------------------------------------------------

def test_unmapped_cause_raises_instead_of_defaulting():
    bogus_classification = ClassificationResult(cause="unknown", path="llm", reasoning="n/a")

    with pytest.raises(ValueError):
        decide(_case(), bogus_classification)
