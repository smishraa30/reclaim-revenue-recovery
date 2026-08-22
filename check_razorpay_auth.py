"""Preflight credential check for the Razorpay test-mode API.

Verifies that RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET load from .env and
actually authenticate, using the lightest read-only call available against
the same resource src/executor.py depends on (Payment Links). Refuses to
run against a key that doesn't look like a test-mode key.

Run this before a batch run, or any time credentials change:

    python check_razorpay_auth.py

Exits 0 and prints "OK: ..." on success; exits 1 and prints "FAIL: ..."
otherwise. If it fails, fix the credentials before running
`python -m src.run_batch` -- the batch will otherwise fail case by case
against the live API.
"""

import os
import sys

from dotenv import load_dotenv

load_dotenv()

key_id = os.getenv("RAZORPAY_KEY_ID")
key_secret = os.getenv("RAZORPAY_KEY_SECRET")

if not key_id or not key_secret:
    print(
        "FAIL: RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET not found in the "
        "environment after load_dotenv(). Check .env exists at repo root."
    )
    sys.exit(1)

if not key_id.startswith("rzp_test_"):
    print(
        f"FAIL: RAZORPAY_KEY_ID={key_id!r} does not start with 'rzp_test_' "
        "-- refusing to proceed against a key that may not be test-mode."
    )
    sys.exit(1)

import razorpay

client = razorpay.Client(auth=(key_id, key_secret))

try:
    result = client.payment_link.all({"count": 1})
except Exception as exc:
    print(f"FAIL: authentication/API call failed: {exc!r}")
    sys.exit(1)

print("OK: authenticated successfully against Razorpay test-mode API.")
print(
    f"    payment_link.all(count=1) returned "
    f"{len(result.get('payment_links', []))} payment link(s) "
    "(connectivity/auth check only, not a business result)."
)
