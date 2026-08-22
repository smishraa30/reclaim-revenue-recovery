"""Tests for src/outcomes.py -- the fixed outcome-probability model."""

import pytest

from src.outcomes import expected_recovery_probability


# -- documented real-policy probabilities -----------------------------------

@pytest.mark.parametrize(
    "cause,action,expected",
    [
        ("issuer_downtime", "single_retry", 0.70),
        ("otp_timeout", "immediate_retry", 0.60),
        ("expired_card", "send_update_card_link", 0.20),
        ("insufficient_funds", "delay_retry", 0.00),
        ("mandate_revoked", "stop", 0.00),
    ],
)
def test_real_policy_probabilities_match_registered_values(cause, action, expected):
    assert expected_recovery_probability(cause, action) == expected


# -- documented baseline (blind_retry) probabilities -------------------------

@pytest.mark.parametrize(
    "true_cause,expected",
    [
        ("issuer_downtime", 0.70),
        ("otp_timeout", 0.60),
        ("expired_card", 0.00),
        ("insufficient_funds", 0.15),
        ("mandate_revoked", 0.00),
        ("unknown", 0.10),
    ],
)
def test_baseline_blind_retry_probabilities_match_registered_values(true_cause, expected):
    assert expected_recovery_probability(true_cause, "blind_retry") == expected


def test_baseline_and_real_policy_agree_where_action_is_mechanically_identical():
    # Fairness rule: same mechanical action -> same odds, for both causes
    # where baseline's blind retry is literally the same action as the
    # real policy's targeted retry.
    assert expected_recovery_probability("issuer_downtime", "single_retry") == expected_recovery_probability(
        "issuer_downtime", "blind_retry"
    )
    assert expected_recovery_probability("otp_timeout", "immediate_retry") == expected_recovery_probability(
        "otp_timeout", "blind_retry"
    )


# -- structural zero: nothing was successfully attempted ---------------------

@pytest.mark.parametrize("execution_status", ["stopped", "scheduled", "failed"])
def test_structural_zero_statuses_override_table_regardless_of_cause(execution_status):
    # issuer_downtime/single_retry is registered at 0.70 -- but if nothing
    # was actually attempted (guardrail stop, still-scheduled, or a failed
    # API call), the real recovery must be 0 regardless of the table.
    result = expected_recovery_probability("issuer_downtime", "single_retry", execution_status=execution_status)

    assert result == 0.0


def test_executed_status_consults_the_table_normally():
    result = expected_recovery_probability("issuer_downtime", "single_retry", execution_status="executed")

    assert result == 0.70


def test_simulated_status_consults_the_table_normally():
    result = expected_recovery_probability("expired_card", "send_update_card_link", execution_status="simulated")

    assert result == 0.20


# -- unregistered combination: raise, never silently guess -------------------

def test_unregistered_combination_raises():
    with pytest.raises(ValueError):
        expected_recovery_probability("insufficient_funds", "immediate_retry")


def test_unregistered_cause_raises():
    with pytest.raises(ValueError):
        expected_recovery_probability("totally_made_up_cause", "single_retry")
