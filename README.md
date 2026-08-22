# Reclaim — AI Revenue Recovery Agent

**Recovered: TODO ₹ — vs naive-baseline delta: TODO ₹ / TODO fewer attempts** (fill in once `metrics/run_comparison.py` runs on the full batch)

Razorpay AI Buildathon, Track 03 submission. An agent that detects failed
recurring/subscription payments, diagnoses root cause, decides one bounded
recovery action from a fixed policy table, executes it against Razorpay's
test-mode APIs, and records every step to an auditable log.

Full scope, policy table, guardrails, and judging bar are in [CLAUDE.md](CLAUDE.md) — read that before changing behavior here.

## Status

Day 1 scaffold. Synthetic batch generator exists (`data/generate_batch.py`).
Classifier, policy engine, executor, audit log, baseline, and dashboard are
not built yet. See [CHALLENGES.md](CHALLENGES.md) for the build log.

## Setup

```bash
python -m venv venv
venv\Scripts\activate        # Windows
pip install -r requirements.txt
```

Create a `.env` file (never commit this — see `.gitignore`) with:

```
RAZORPAY_KEY_ID=...
RAZORPAY_KEY_SECRET=...
ANTHROPIC_API_KEY=...
```

See `.env.example`. `ANTHROPIC_API_KEY` is used only by the classifier's
LLM fallback (the unknown-cause class) — the deterministic path needs no
API key at all.

## Generate the synthetic batch

```bash
python data/generate_batch.py
```

Writes `data/synthetic_batch.csv` — 150–200 synthetic failed-payment cases
across six root-cause classes, shaped like real Razorpay webhook payloads,
with deliberate label noise. See the script docstring and
[CLAUDE.md](CLAUDE.md) for the root-cause classes and field definitions.

## Important: synthetic vs. live

Failure events are **synthetic** (Razorpay test mode can't produce arbitrary
decline reasons on demand). Recovery actions, once built, will execute
**live** against Razorpay's real test-mode APIs. See CLAUDE.md for why.

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
