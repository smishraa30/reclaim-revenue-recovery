"""Generate the synthetic failed-payment batch described in CLAUDE.md.

Produces 150-200 cases across six root-cause classes, shaped like a
Razorpay `payment.failed` webhook payload (transaction_id, amount,
error_code/error_reason/error_description, payment_method, etc.), with
deliberate label noise so the classes are not trivially separable by a
naive lookup on `error_reason` alone.

The `true_cause` column is ground truth for evaluating the classifier and
measuring recovery metrics later — it must NOT be handed to the classifier
at inference time. Everything else in a row is what the classifier is
allowed to see.

The error codes/reasons/descriptions below are illustrative, built to look
like real Razorpay webhook fields (error_code, error_reason,
error_description) -- they are not a verbatim copy of Razorpay's actual
enum values, since this batch is synthetic by design (see CLAUDE.md).

Usage:
    python data/generate_batch.py
    python data/generate_batch.py --n 180 --seed 7 --out data/synthetic_batch.csv
"""

import argparse
import random
import string
from datetime import datetime, timedelta, timezone

# The six root-cause classes, with their sampling weights. (This dict's keys
# are the authoritative list of causes for the generator -- there is no
# separate CAUSES list to keep in sync with it.)
# Roughly even distribution, unknown slightly rarer (it's the LLM-fallback
# tail, not the common case) and insufficient_funds slightly more common
# (it's the most common real-world subscription decline).
CAUSE_WEIGHTS = {
    "insufficient_funds": 0.24,
    "issuer_downtime": 0.16,
    "expired_card": 0.18,
    "otp_timeout": 0.16,
    "mandate_revoked": 0.12,
    "unknown": 0.14,
}

# Each non-unknown cause has one "clean" template (the common case a
# deterministic lookup should nail) and one or more "noisy" templates that
# overlap with other causes' vocabulary -- this is the realistic label
# noise. NOISE_RATE controls how often the noisy template is picked instead
# of the clean one.
NOISE_RATE = 0.15

TEMPLATES = {
    "insufficient_funds": {
        "clean": [
            ("BAD_REQUEST_ERROR", "insufficient_funds",
             "Payment failed due to insufficient balance in the customer's account."),
        ],
        "noisy": [
            ("BAD_REQUEST_ERROR", "payment_declined",
             "Transaction declined by issuing bank."),
        ],
    },
    "issuer_downtime": {
        "clean": [
            ("GATEWAY_ERROR", "issuer_unavailable",
             "Issuing bank server is not responding. Please try again after some time."),
            ("SERVER_ERROR", "gateway_timeout",
             "The request to the issuer timed out."),
        ],
        "noisy": [
            ("SERVER_ERROR", "payment_failed",
             "Transaction could not be completed due to a temporary issue."),
        ],
    },
    "expired_card": {
        "clean": [
            ("BAD_REQUEST_ERROR", "card_expired",
             "The card has expired."),
        ],
        "noisy": [
            ("BAD_REQUEST_ERROR", "card_verification_failed",
             "Card verification failed."),
        ],
    },
    "otp_timeout": {
        "clean": [
            ("BAD_REQUEST_ERROR", "otp_timeout",
             "OTP validation timed out."),
            ("BAD_REQUEST_ERROR", "authentication_failed",
             "3D secure authentication was not completed in time."),
        ],
        "noisy": [
            ("BAD_REQUEST_ERROR", "payment_declined",
             "Transaction declined during authentication."),
        ],
    },
    "mandate_revoked": {
        "clean": [
            ("BAD_REQUEST_ERROR", "mandate_cancelled",
             "The e-mandate/UPI Autopay has been cancelled by the customer."),
            ("BAD_REQUEST_ERROR", "mandate_revoked_by_customer",
             "Customer revoked the standing instruction prior to this charge attempt."),
        ],
        "noisy": [
            ("BAD_REQUEST_ERROR", "payment_failed",
             "The recurring payment instruction is no longer active."),
        ],
    },
    # unknown has no "clean" bucket -- every case is genuinely ambiguous,
    # which is the point: it's the class that has to fall back to the LLM.
    "unknown": {
        "clean": [
            ("SERVER_ERROR", "payment_error",
             "Transaction declined by acquiring bank. Contact your bank for more details."),
            ("GATEWAY_ERROR", "unmapped_decline",
             "NPCI_RESP_CODE_ZM: transaction not permitted, reason unspecified."),
            ("BAD_REQUEST_ERROR", "risk_check_failed",
             "Payment blocked by risk engine. Escalate to manual review."),
            ("SERVER_ERROR", "acquirer_error",
             "Do not honour (code 05) -- no further detail provided by acquirer."),
        ],
        "noisy": [],
    },
}

