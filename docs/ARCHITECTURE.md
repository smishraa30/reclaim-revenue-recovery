# Architecture

Status: stub — diagram and per-stage detail to be filled in as each stage is
built. One diagram, data flow only, per CLAUDE.md's definition of done.

## Pipeline (detect → diagnose → decide → execute → record)

```
[data/generate_batch.py]
        |
        v  synthetic failed-payment cases (Razorpay-shaped)
   [1. Detect]  -- a failure event/case arrives
        |
        v
   [2. Diagnose] (src/classifier.py)
        |  deterministic lookup on known Razorpay error codes
        |  --fallback for ambiguous/unknown--> Claude API call
        v
   root_cause label
        |
   [3. Decide] (src/policy.py)
        |  fixed policy table: cause -> intervention (no LLM freelancing)
        v
   intervention
        |
   [4. Execute] (src/executor.py)
        |  bounded action against Razorpay test-mode APIs, idempotent
        v
   [5. Record] (src/audit.py)
        |  every step, every case, every reason -> SQLite audit log
        v
   [metrics/run_comparison.py]  -- baseline vs. policy, on identical batch
        |
        v
   [dashboard/app.py]  -- Streamlit, reads straight from the audit log
```

## Diagram (TBD)

Replace this section with the actual rendered diagram once the pipeline is
built end-to-end. Data flow only — no component-level scope creep.

## Notes

- Guardrails (max retries, one-charge-per-day, quiet hours, idempotency,
  hard stop on opt-out/mandate revocation) are enforced in code inside the
  Decide/Execute stages, not left to the LLM. See CLAUDE.md's "Guardrails /
  stopping rules" section for the authoritative list.
- Classifier is hybrid: deterministic table for known error codes, Claude
  API fallback only for the unknown/unclassified class.
