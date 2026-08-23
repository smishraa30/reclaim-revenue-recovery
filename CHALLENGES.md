# Build Challenges & Technical Obstacles

Running log for the submission form question: *"Build Challenges &
Technical Obstacles — what issues did you face while building, and how did
you solve them?"*

Written as each obstacle happened, not reconstructed at the end. One entry
per real problem: what happened, why it mattered, and how it was resolved —
including the things that turned out to be dead ends.

---

### Day 0–1 — Scaffolding

Project brief, folder structure, dependencies, and the synthetic batch
generator (`data/generate_batch.py`). No obstacles worth reporting; the
first real problems start below.

---

### Day 3 — Quiet hours need a timezone the data doesn't have

The quiet-hours guardrail (no retry or contact between 9pm and 8am) only
means something relative to a specific timezone, but the synthetic batch
carries a single UTC `created_at` and no per-customer timezone field.

Inventing a plausible-looking timezone per customer would have made the
guardrail *look* more sophisticated while being no more correct. Instead
`policy.py` evaluates the window in UTC and says so directly in a comment
and in the README's limitations section. Real customer-local quiet hours
would need a timezone attached to each customer record — out of scope for
this batch, and flagged rather than hidden.

---

### Day 4 — Razorpay test-mode rate limit

The first real batch run failed a payment-link call with `Too many
requests`, even with a 1-second delay between live API calls.

Two fixes. The inter-call delay went from 1s to 5s — still a conservative
guess, since Razorpay doesn't publish a test-mode rate-limit figure, and
labelled as a guess in the code. More importantly, `executor.py` now
retries a rate-limited call with exponential backoff (2s, then 4s, up to
three attempts). Detecting the rate limit turned out to be awkward: the
Razorpay Python SDK has no dedicated rate-limit exception, and its error-
code mapping falls through to a generic `ServerError` for a 429, so the
only reliable signal is the message text itself. The SDK's own
`enable_retry()` doesn't help either — it only covers connection and
timeout errors. Non-rate-limit errors still fail immediately rather than
being retried, since retrying a malformed request just fails identically.

---

### Day 4 — Idempotency bug: transient failures were treated as permanent

Surfaced while fixing the rate limit. `has_been_executed()` returned
`True` for *any* row with a recorded execution status — including
`"failed"`. That meant a case that failed for a purely transient reason
(the rate limit above, or a network blip) would be treated as finished
forever and silently skipped on every subsequent run.

Fixed by making "done" an explicit set — `executed`, `simulated`,
`stopped`, `skipped_duplicate` — so `failed` and `scheduled` stay eligible
for retry. Two tests now pin both halves of the behaviour: a failed row is
retried, an executed row is skipped.

---

### Day 4 — Anthropic credits ran out, and the workaround didn't work

The batch run stopped partway through with `Your credit balance is too
low` from the Anthropic API. This only blocks the classifier's LLM
fallback, so the deterministic majority of cases were unaffected — but the
unknown-cause cases could not be classified at all.

