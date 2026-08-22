"""Hybrid root-cause classifier for failed recurring payments.

Deterministic lookup handles the common case: a known Razorpay-shaped
`error_reason`, optionally disambiguated by `error_description` when the
same reason code is genuinely shared across causes (see
AMBIGUOUS_REASON_DISAMBIGUATION -- verified against the actual generator
output in data/synthetic_batch.csv, where `payment_declined` and
`payment_failed` each appear under two different true causes).

Anything left over -- a reason we don't recognize at all, or an ambiguous
reason whose description doesn't match any known disambiguator -- falls
back to a single Anthropic API call (ANTHROPIC_API_KEY from .env, cheap
sonnet-tier model since this is a high-volume fallback path). The LLM is
only allowed to route into one of the five actionable causes (never
"unknown" itself), per CLAUDE.md: "Route to nearest matching known
policy; log LLM's reasoning in audit trail."

Every call to classify_case() returns which path was used and, for the
LLM path, the model's reasoning text -- both are required by the audit
trail (src/audit.py), so callers must not discard them.
"""

import os
from dataclasses import dataclass
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

KNOWN_CAUSES = [
    "insufficient_funds",
    "issuer_downtime",
    "expired_card",
    "otp_timeout",
    "mandate_revoked",
]

DEFAULT_MODEL = os.getenv("ANTHROPIC_CLASSIFIER_MODEL", "claude-sonnet-5")

# error_reason -> cause, for reasons that only ever mean one thing.
UNAMBIGUOUS_REASON_TO_CAUSE = {
    "insufficient_funds": "insufficient_funds",
    "issuer_unavailable": "issuer_downtime",
    "gateway_timeout": "issuer_downtime",
    "card_expired": "expired_card",
    "card_verification_failed": "expired_card",
    "otp_timeout": "otp_timeout",
    "authentication_failed": "otp_timeout",
    "mandate_cancelled": "mandate_revoked",
    "mandate_revoked_by_customer": "mandate_revoked",
}

# error_reason -> [(description substring, cause), ...] for reasons that
# are shared across causes. Resolved deterministically only if exactly one
# substring matches; otherwise falls back to the LLM.
AMBIGUOUS_REASON_DISAMBIGUATION = {
    "payment_declined": (
        ("issuing bank", "insufficient_funds"),
        ("authentication", "otp_timeout"),
    ),
    "payment_failed": (
        ("temporary issue", "issuer_downtime"),
        ("recurring payment instruction", "mandate_revoked"),
    ),
}


@dataclass
class ClassificationResult:
    cause: str
    path: str  # "deterministic" or "llm"
    reasoning: Optional[str] = None  # populated only for the llm path


def _deterministic_lookup(error_reason, error_description):
    if error_reason in UNAMBIGUOUS_REASON_TO_CAUSE:
        return UNAMBIGUOUS_REASON_TO_CAUSE[error_reason]

    if error_reason in AMBIGUOUS_REASON_DISAMBIGUATION:
        description = (error_description or "").lower()
        matches = {
            cause
            for substring, cause in AMBIGUOUS_REASON_DISAMBIGUATION[error_reason]
            if substring in description
        }
        if len(matches) == 1:
            return matches.pop()

    return None


def _build_prompt(case):
    return (
        "A recurring payment failed. Classify the root cause into exactly "
        "one of these five categories, choosing the nearest match even if "
        "the fit isn't perfect:\n"
        f"{', '.join(KNOWN_CAUSES)}\n\n"
        "Case details:\n"
        f"- error_code: {case.get('error_code')}\n"
        f"- error_reason: {case.get('error_reason')}\n"
        f"- error_description: {case.get('error_description')}\n"
        f"- payment_method: {case.get('payment_method')}\n"
        f"- prior_attempt_count: {case.get('prior_attempt_count')}\n\n"
        "Respond in exactly this format, nothing else:\n"
        "CAUSE: <one of the five category names above>\n"
        "REASONING: <one or two sentences explaining the choice>"
    )


def _parse_llm_response(text):
    cause = None
    reasoning = None

    for line in text.splitlines():
        stripped = line.strip()
        if cause is None and stripped.upper().startswith("CAUSE:"):
            candidate = stripped.split(":", 1)[1].strip().lower().replace(" ", "_")
            if candidate in KNOWN_CAUSES:
                cause = candidate
        if reasoning is None and stripped.upper().startswith("REASONING:"):
            reasoning = stripped.split(":", 1)[1].strip()

    if cause is None:
        lowered = text.lower()
        for known_cause in KNOWN_CAUSES:
            if known_cause in lowered:
                cause = known_cause
                break

    if cause is None:
        raise ValueError(f"LLM response did not contain a recognizable cause: {text!r}")

    if reasoning is None:
        reasoning = text.strip()

    return cause, reasoning


def _classify_with_llm(case, client=None):
    if client is None:
        import anthropic

        client = anthropic.Anthropic()

    try:
        response = client.messages.create(
            model=DEFAULT_MODEL,
            max_tokens=300,
            messages=[{"role": "user", "content": _build_prompt(case)}],
        )
    except Exception as exc:
        raise ValueError(
            f"Anthropic API call failed classifying case {case.get('transaction_id')!r}: {exc}"
        ) from exc

    text = response.content[0].text
    return _parse_llm_response(text)


def classify_case(case, client=None):
    """Classify a single failed-payment case (a dict-like row).

    `client` is an optional pre-built Anthropic client -- tests pass a
    fake one to avoid hitting the real API. Left unset, a real client is
    only constructed (and ANTHROPIC_API_KEY only needed) when the
    deterministic path can't resolve the case.
    """
    error_reason = case.get("error_reason", "")
    error_description = case.get("error_description", "")

    cause = _deterministic_lookup(error_reason, error_description)
    if cause is not None:
        return ClassificationResult(cause=cause, path="deterministic")

    cause, reasoning = _classify_with_llm(case, client=client)
    return ClassificationResult(cause=cause, path="llm", reasoning=reasoning)