PAYMENT_METHOD_BY_MANDATE = {
    "upi_autopay": "upi",
    "card_mandate": "card",
    "emandate_nach": "netbanking",
}
MANDATE_TYPES = list(PAYMENT_METHOD_BY_MANDATE.keys())

SUBSCRIPTION_AMOUNTS_INR = [199, 299, 499, 999, 1499, 1999, 2999, 4999, 9999]

ID_ALPHABET = string.ascii_letters + string.digits


def _random_id(rng, prefix, length=14):
    return prefix + "".join(rng.choices(ID_ALPHABET, k=length))


def _random_timestamp(rng, days_back=30):
    now = datetime.now(timezone.utc)
    delta = timedelta(
        days=rng.randint(0, days_back),
        hours=rng.randint(0, 23),
        minutes=rng.randint(0, 59),
        seconds=rng.randint(0, 59),
    )
    return int((now - delta).timestamp())


def generate_case(rng):
    true_cause = rng.choices(
        population=list(CAUSE_WEIGHTS.keys()),
        weights=list(CAUSE_WEIGHTS.values()),
        k=1,
    )[0]

    bucket = TEMPLATES[true_cause]
    use_noisy = bucket["noisy"] and rng.random() < NOISE_RATE
    template_pool = bucket["noisy"] if use_noisy else bucket["clean"]
    error_code, error_reason, error_description = rng.choice(template_pool)

    mandate_type = rng.choice(MANDATE_TYPES)
    payment_method = PAYMENT_METHOD_BY_MANDATE[mandate_type]

    amount_inr = rng.choice(SUBSCRIPTION_AMOUNTS_INR)
    amount_paise = amount_inr * 100

    return {
        "transaction_id": _random_id(rng, "pay_"),
        "customer_id": _random_id(rng, "cust_", length=10),
        "amount": amount_paise,
        "currency": "INR",
        "created_at": _random_timestamp(rng),
        "payment_method": payment_method,
        "mandate_type": mandate_type,
        "prior_attempt_count": rng.choices([0, 1, 2], weights=[0.6, 0.3, 0.1])[0],
        "error_code": error_code,
        "error_reason": error_reason,
        "error_description": error_description,
        "true_cause": true_cause,
    }


def generate_batch(n, seed):
    rng = random.Random(seed)
    return [generate_case(rng) for _ in range(n)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=175,
                         help="batch size, 150-200 per CLAUDE.md (default: 175)")
    parser.add_argument("--seed", type=int, default=42,
                         help="RNG seed for reproducibility (default: 42)")
    parser.add_argument("--out", type=str, default="data/synthetic_batch.csv",
                         help="output CSV path (default: data/synthetic_batch.csv)")
    args = parser.parse_args()

    if not 150 <= args.n <= 200:
        parser.error("--n must be between 150 and 200 per CLAUDE.md")

    import pandas as pd

    rows = generate_batch(args.n, args.seed)
    df = pd.DataFrame(rows)
    df.to_csv(args.out, index=False)

    print(f"Wrote {len(df)} cases to {args.out}")
    print(df["true_cause"].value_counts())


if __name__ == "__main__":
    main()
