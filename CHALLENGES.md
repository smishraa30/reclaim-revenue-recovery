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
