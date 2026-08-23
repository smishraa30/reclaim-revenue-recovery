"""Tests for src/baseline.py."""

from src.baseline import BASELINE_ATTEMPTS_PER_CASE, simulate


def test_simulate_applies_outcome_model_and_fixed_attempt_count():
    result = simulate("pay_test000000", "issuer_downtime", amount_rupees=1000.0)

    assert result.transaction_id == "pay_test000000"
    assert result.expected_recovered_rupees == 700.0  # 1000 * 0.70
    assert result.attempts == BASELINE_ATTEMPTS_PER_CASE == 3


def test_simulate_mandate_revoked_recovers_nothing_but_still_counts_attempts():
    # No cause-based differentiation -- baseline still "spends" 3 attempts
    # on a case that mechanically can never be recovered.
    result = simulate("pay_test000000", "mandate_revoked", amount_rupees=500.0)

    assert result.expected_recovered_rupees == 0.0
    assert result.attempts == 3


def test_simulate_unknown_true_cause_uses_conservative_probability():
    result = simulate("pay_test000000", "unknown", amount_rupees=1000.0)

    assert result.expected_recovered_rupees == 100.0  # 1000 * 0.10
