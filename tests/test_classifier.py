"""Tests for src/classifier.py.

No real API calls -- every LLM-path test injects a fake client via the
`client=` parameter on classify_case()/​_classify_with_llm().
"""

import types

import pytest

from src.classifier import (
    KNOWN_CAUSES,
    ClassificationResult,
    _parse_llm_response,
    classify_case,
)


def _case(error_reason, error_description="", **extra):
    base = {
        "error_code": "BAD_REQUEST_ERROR",
        "error_reason": error_reason,
        "error_description": error_description,
        "payment_method": "card",
        "prior_attempt_count": 0,
    }
    base.update(extra)
    return base


def _fake_client(response_text):
    """A fake Anthropic client whose messages.create() returns response_text."""
    message = types.SimpleNamespace(content=[types.SimpleNamespace(text=response_text)])
    messages = types.SimpleNamespace(create=lambda **kwargs: message)
    return types.SimpleNamespace(messages=messages)


def _unreachable_client():
    """A fake client that fails the test if the LLM path is ever hit."""

    def _boom(**kwargs):
        raise AssertionError("LLM should not be called for a deterministic case")

    return types.SimpleNamespace(messages=types.SimpleNamespace(create=_boom))


# -- deterministic mappings: unambiguous error_reason -> cause -----------

UNAMBIGUOUS_CASES = [
    ("insufficient_funds", "insufficient_funds"),
    ("issuer_unavailable", "issuer_downtime"),
    ("gateway_timeout", "issuer_downtime"),
    ("card_expired", "expired_card"),
    ("card_verification_failed", "expired_card"),
    ("otp_timeout", "otp_timeout"),
    ("authentication_failed", "otp_timeout"),
    ("mandate_cancelled", "mandate_revoked"),
    ("mandate_revoked_by_customer", "mandate_revoked"),
]


@pytest.mark.parametrize("error_reason,expected_cause", UNAMBIGUOUS_CASES)
def test_deterministic_unambiguous_mapping(error_reason, expected_cause):
    result = classify_case(_case(error_reason), client=_unreachable_client())

    assert result == ClassificationResult(cause=expected_cause, path="deterministic")


# -- deterministic mappings: ambiguous error_reason, resolved by description --

AMBIGUOUS_CASES = [
    ("payment_declined", "Transaction declined by issuing bank.", "insufficient_funds"),
    ("payment_declined", "Transaction declined during authentication.", "otp_timeout"),
    ("payment_failed", "Transaction could not be completed due to a temporary issue.", "issuer_downtime"),
    ("payment_failed", "The recurring payment instruction is no longer active.", "mandate_revoked"),
]


@pytest.mark.parametrize("error_reason,description,expected_cause", AMBIGUOUS_CASES)
def test_deterministic_ambiguous_reason_resolved_by_description(error_reason, description, expected_cause):
    result = classify_case(_case(error_reason, description), client=_unreachable_client())

    assert result == ClassificationResult(cause=expected_cause, path="deterministic")


# -- LLM fallback path -----------------------------------------------------

def test_llm_fallback_for_unrecognized_reason():
    # "payment_error" is one of the generator's actual unknown-class reasons
    # (data/generate_batch.py) -- it never appears in the deterministic table.
    case = _case("payment_error", "Transaction declined by acquiring bank. Contact your bank for more details.")
    client = _fake_client("CAUSE: issuer_downtime\nREASONING: Acquirer-side decline with no customer fault indicated.")

    result = classify_case(case, client=client)

    assert result.path == "llm"
    assert result.cause == "issuer_downtime"
    assert result.reasoning == "Acquirer-side decline with no customer fault indicated."


def test_case_matching_nothing_falls_back_to_llm():
    # An error_reason absent from every table AND an ambiguous reason whose
    # description matches neither known disambiguator -- both are cases
    # that "match nothing" in the deterministic layer.
    unrecognized = _case("totally_bogus_reason_code", "Some gateway-specific text we've never seen before.")
    ambiguous_no_match = _case("payment_declined", "Something unrelated to either known meaning.")

    client = _fake_client("CAUSE: expired_card\nREASONING: Nearest available match given the ambiguity.")

    for case in (unrecognized, ambiguous_no_match):
        result = classify_case(case, client=client)
        assert result.path == "llm"
        assert result.cause == "expired_card"
        assert result.reasoning == "Nearest available match given the ambiguity."


def test_llm_response_reasoning_is_preserved_verbatim():
    case = _case("risk_check_failed", "Payment blocked by risk engine. Escalate to manual review.")
    client = _fake_client(
        "CAUSE: mandate_revoked\n"
        "REASONING: Risk block pattern most closely resembles a revoked standing instruction."
    )

    result = classify_case(case, client=client)

    assert result.reasoning == "Risk block pattern most closely resembles a revoked standing instruction."


def test_llm_called_with_prompt_and_model():
    case = _case("payment_error", "Transaction declined by acquiring bank.")
    captured = {}

    def _create(**kwargs):
        captured.update(kwargs)
        return types.SimpleNamespace(
            content=[types.SimpleNamespace(text="CAUSE: issuer_downtime\nREASONING: fine.")]
        )

    client = types.SimpleNamespace(messages=types.SimpleNamespace(create=_create))

    classify_case(case, client=client)

    assert captured["model"]
    assert captured["messages"][0]["role"] == "user"
    assert "payment_error" in captured["messages"][0]["content"]


# -- API failure: raise loudly, don't swallow ------------------------------

def test_api_error_raises():
    case = _case("payment_error", "Transaction declined by acquiring bank.")

    def _boom(**kwargs):
        raise RuntimeError("credit balance too low")

    client = types.SimpleNamespace(messages=types.SimpleNamespace(create=_boom))

    with pytest.raises(ValueError):
        classify_case(case, client=client)


# -- response parsing edge cases -------------------------------------------

def test_parse_llm_response_is_case_and_spacing_tolerant():
    text = "cause:  OTP Timeout  \nreasoning:   loose formatting still parses"

    cause, reasoning = _parse_llm_response(text)

    assert cause == "otp_timeout"
    assert reasoning == "loose formatting still parses"


def test_parse_llm_response_falls_back_to_substring_search():
    text = "The most fitting category here is mandate_revoked given the details."

    cause, reasoning = _parse_llm_response(text)

    assert cause == "mandate_revoked"
    assert reasoning == text


def test_parse_llm_response_raises_on_unrecognizable_output():
    with pytest.raises(ValueError):
        _parse_llm_response("I'm not sure how to classify this one.")


def test_known_causes_never_includes_unknown():
    # The LLM must always route into an actionable cause, never "unknown"
    # itself -- see CLAUDE.md's policy table.
    assert "unknown" not in KNOWN_CAUSES
    assert len(KNOWN_CAUSES) == 5
