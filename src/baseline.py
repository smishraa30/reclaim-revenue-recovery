"""Naive baseline policy: retry every case blindly, 3x, same day, no
diagnosis, no cause-based differentiation.

Exists purely as the comparison point for the real policy in
metrics/run_comparison.py -- per CLAUDE.md's "Baseline" section, the delta
between this and the real policy (in ₹ and in attempts used) is the single
most important artifact in the project.

Applies the SAME outcome-probability model (src/outcomes.py) as the real
policy, for fairness: where this takes the exact same mechanical action as
the real policy (a retry, for issuer_downtime/otp_timeout), it gets the
exact same odds. It only does worse where it's actually making a worse
decision -- retrying an expired card or a revoked mandate, or retrying
insufficient-funds cases immediately instead of waiting for a likely
payday -- see outcomes.py for the reasoning behind each number.
"""

from dataclasses import dataclass

from src import outcomes

BASELINE_ACTION = "blind_retry"
BASELINE_ATTEMPTS_PER_CASE = 3  # "retry every case blindly, 3x, same day"


@dataclass
class BaselineOutcome:
    transaction_id: str
    expected_recovered_rupees: float
    attempts: int


def simulate(transaction_id, true_cause, amount_rupees):
    """Simulate the naive baseline's outcome for one case.

    No stop, no diagnosis, no cause-based differentiation -- every case
    gets the identical blind-retry treatment, including causes (like
    mandate_revoked) the real policy would have stopped immediately.
    Only the *outcome* differs by true cause, because that's a fact about
    the world (does blindly retrying a revoked mandate work? no --
    regardless of whether the policy retrying it "knew" that), not a
    decision this naive policy makes.
    """
    probability = outcomes.expected_recovery_probability(true_cause, BASELINE_ACTION)
    return BaselineOutcome(
        transaction_id=transaction_id,
        expected_recovered_rupees=amount_rupees * probability,
        attempts=BASELINE_ATTEMPTS_PER_CASE,
    )
