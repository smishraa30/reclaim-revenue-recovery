"""Standalone preflight: verify RAZORPAY_KEY_ID/RAZORPAY_KEY_SECRET load from
.env and authenticate against Razorpay's real test-mode API. Run manually:

    python check_razorpay_auth.py

STOP and report if this fails -- do not proceed to build executor.py against
credentials that haven't been proven to work.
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
