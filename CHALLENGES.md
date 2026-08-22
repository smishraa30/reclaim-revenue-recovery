# Build Challenges & Technical Obstacles

Running log for the submission form question: *"Build Challenges &
Technical Obstacles — what issues did you face while building, and how did
you solve them?"*

One or two lines per real obstacle, added as it happens — not reconstructed
from memory on the last day. Newest entries at the bottom.

## Log

- Day 0: Project scaffolded, brief written. Nothing built yet.
- Day 1: Folder structure, requirements.txt, .gitignore, and stub docs
  created. Synthetic batch generator (`data/generate_batch.py`) built.
- Day 3: Quiet-hours guardrail (9pm-8am, no retry/contact) needs a
  timezone to mean anything, but the synthetic batch only carries a UTC
  `created_at` — no per-customer timezone field. Rather than fake one,
  policy.py evaluates quiet hours in UTC and says so in a comment. Real
  customer-local quiet hours would need a timezone per customer, which is
  out of scope for this batch; flagged here instead of hidden in the code.
- Day 4: Ran the real 175-case batch and hit two live infra limits: the
  Anthropic Console credit balance ran out mid-run (blocking every
  unknown-cause LLM classification), and a Razorpay test-mode call got
  `Too many requests` despite a 1s delay between real calls. Fixed the
  rate limit by bumping the delay to 5s and adding backoff-retry in
  executor.py (detects the rate limit by message text, since Razorpay's
  SDK maps a 429 to a plain ServerError with no dedicated exception type).
  Rather than pay for more Anthropic Console credits, swapped the
  classifier's LLM fallback to shell out to the `claude` CLI instead of
  the Anthropic Python SDK — reuses the existing Claude subscription
  instead of separate API billing, same prompt and CAUSE:/REASONING:
  parsing contract, only the transport changed. Also caught and fixed a
  real idempotency bug this surfaced: `has_been_executed()` was treating
  a `"failed"` row as done, which would have permanently blocked retry of
  a transient failure (rate limit, network blip) on the next run.
- Day 4 (cont.): The `claude` CLI detour didn't pan out and was reverted.
  The idea was to avoid paying for separate Anthropic API billing by
  routing the classifier's LLM fallback through the CLI instead. In
  practice this account's CLI auth draws from the same Console credit
  balance the direct API would have — the CLI returned "Credit balance is
  too low" exactly as the API had. So there was no billing benefit at all,
  and it added a real cost: anyone else running this repo would need the
  Claude Code CLI installed and authenticated, not just an API key.
  Reverted to the direct Anthropic SDK call, which is simpler and more
  portable. Prompt and CAUSE:/REASONING: parsing were unchanged throughout
  — only the transport moved, then moved back.
- Day 5: Manually read the dashboard's per-case detail view instead of
  just trusting the green test suite, and found the narrative formatter
  was printing raw database values: amounts as `99900 INR paise` instead
  of `₹999.00`, and both "Failed at" and "scheduled for" as raw Unix epoch
  integers (`1786425550`). Every test passed the whole time — nothing
  asserted on what the string actually *said*, only that the pipeline ran.
  Fixed with `format_rupees()`/`format_timestamp()` helpers in audit.py,
  plus tests that assert the raw forms (`99900`, the epoch int, the word
  "paise") do NOT appear in the rendered trail.
- Day 5 (cont.): Audited the whole amount pipeline end-to-end while fixing
  the above, since a paise/rupee mix-up would put the headline number off
  by 100x. Result: the money math was already correct — amounts are stored
  in paise (Razorpay's own unit, exactly as its API returns and expects
  them) all the way through generator → CSV → executor → audit.db, and
  converted to rupees exactly once per consumer, in
  `metrics/run_comparison.py` and in the dashboard's cause breakdown.
  Verified by hand-calculating all 9 real cases from raw paise and
  matching the dashboard's ₹9,316.10 / ₹7,196.10 / ₹2,120.00 exactly.
  Only the display was wrong, not the arithmetic. Added a regression test
  pinning one known amount (99900 paise → ₹699.30 recovered at p=0.70) so
  a future "no conversion" or "double conversion" bug fails loudly.
