"""Deterministic cause -> intervention policy for failed recurring payments.

No LLM call anywhere in this file -- see CLAUDE.md: "No freeform LLM
decision-making here -- this step must be deterministic and auditable."

decide() evaluates, in this exact order:

1. cause validity -- classify_case() (src/classifier.py) guarantees a
   cause is always one of KNOWN_CAUSES, never "unknown". This file
   re-checks that guarantee anyway and raises loudly if it's ever
   violated, rather than silently defaulting to some action.
2. mandate_revoked -- an unconditional, immediate STOP. Checked before
   every other guardrail so it overrides them even in cases where those
   guardrails would otherwise have allowed an action.
3. the two STOP-producing guardrails (max total attempts, one attempt per
   customer per day) -- checked before the cause table is ever consulted,
   so a guardrail always wins over what the cause table would have said.
4. only if nothing above fired: look up the action + base schedule offset
   from ACTION_TABLE, then apply the quiet-hours guardrail to push the
   scheduled time to the next allowed window if needed.

ACTION_TABLE is kept as one flat dict-of-dicts (per CLAUDE.md's coding
conventions) specifically so "what action follows what cause" is readable
without reading the function body.
"""

from dataclasses import dataclass
from datetime import datetime, time as dt_time, timedelta, timezone
from typing import Optional, Sequence

from src.classifier import KNOWN_CAUSES

MAX_TOTAL_ATTEMPTS = 3  # "Max 3 total retry attempts per case, ever." -- CLAUDE.md

# Quiet hours: no contact/retry 9pm-8am. We only have a UTC created_at
# timestamp in the synthetic batch (no per-customer timezone), so this is
# evaluated in UTC -- a known simplification, not a claim about any real
# customer's local quiet hours.
QUIET_HOURS_START_HOUR = 21
QUIET_HOURS_END_HOUR = 8

ACTION_TABLE = {
    "insufficient_funds": {
        "action": "delay_retry",
        # "Delay retry to next likely payday window" -- we have no real
        # payday signal in the synthetic data, so a flat 3-day delay
        # stands in for it. Documented simplification, not a real payday model.
        "offset_seconds": 3 * 24 * 3600,
        "tone": None,
        "is_stop": False,
        "stop_reason": None,
    },
    "issuer_downtime": {
        "action": "single_retry",
        "offset_seconds": 4 * 3600,  # "retry once after a few hours"
        "tone": "soft",  # not the customer's fault -- softest messaging
        "is_stop": False,
        "stop_reason": None,
    },
    "expired_card": {
        "action": "send_update_card_link",
        "offset_seconds": 0,  # no retry -- this fires right away, it's not a charge attempt
        "tone": None,
        "is_stop": False,
        "stop_reason": None,
    },
    "otp_timeout": {
        "action": "immediate_retry",
        "offset_seconds": 0,
        "tone": None,
        "is_stop": False,
        "stop_reason": None,
    },
    "mandate_revoked": {
        "action": "stop",
        "offset_seconds": None,
        "tone": None,
        "is_stop": True,
        "stop_reason": "mandate_revoked",
    },
}


@dataclass
class PolicyDecision:
    transaction_id: str
    cause: str
    action: str
    is_stop: bool
    stop_reason: Optional[str] = None
    scheduled_at: Optional[int] = None
    tone: Optional[str] = None


def _same_utc_day(timestamp_a, timestamp_b):
    day_a = datetime.fromtimestamp(timestamp_a, tz=timezone.utc).date()
    day_b = datetime.fromtimestamp(timestamp_b, tz=timezone.utc).date()
    return day_a == day_b


def _already_attempted_today(attempt_history, now):
    return any(_same_utc_day(past_attempt, now) for past_attempt in attempt_history)


def _apply_quiet_hours(scheduled_at):
    dt = datetime.fromtimestamp(scheduled_at, tz=timezone.utc)
    in_quiet_hours = dt.hour >= QUIET_HOURS_START_HOUR or dt.hour < QUIET_HOURS_END_HOUR
    if not in_quiet_hours:
        return scheduled_at

    next_date = dt.date() if dt.hour < QUIET_HOURS_END_HOUR else dt.date() + timedelta(days=1)
    pushed = datetime.combine(next_date, dt_time(QUIET_HOURS_END_HOUR, 0), tzinfo=timezone.utc)
    return int(pushed.timestamp())


def decide(case, classification, attempt_history: Optional[Sequence[int]] = None, now: Optional[int] = None):
    """Decide the bounded recovery action for one case.

    `case` is a dict-like row with at least transaction_id, created_at,
    and prior_attempt_count. `classification` is the ClassificationResult
    from src/classifier.py. `attempt_history` is the customer's prior
    attempt timestamps for this case (used for the daily-attempt
    guardrail) -- defaults to no known history. `now` defaults to the
    case's created_at and exists mainly so tests can control quiet-hours
    behavior precisely.
    """
    cause = classification.cause
    if cause not in ACTION_TABLE:
        raise ValueError(
            f"No policy entry for cause {cause!r} -- policy.py must never "
            "receive a cause outside src.classifier.KNOWN_CAUSES."
        )
    assert cause in KNOWN_CAUSES  # ACTION_TABLE and KNOWN_CAUSES must stay in lockstep

    transaction_id = case["transaction_id"]
    now = case["created_at"] if now is None else now
    attempt_history = attempt_history or []

    entry = ACTION_TABLE[cause]

    if entry["is_stop"]:
        return PolicyDecision(
            transaction_id=transaction_id,
            cause=cause,
            action="stop",
            is_stop=True,
            stop_reason=entry["stop_reason"],
        )

    if case["prior_attempt_count"] >= MAX_TOTAL_ATTEMPTS:
        return PolicyDecision(
            transaction_id=transaction_id,
            cause=cause,
            action="stop",
            is_stop=True,
            stop_reason="max_retries_exceeded",
        )

    if _already_attempted_today(attempt_history, now):
        return PolicyDecision(
            transaction_id=transaction_id,
            cause=cause,
            action="stop",
            is_stop=True,
            stop_reason="daily_attempt_limit_reached",
        )

    scheduled_at = _apply_quiet_hours(now + entry["offset_seconds"])

    return PolicyDecision(
        transaction_id=transaction_id,
        cause=cause,
        action=entry["action"],
        is_stop=False,
        scheduled_at=scheduled_at,
        tone=entry["tone"],
    )
