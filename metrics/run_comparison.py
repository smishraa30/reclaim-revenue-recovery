"""Compare the real policy against the naive baseline across the identical
batch (same transaction_ids), and report the headline numbers: total
*expected* ₹ recovery under each, the delta, and total retry attempts used
by each.

"Expected recovery" is a simulated figure, not observed cash: it is the
case amount weighted by src/outcomes.py's pre-registered probability for
that cause+action. Razorpay test mode has no real customers to actually
pay, so every ₹ figure this module produces is labeled "(simulated)"
wherever it surfaces.

Scoped to whatever transaction_ids currently exist in the audit trail --
NOT the full data/synthetic_batch.csv row count. This is deliberate: on a
partial run (some cases not executed yet) the comparison stays apples-to-
apples over exactly the cases that have real results, and once the full
batch has run this same code produces the full-batch comparison with no
changes needed.

The real side reads each case's own recorded classification_cause/
decision_action/execution_status straight from the audit trail (so a
misdiagnosed case's consequences flow through into the ₹ number, same as
they would in reality). The baseline side has no diagnosis at all, so it
uses true_cause -- the ground-truth label from data/synthetic_batch.csv,
joined back in for this offline evaluation only (never fed to the
classifier itself).
"""

from dataclasses import dataclass

import pandas as pd

from src import audit, baseline, outcomes

SYNTHETIC_BATCH_CSV = "data/synthetic_batch.csv"


@dataclass
class ComparisonResult:
    case_count: int
    real_recovered_rupees: float
    baseline_recovered_rupees: float
    delta_rupees: float
    real_retry_attempts: int
    baseline_retry_attempts: int


def _load_true_causes(csv_path=SYNTHETIC_BATCH_CSV):
    df = pd.read_csv(csv_path)
    return df.set_index("transaction_id")["true_cause"]


def compute_comparison(db_path=audit.DEFAULT_DB_PATH, csv_path=SYNTHETIC_BATCH_CSV):
    audit_df = audit.load_dataframe(db_path)

    if audit_df.empty:
        return ComparisonResult(
            case_count=0,
            real_recovered_rupees=0.0,
            baseline_recovered_rupees=0.0,
            delta_rupees=0.0,
            real_retry_attempts=0,
            baseline_retry_attempts=0,
        )

    true_causes = _load_true_causes(csv_path)

    real_recovered = 0.0
    baseline_recovered = 0.0
    real_retry_attempts = 0
    baseline_retry_attempts = 0

    for _, row in audit_df.iterrows():
        amount_rupees = row["amount"] / 100

        real_probability = outcomes.expected_recovery_probability(
            row["classification_cause"], row["decision_action"], row["execution_status"]
        )
        real_recovered += amount_rupees * real_probability
        if row["decision_action"] in ("single_retry", "immediate_retry"):
            real_retry_attempts += 1

        true_cause = true_causes.loc[row["transaction_id"]]
        baseline_outcome = baseline.simulate(row["transaction_id"], true_cause, amount_rupees)
        baseline_recovered += baseline_outcome.expected_recovered_rupees
        baseline_retry_attempts += baseline_outcome.attempts

    return ComparisonResult(
        case_count=len(audit_df),
        real_recovered_rupees=real_recovered,
        baseline_recovered_rupees=baseline_recovered,
        delta_rupees=real_recovered - baseline_recovered,
        real_retry_attempts=real_retry_attempts,
        baseline_retry_attempts=baseline_retry_attempts,
    )


def _print_report(result):
    print(f"Cases evaluated: {result.case_count}")
    print("Expected recovery (simulated -- see src/outcomes.py):")
    print(f"  Real policy:    Rs {result.real_recovered_rupees:,.2f}")
    print(f"  Naive baseline: Rs {result.baseline_recovered_rupees:,.2f}")
    print(f"  Delta (real - baseline): Rs {result.delta_rupees:,.2f}")
    print(f"Real policy retry attempts used:   {result.real_retry_attempts}")
    print(f"Naive baseline retry attempts used: {result.baseline_retry_attempts}")


if __name__ == "__main__":
    _print_report(compute_comparison())
