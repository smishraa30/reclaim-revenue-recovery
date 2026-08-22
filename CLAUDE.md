# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repo state

The full detect → diagnose → decide → execute → record loop is built and
tested, plus the baseline comparison, metrics, and dashboard. Live on
GitHub at https://github.com/smishraa30/reclaim-revenue-recovery (branch
`main`, pushed).

- `src/` — `classifier.py`, `policy.py`, `executor.py`, `audit.py`,
  `outcomes.py`, `baseline.py`, `run_batch.py`
- `metrics/` — `run_comparison.py` (baseline vs. policy),
  `update_readme_metrics.py` (regenerates the README's results block)
- `dashboard/` — `app.py` (Streamlit over the audit log)
- `tests/` — one module per source module; 90 tests, all passing
- `check_razorpay_auth.py` — credential preflight at the repo root
- `data/audit.db` is generated and gitignored; `data/audit_trail.csv` is
  the committable export

**The full 175-case batch has not run yet** — it stops on the first
unknown-cause case, which needs the classifier's LLM fallback, and the
Anthropic Console balance is empty. 9 cases are recorded from the partial
Day 4 run. Every reported number is labelled partial until that changes.

Commands:
- `pip install -r requirements.txt` — install deps
- `python check_razorpay_auth.py` — verify Razorpay credentials authenticate
- `python data/generate_batch.py [--n 175] [--seed 42] [--out data/synthetic_batch.csv]` — regenerate the synthetic batch
- `python -m src.run_batch` — run the pipeline (safe to re-run; skips completed cases)
- `python -m metrics.run_comparison` — print the policy vs. baseline numbers
- `python -m metrics.update_readme_metrics` — refresh the README results block
- `streamlit run dashboard/app.py` — dashboard
- `pytest` — full suite
- `python -m ruff check --select F,B src/ tests/ dashboard/ metrics/ data/` — lint (ruff is a dev-only tool, deliberately not in requirements.txt)

The rest of this file is the standing project brief — read it fully before
writing any code.

# PROJECT BRIEF — Razorpay AI Buildathon, Track 03 (AI Revenue Recovery)

Read this fully before touching code. This file is the standing brief for the
whole project — update it as decisions get made, don't let it go stale.

## Working name

**"Reclaim"** — placeholder, change freely (`reclaim`, `paysalvage`, `recoup`
were the other options considered). Update this line once decided; it feeds
the "Project Name / Title" field on the submission form.

## What this actually is

A student submission to Razorpay's AI Buildathon — a hiring funnel for a
6/12-month AI Builder Internship, not a normal hackathon. No resume
screening. The repo + video + this project ARE the resume. Code quality,
honesty about what doesn't work, and measured numbers matter more than
feature count.

## The exact bar we are being judged against (verbatim — do not paraphrase this away)

> Build an agent that detects revenue at risk, determines the right
> intervention, and executes a bounded recovery workflow: from payment
> failures and checkout abandonment to overdue receivables.
>
> **The bar:** Don't just identify the problem. Show measured money
> recovered across a batch, with compliant escalation, stopping rules, and
> an audit trail.

Every session, before writing code, re-check: does this change move us
closer to satisfying this paragraph, specifically the words "measured",
"batch", "compliant", "stopping rules", "audit trail"? If a feature doesn't
serve one of those five words, it's scope creep — defer it.

## What we decided to build (scope — do not silently expand this)

**One loss type, fully closed-loop: failed subscription / recurring
payments.** Not checkout abandonment, not B2B receivables — those are
stretch goals only if core is done early (see Scaling, below).

The loop, in order, every case:

1. **Detect** — a payment-failure event arrives (see Data section — these
   are synthetic, shaped like real Razorpay webhook payloads).
2. **Diagnose** — classify root cause. Hybrid approach: deterministic
   lookup for known Razorpay error codes (fast, free, testable), fallback
   to an LLM call (Claude API) only for ambiguous/free-text gateway
   messages that don't match a known code. Do not make the whole
   classifier an LLM call — most of it should be a boring, provable lookup
   table. The LLM fallback is what makes this "AI used meaningfully"
   rather than a rules engine wearing a costume.
3. **Decide** — cause maps to ONE intervention from a fixed policy table
   (see below). No freeform LLM decision-making here — this step must be
   deterministic and auditable.
4. **Execute** — bounded action against Razorpay **test-mode** APIs
   (create a fresh payment link, simulate a notification send, log a
   scheduled retry). Idempotent — never double-act on the same case.
5. **Record** — every step above writes to the audit log, including cases
   where the policy says STOP and do nothing.

## Root-cause classes (the 150–200 case synthetic batch)

Six classes, deliberately including overlap/noisy labels so metrics aren't
trivially 99%:

1. Insufficient funds
2. Issuer/bank server downtime (not the customer's fault)
3. Expired card
4. OTP / authentication timeout
5. Mandate revoked or cancelled by customer
6. Unknown/unclassified decline (the fallback-to-LLM case)

Each synthetic case needs: transaction_id, amount, timestamp,
failure_reason_code (Razorpay-shaped), payment_method, synthetic
customer_id, prior_attempt_count, mandate_type (if recurring).

## Policy table (cause → intervention) — hardcode this, do not let the LLM freelance it

| Cause | Action |
|---|---|
| Insufficient funds | Delay retry to next likely payday window; do not retry immediately |
| Issuer downtime | Retry once after a few hours; not the customer's fault, softest messaging |
| Expired card | No retry — send update-card link instead |
| OTP timeout | Immediate single retry allowed |
| Mandate revoked | STOP. No retry, no contact. Log why. |
| Unknown (LLM-classified) | Route to nearest matching known policy; log LLM's reasoning in audit trail |

## Guardrails / stopping rules — these must be CODE, not a prompt asking the LLM nicely

- Max 3 total retry attempts per case, ever.
- Max one charge attempt per customer per day (mirrors real UPI Autopay
  constraint).
- No contact/retry outside a defined quiet-hours window.
- Hard stop on mandate revocation — no further action of any kind after
  this, log it as a stop, not a failure. (An explicit customer-opt-out
  stop is *not* implemented: the synthetic batch has no opt-out signal to
  drive it. Noted as future scope, not claimed as a current guardrail.)
- Idempotency check before every execute step — never re-act on a
  transaction_id already actioned in this run.

These constraints loosely mirror real NPCI/RBI e-mandate rules (pre-debit
notice windows, non-peak processing, one-charge-per-day caps) — we are
simulating them, not claiming regulatory compliance. Say so plainly in the
README and video. Don't overclaim.

## Baseline — build this on day one, not as an afterthought

Naive baseline = retry every failed case blindly, 3x, same day, no
diagnosis. Run both the naive baseline and the real policy across the
identical batch. The headline number is the delta between them, in ₹ and
in attempts used. This comparison is the single most important artifact
in the whole project — without it, "we recovered 41%" is just a vibe.

## Tech stack (default assumptions — change here if we decide otherwise, then this becomes source of truth)

- **Language:** Python 3.11+
- **Data/batch processing:** pandas
- **Classifier fallback:** Anthropic API (Claude, sonnet-tier via
  `ANTHROPIC_API_KEY`), minimal calls, only for the unknown-cause class.
  A detour through the `claude` CLI was tried and reverted — see
  CHALLENGES.md.
- **Audit log:** SQLite — file-based, zero infra, easy for a judge to open
  and inspect directly
- **Payment integration:** Razorpay Python SDK, test-mode keys only
- **Dashboard:** Streamlit — fastest path to a visual recovery-rate report,
  reads straight from the SQLite audit log
- **Tests:** pytest, at minimum covering the classifier and the policy
  table

## Important nuance on "real" vs "synthetic" — state this explicitly in the video, don't hide it

Razorpay test mode cannot be made to produce arbitrary realistic decline
reasons on demand. So: **failure events are synthetic**, built to match
Razorpay's real webhook schema and real reason codes. **Recovery actions
are executed live** against Razorpay's actual test-mode APIs (payment
links, order creation). Being upfront about this split is more credible
than pretending the whole pipeline is "live."

## Folder structure

```
reclaim/
├── CLAUDE.md              (this file)
├── CHALLENGES.md          (running log — see below)
├── README.md              (headline recovery number goes at the very top)
├── docs/
│   └── ARCHITECTURE.md    (the diagram lives here — no separate form field for it)
├── data/
│   └── generate_batch.py  (synthetic case generator)
├── src/
│   ├── classifier.py
│   ├── policy.py
│   ├── executor.py
│   ├── audit.py
│   └── baseline.py
├── dashboard/
│   └── app.py             (Streamlit)
├── tests/
└── metrics/
    └── run_comparison.py  (baseline vs policy, produces the headline numbers)
```

## CHALLENGES.md — start this file on day one, update it daily

The submission form asks: *"Build Challenges & Technical Obstacles — what
issues did you face while building, and how did you solve them?"* Do not
try to reconstruct this from memory on the last day. One or two lines per
real obstacle, as it happens, is enough. Claude Code: when a bug takes
more than a couple of exchanges to fix, or a design decision gets reversed,
add an entry here unprompted.

## Definition of done (mirrors the judging bar — check every item before submission)

- [ ] Batch of 150–200 synthetic cases, realistic label noise, six root-cause classes
- [ ] Classifier: deterministic core + LLM fallback, tested
- [ ] Policy table hardcoded, not left to LLM judgment at runtime
- [ ] Stopping rules enforced in code, with test cases proving they trigger
- [ ] Idempotency proven (no double-action on same transaction_id)
- [ ] Naive baseline implemented and run on the identical batch
- [ ] Audit log: every case, every decision, every reason, queryable
- [ ] Recovered-₹ number, stated with the baseline delta, in the README's first paragraph
- [ ] docs/ARCHITECTURE.md — one diagram, data flow only, no scope creep
- [ ] CHALLENGES.md populated (not written retroactively)
- [ ] 5-minute video scripted against the bar's own language before recording

## Scaling (only after the above is 100% done — do not start these early)

1. Add a second loss type (checkout abandonment) using the identical
   detect→diagnose→decide→execute→record skeleton, to prove it's a
   framework and not a one-off script.
2. Promise-to-pay tracking layer for B2B-style cases.
3. Channel/timing intelligence beyond a single fixed message.

## Coding conventions

- Comment the *why*, not the *what* — judges reading this without you
  present should understand a decision from the comment alone.
- No function should silently swallow a failure — every exception path
  either logs to the audit trail or re-raises, never both silent and lost.
- Keep the policy table literally readable as a table (dict-of-dicts or
  small CSV) — it should not require reading code to understand what
  action follows what cause.

## Current status

_(Claude Code: update this section at the end of every session — one line
on what got built, one line on what's next. This replaces needing to
re-explain progress each morning.)_

- Day 0: Project scaffolded, this brief written. Nothing built yet.
- Day 1: Folder structure (dashboard/, docs/, metrics/ added), requirements.txt,
  .gitignore, stub README/ARCHITECTURE/CHALLENGES created. Built
  `data/generate_batch.py` — generates 150-200 synthetic cases across the
  six root-cause classes with a `true_cause` ground-truth column plus
  Razorpay-shaped error_code/error_reason/error_description fields, ~15%
  noisy-template rate so `error_reason` genuinely overlaps across classes
  (verified: `payment_declined` and `payment_failed` each map to 2 true
  causes). Ran it: 175 cases at `data/synthetic_batch.csv`. Classifier not
  started yet — next up.
- Day 2: Built `src/classifier.py` (hybrid: deterministic table + ambiguous-
  reason disambiguation via error_description, Claude fallback for the rest)
  and `tests/test_classifier.py` (20 tests). Verified deterministic layer
  against the full 175-case batch: 0 mismatches, exactly the 22 true
  `unknown` cases correctly punted to the LLM path.
- Day 3: Built `src/policy.py` — pure deterministic cause->action table
  (ACTION_TABLE) plus guardrails (max 3 attempts, one attempt/customer/day,
  quiet hours 9pm-8am UTC, mandate_revoked unconditional override), all
  checked before the cause table per CLAUDE.md's ordering. Raises loudly on
  an unmapped cause instead of defaulting. `tests/test_policy.py`, 14 tests,
  no mocking needed (no LLM in this file). Full suite: 34/34 passing.
  Executor not started yet — next up.
- Day 4: Built `src/audit.py` (SQLite, one upserted row per transaction_id),
  `src/executor.py` (idempotency check first, real Razorpay test-mode payment
  links for retries, explicitly-simulated notification for update-card,
  no-op for stops), and `src/run_batch.py`. Verified Razorpay credentials
  against the live test API before writing any of it. First real batch run
  got 9 cases in, then stopped: Anthropic credits ran out on the first
  unknown-cause case. Hit a Razorpay `Too many requests` at a 1s delay —
  bumped to 5s and added message-text-matched backoff-retry (the SDK maps
  429 to a plain ServerError). Caught and fixed a real idempotency bug the
  failure surfaced: `has_been_executed()` counted `"failed"` as done, which
  would have permanently blocked retry of transient failures. Tried routing
  the LLM fallback through the `claude` CLI to dodge API billing; it drew on
  the same Console balance, so it was reverted to the direct SDK call.
- Day 5: Built `src/outcomes.py` (fixed, pre-registered recovery
  probabilities — set before seeing results, never tuned after),
  `src/baseline.py` (blind 3x retry, same outcome model for fairness),
  `metrics/run_comparison.py`, and `dashboard/app.py`. Wrote the real
  README (results block machine-generated from live data, never hand-typed),
  the architecture diagram, and cleaned up CHALLENGES.md. Found two display
  bugs by reading the dashboard rather than trusting the suite: raw paise
  and raw epoch integers in the case detail view (fixed with
  `format_rupees`/`format_timestamp`), and a Streamlit `sys.path` failure
  that made the documented run command fail outright. Audited the whole
  amount pipeline: the arithmetic was already correct, verified by hand
  against all 9 cases. Pushed to GitHub.
- Day 6 (self-audit): Ran ruff across the tree. Fixed an unused import, an
  `assert False` that would vanish under `python -O`, a test that was
  writing to the production `audit.db`, unignored cache dirs, and a dead
  `CAUSES` constant. Confirmed requirements.txt exactly matches real
  imports and that CLAUDE.md's policy table still matches `ACTION_TABLE`
  row for row. Found and fixed the significant one: the
  one-charge-per-customer-per-day guardrail was implemented and unit-tested
  but never wired — `run_batch.py` never passed `attempt_history`, making it
  a permanent no-op. Now backed by `audit.get_customer_attempt_history()`,
  with end-to-end tests. Narrowed the opt-out guardrail claim to match what
  actually exists. **Next: run the full 175-case batch once Anthropic
  credits are topped up, then refresh the README numbers.**

TODO before final submission: add Console credits, run the full
175-case batch end-to-end, re-run metrics/run_comparison.py and
dashboard against complete data. Current numbers are partial (9/175).
