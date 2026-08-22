"""Fixed, pre-registered outcome-probability model.

There are no real customers in Razorpay test mode, so "did this action
actually recover the payment" has to be simulated. Every number below is a
FIXED ASSUMPTION, set before seeing any batch results, and MUST NOT be
adjusted afterward to change the headline ₹ number -- that would make the
whole comparison meaningless. If a number turns out to look wrong once
real results are in, that's a note for CHALLENGES.md, not a quiet edit
here.

Two groups of rows, both drawing from the same table (so the real policy
and the naive baseline are judged by the same yardstick -- see
src/baseline.py):

1. Real (smart) policy actions, keyed by (classification_cause,
   decision_action) -- the cause/action actually recorded in the audit
   trail for that case.
2. Naive baseline, keyed by (true_cause, "blind_retry") -- baseline never
   diagnoses anything, so true_cause (ground truth from
   data/synthetic_batch.csv) is the only cause label available to it, and
   is also what the real-world outcome actually depends on.

Where baseline takes the mechanically same action as the real policy (a
retry, for issuer_downtime/otp_timeout), it gets the identical odds --
per the project's explicit fairness rule: baseline should do worse
because it makes worse *decisions*, never because we quietly rigged its
odds. It only differs where the action itself is genuinely different:
expired_card (blind retry vs. a card-update link), insufficient_funds
(immediate same-day blind retry vs. a deliberate multi-day delay), and
mandate_revoked (blind retry vs. an unconditional stop) -- see the
per-row comments below for the reasoning behind each of those.
"""

OUTCOME_PROBABILITIES = {
    # -- Real policy: cause correctly diagnosed, action chosen deliberately --
    # Issuer/bank downtime is not the customer's fault -- once the issuer's
    # systems are back up, a retry is usually all it takes.
    ("issuer_downtime", "single_retry"): 0.70,
    # OTP/3DS timeouts are often just a slow customer on the first attempt;
    # a prompt retry succeeds most of the time.
    ("otp_timeout", "immediate_retry"): 0.60,
    # Sending an update-card link requires the customer to act -- most
    # don't, but a meaningful minority do.
    ("expired_card", "send_update_card_link"): 0.20,
    # Explicitly 0 for THIS batch run: the delayed retry is only ever
    # *scheduled* (see execution_status == "scheduled"), never actually
    # fired within the run window, so no recovery can be claimed for it
    # here. Not a claim that a real payday-timed retry would fail --
    # scoped narrowly to what this run window can honestly measure.
    ("insufficient_funds", "delay_retry"): 0.00,
    # A stopped case has no action taken at all -- structurally 0, not a
    # judgment call. (Also covered generically for any cause by
    # STRUCTURAL_ZERO_STATUSES below, since a guardrail can force "stop"
    # for any cause, not just mandate_revoked.)
    ("mandate_revoked", "stop"): 0.00,

    # -- Naive baseline: retries every case blindly, immediately, same day,
    # no diagnosis. Keyed by true_cause since that's the only label baseline
    # has (and the one the real-world outcome actually depends on).
    # Mechanically the identical action as the real policy's targeted
    # retry -- same odds, per the fairness rule above.
    ("issuer_downtime", "blind_retry"): 0.70,
    ("otp_timeout", "blind_retry"): 0.60,
    # An expired card cannot be charged by retrying -- that's not a low
    # probability, it's a certainty. Genuinely 0, not a discount.
    ("expired_card", "blind_retry"): 0.00,
    # Baseline retries immediately, same day -- unlike the real policy's
    # deliberate multi-day payday wait, most of these won't have resolved
    # within hours. A modest fraction of "insufficient funds" declines are
    # timing/settlement-lag artifacts rather than a genuinely empty
    # account, so a same-day blind retry occasionally clears -- kept low,
    # not zero.
    ("insufficient_funds", "blind_retry"): 0.15,
    # A revoked/cancelled mandate cannot be charged by any retry, by any
    # policy -- mirrors real NPCI/UPI Autopay rail behavior. Certainty, not
    # a probability.
    ("mandate_revoked", "blind_retry"): 0.00,
    # Synthetic "unknown" cases skew toward hard acquirer-level declines
    # (risk blocks, unmapped codes) rather than transient issues in this
    # batch's generator (see data/generate_batch.py) -- kept conservative
    # rather than assumed to behave like issuer downtime.
    ("unknown", "blind_retry"): 0.10,
}

# Execution outcomes where nothing was successfully attempted -- structurally
# 0 recovery regardless of what OUTCOME_PROBABILITIES says for that
# cause/action, and regardless of cause (a guardrail-triggered stop carries
# whatever cause was diagnosed, not just mandate_revoked).
STRUCTURAL_ZERO_EXECUTION_STATUSES = {"stopped", "scheduled", "failed"}


def expected_recovery_probability(cause, action, execution_status=None):
    """Look up the recovery probability for one case's cause+action.

    `execution_status`, when given, short-circuits to 0.0 for any status
    in STRUCTURAL_ZERO_EXECUTION_STATUSES -- a stopped, merely-scheduled,
    or failed action recovered nothing, no matter what the table says.
    Pass None (the baseline simulation's case -- nothing was "executed" in
    the audit-log sense) to always consult the table.

    Raises ValueError for any (cause, action) pair not explicitly
    registered above -- never silently guesses a probability.
    """
    if execution_status is not None and execution_status in STRUCTURAL_ZERO_EXECUTION_STATUSES:
        return 0.0

    key = (cause, action)
    if key not in OUTCOME_PROBABILITIES:
        raise ValueError(f"No outcome probability registered for cause={cause!r}, action={action!r}")
    return OUTCOME_PROBABILITIES[key]
