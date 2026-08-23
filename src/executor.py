"""Bounded execution of one policy decision, with a full audit trail.

Order of operations (see CLAUDE.md's "Execute" stage and guardrails):

1. Idempotency check via audit.has_been_executed() FIRST, before anything
   else -- a case that's already been executed is never re-touched, and
   Razorpay is never called twice for the same transaction_id.
2. decision.is_stop -- no API call of any kind.
3. A retry action (single_retry / immediate_retry) -- one real call to
   Razorpay's test-mode Payment Links API.
4. send_update_card_link -- Razorpay has no notify-customer endpoint, so
   this is explicitly logged as SIMULATED, never dressed up as a real call.
5. delay_retry (insufficient_funds) -- logged as SCHEDULED, no API call and
   no simulated notification. Actually firing the delayed retry is
   out-of-scope scheduler infrastructure, not this project.

Every branch writes to the audit log before returning -- no silent no-ops.

Scope boundary: this file executes actions and records what happened. It
does NOT simulate or guess whether the customer actually paid -- that's
separate, explicitly-labeled outcome modeling for Day 5's metrics work.
"""

import os
import time

from dotenv import load_dotenv

from src import audit

load_dotenv()

RETRY_ACTIONS = {"single_retry", "immediate_retry"}

# Razorpay's SDK has no dedicated rate-limit exception -- a 429 response's
# error code doesn't match BAD_REQUEST_ERROR/GATEWAY_ERROR/SERVER_ERROR, so
# the client falls through to a plain ServerError(msg). The only way to
# recognize a rate limit is the message text itself. Its own enable_retry()
# only retries connection/timeout errors, never this, so we retry it here.
RATE_LIMIT_MESSAGE_MARKERS = ("too many requests", "rate limit")
MAX_RATE_LIMIT_ATTEMPTS = 3
INITIAL_BACKOFF_SECONDS = 2.0


def _build_client():
    import razorpay

    return razorpay.Client(auth=(os.getenv("RAZORPAY_KEY_ID"), os.getenv("RAZORPAY_KEY_SECRET")))


def _is_rate_limit_error(exc):
    message = str(exc).lower()
    return any(marker in message for marker in RATE_LIMIT_MESSAGE_MARKERS)


def _execute_retry(case, decision, client, sleep_fn=time.sleep):
    if client is None:
        client = _build_client()

    payload = {
        "amount": int(case["amount"]),
        "currency": case["currency"],
        "description": f"Retry payment for {case['transaction_id']} ({decision.cause})",
        "reference_id": case["transaction_id"],
    }

    backoff = INITIAL_BACKOFF_SECONDS
    last_error = None

    for attempt in range(1, MAX_RATE_LIMIT_ATTEMPTS + 1):
        try:
            link = client.payment_link.create(payload)
        except Exception as exc:
            # razorpay.errors defines four exception classes with no shared
            # base beyond Exception, and network-layer errors can also
            # surface here. Only a recognized rate-limit is worth retrying --
            # retrying a malformed-request error would just fail identically.
            last_error = exc
            if _is_rate_limit_error(exc) and attempt < MAX_RATE_LIMIT_ATTEMPTS:
                sleep_fn(backoff)
                backoff *= 2
                continue
            return audit.ExecutionResult(
                transaction_id=case["transaction_id"],
                status="failed",
                attempted=True,
                error=str(exc),
            )
        else:
            return audit.ExecutionResult(
                transaction_id=case["transaction_id"],
                status="executed",
                attempted=True,
                reference_id=link["id"],
            )

    return audit.ExecutionResult(
        transaction_id=case["transaction_id"],
        status="failed",
        attempted=True,
        error=str(last_error),
    )


def execute(case, classification, decision, client=None, db_path=audit.DEFAULT_DB_PATH, sleep_fn=time.sleep):
    transaction_id = case["transaction_id"]

    if audit.has_been_executed(transaction_id, db_path=db_path):
        result = audit.ExecutionResult(transaction_id=transaction_id, status="skipped_duplicate", attempted=False)
        audit.record_execution(result, db_path=db_path)
        return result

    if decision.is_stop:
        result = audit.ExecutionResult(transaction_id=transaction_id, status="stopped", attempted=False)
        audit.record_execution(result, db_path=db_path)
        return result

    if decision.action in RETRY_ACTIONS:
        result = _execute_retry(case, decision, client, sleep_fn=sleep_fn)
    elif decision.action == "send_update_card_link":
        result = audit.ExecutionResult(transaction_id=transaction_id, status="simulated", attempted=True)
    elif decision.action == "delay_retry":
        result = audit.ExecutionResult(transaction_id=transaction_id, status="scheduled", attempted=False)
    else:
        raise ValueError(f"executor.py has no handling for action {decision.action!r}")

    audit.record_execution(result, db_path=db_path)
    return result
