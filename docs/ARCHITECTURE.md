# Architecture

Data flow for one batch run. Every component shown below exists in the
repo today — nothing here is aspirational. (Checkout abandonment and
promise-to-pay tracking are noted as possible future scope in CLAUDE.md
and are deliberately *not* drawn, because they aren't built.)

```mermaid
flowchart TD
    GEN["data/generate_batch.py<br/>175 synthetic cases, 6 root-cause classes"]
    CSV[("data/synthetic_batch.csv<br/>Razorpay-shaped failure events")]
    RUN["1. detect — src/run_batch.py<br/>orchestrates the loop, one case at a time"]

    GEN --> CSV --> RUN

    subgraph DIAGNOSE["2. diagnose — src/classifier.py"]
        LOOKUP["deterministic lookup<br/>known error_reason codes<br/>+ description disambiguation"]
        LLM["Anthropic API fallback<br/>ambiguous / unknown only"]
        LOOKUP -->|"no match"| LLM
    end

    RUN --> LOOKUP
    LOOKUP -->|"matched"| POL
    LLM --> POL

    POL["3. decide — src/policy.py<br/>guardrails checked FIRST,<br/>then fixed cause-to-action table"]
    EXE["4. execute — src/executor.py<br/>idempotency check before any action"]

    POL --> EXE

    RZP["Razorpay test-mode API<br/>payment_link.create()"]
    SIM["simulated notification<br/>no Razorpay notify endpoint exists"]
    NOOP["no API call<br/>recorded with its reason"]

    EXE -->|"single_retry / immediate_retry"| RZP
    EXE -->|"send_update_card_link"| SIM
    EXE -->|"stop / delay_retry"| NOOP

    AUD["5. record — src/audit.py<br/>every case, every decision, every stop"]
    DB[("data/audit.db<br/>SQLite, one row per transaction_id")]

    RZP --> AUD
    SIM --> AUD
    NOOP --> AUD
    AUD --> DB

    OUT["src/outcomes.py<br/>pre-registered probabilities"]
    BASE["src/baseline.py<br/>blind 3x retry, no diagnosis"]
    CMP["metrics/run_comparison.py<br/>real policy vs. naive baseline"]
    NUM["headline numbers<br/>expected recovery (simulated) + attempts used"]
    DASH["dashboard/app.py<br/>Streamlit: totals, cause breakdown,<br/>per-case audit trail"]

    DB --> CMP
    DB --> DASH
    OUT --> BASE
    OUT --> CMP
    BASE --> CMP
    CMP --> NUM
```

## Component responsibilities

| Component | Responsibility |
|---|---|
| `data/generate_batch.py` | Generates the synthetic batch: 175 cases across six root-cause classes, with deliberate label noise so `error_reason` genuinely overlaps between causes. |
| `src/classifier.py` | Diagnoses root cause. Deterministic table first (fast, free, testable); a single Anthropic API call only for reasons the table can't resolve. Records which path was used and the LLM's reasoning. |
| `src/policy.py` | Maps cause → exactly one intervention from a hardcoded table. Pure and deterministic — no LLM. Guardrails run *before* the table and override it. |
| `src/executor.py` | Performs one bounded action. Idempotency check runs first, before anything else. Real Razorpay call for retries; explicitly-labeled simulation for update-card notifications; nothing at all for stops. |
| `src/audit.py` | The audit trail. One SQLite row per `transaction_id`, upserted per stage, so a re-run can never double-act or lose a prior outcome. |
| `src/outcomes.py` | Fixed, pre-registered recovery probabilities per cause+action. Set before results were seen; not tuned afterward. |
| `src/baseline.py` | The naive comparison policy: retry everything blindly, 3×, same day, no diagnosis. Scored with the same outcome model as the real policy. |
| `metrics/run_comparison.py` | Runs both policies over the identical transaction IDs and reports expected ₹ recovery (simulated, per `src/outcomes.py`) and attempts used for each, plus the delta. |
| `dashboard/app.py` | Streamlit view over `data/audit.db`: headline comparison, breakdown by cause, and a searchable per-case audit trail. |

## Key design decisions

- **Guardrails are checked before the cause→action table**, not after, so a
  stopping rule can never be overridden by a policy lookup. `mandate_revoked`
  is an unconditional stop evaluated ahead of every other guardrail.
- **The LLM never makes decisions.** It only classifies, and only for cases
  the deterministic table can't resolve. It is constrained to return one of
  the five actionable causes — never "unknown" — so policy always receives a
  cause it has a rule for.
- **One row per `transaction_id`, upserted per stage.** Idempotency is a
  property of the schema, not of bookkeeping code. A duplicate execution
  attempt increments a skip counter and cannot overwrite the real outcome.
- **`failed` is not terminal.** A transient failure (rate limit, network
  blip) stays eligible for retry on the next run; only `executed`,
  `simulated`, `stopped`, and `skipped_duplicate` count as done.
- **Amounts stay in paise** (Razorpay's own unit) all the way through
  storage, and are converted to rupees exactly once, at each display or
  totaling boundary.