The attempted workaround was to route the fallback through the `claude`
CLI as a subprocess instead of the Python SDK, on the theory that it would
draw on an existing Claude subscription rather than separate API billing.
It didn't. Once authenticated, the CLI returned `Credit balance is too
low` — the same balance, reached by a different path. So the detour bought
nothing and cost something: anyone else running this repo would have
needed the Claude Code CLI installed and logged in, not just an API key.

Reverted to the direct Anthropic SDK call. The prompt and the
`CAUSE:`/`REASONING:` parsing contract never changed throughout — only the
transport moved, and then moved back. The full batch remains pending on
credits; every number reported so far is labelled as partial.

---

### Day 5 — A display bug that every test missed

Found by actually reading the dashboard's per-case detail view rather than
trusting a green test suite. The narrative formatter was printing raw
database values: amounts as `99900 INR paise` instead of `₹999.00`, and
both "Failed at" and "scheduled for" as bare Unix epoch integers
(`1786425550`).

Every test passed the entire time, because nothing asserted on what the
string actually *said* — only that the pipeline ran without raising. Fixed
with `format_rupees()` and `format_timestamp()` helpers in `audit.py`, and
the new tests assert that the raw forms (`99900`, the epoch integer, the
word "paise") do **not** appear in the rendered trail. A useful reminder
that a passing suite proves only what it was written to check.

---

### Day 5 — Auditing the amount pipeline: no bug, and that's worth recording

A paise/rupee mix-up would put the headline recovery figure off by 100×,
so the whole pipeline was audited end to end while fixing the display bug
above.

The arithmetic turned out to be correct already. Amounts stay in paise —
Razorpay's own unit, exactly as its API returns and expects them — through
the generator, the CSV, the executor, and `audit.db`, and are converted to
rupees exactly once per consumer: in `metrics/run_comparison.py` and in
the dashboard's cause breakdown. Verified by hand-calculating all nine
executed cases from raw paise and matching the reported ₹9,316.10 /
₹7,196.10 / ₹2,120.00 exactly. Only the display was wrong, never the
totals. A regression test now pins one known amount (99900 paise → ₹699.30
recovered at p=0.70) so that both failure modes — no conversion, or double
conversion — would fail loudly.

---

### Day 5 — Streamlit couldn't import the project

`streamlit run dashboard/app.py`, the command in the README, failed to
import `src` and `metrics`. Streamlit puts only the *script's own*
directory on `sys.path`, never the repository root.

This was nearly missed: an earlier check used `python -m streamlit`, and
the `-m` flag adds the working directory to `sys.path`, which masked the
problem entirely. Confirmed against Streamlit's own source
(`web/bootstrap.py`) rather than guessed, then fixed with an explicit
repo-root insertion at the top of `dashboard/app.py`. A deprecated
`use_container_width` argument was replaced at the same time.

---

### Day 6 — A successful run reporting itself as a failure

**Symptom.** `python -m metrics.update_readme_metrics` printed a traceback
and exited 1:

```
UnicodeEncodeError: 'charmap' codec can't encode character '₹'
in position 186: character maps to <undefined>
```

**Root cause.** Nothing was actually broken about the update. `README.md`
is opened with `encoding="utf-8"` and had already been written correctly
before anything failed. The crash came afterwards, from the script echoing
the same block back to the terminal: a Windows console defaults to cp1252,
which has no code point for `₹` (U+20B9). So the file on disk was right
and the exit code said the run had failed — the worst combination, because
the obvious reaction is to distrust the numbers and re-run.

**Fix.** `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` in
the script's `__main__` block, so the reporting channel can carry the same
characters the file already holds. It is a no-op where stdout already
handles UTF-8, so nothing changes on Linux or macOS.

**Test.** The bug lived in `__main__`, which no in-process test of
`update_readme()` would ever execute, so `tests/test_update_readme_metrics.py`
runs the module as a real subprocess with `PYTHONIOENCODING=cp1252` and
asserts the exit code is 0 — no stdout mocking involved. It works against a
`tmp_path` copy of the README and data files, so the suite never rewrites
the repository's own README. Verified to fail when the fix is reverted, not
merely to pass with it: a regression test nobody has watched fail is only a
guess that it works.

---

### Day 6 — The React view exports a JSON file instead of serving an API

The obvious way to put a polished frontend on a Python pipeline is a small
Flask or FastAPI server the React app calls. That was rejected on purpose,
this close to submission.

A live API adds a second process that has to be running for the demo to
work at all: another port, CORS configuration, a startup ordering problem
between server and frontend, and a new way for the video recording — or a
judge's clone — to fail for reasons that have nothing to do with the
recovery logic being demonstrated. None of it would show off anything the
pipeline does; it is pure surface area.

Instead `metrics/export_dashboard_data.py` writes a static snapshot to
`web/public/data/dashboard.json`, committed alongside `data/audit.db`, and
the frontend fetches that file. `npm install && npm run dev` is the entire
setup, with no Python running and no keys. The script reuses
`compute_comparison()` and `audit.load_dataframe()` rather than
recalculating anything, so the polished view cannot drift from the numbers
the README and the Streamlit dashboard report.

The honest cost: the frontend is only as current as the last export, so
regenerating is a manual step after each batch run. That is a fair trade
for removing a whole class of live-demo failure, and it is documented next
to the run command in the README rather than left to be discovered.
