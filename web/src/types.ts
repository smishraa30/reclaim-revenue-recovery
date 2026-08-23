/**
 * Mirrors the snapshot written by metrics/export_dashboard_data.py.
 * If that script's shape changes, this file changes with it.
 */

export type ExecutionStatus =
  | 'executed'
  | 'simulated'
  | 'scheduled'
  | 'failed'
  | 'stopped'
  | 'skipped_duplicate'

export interface CaseRow {
  transaction_id: string
  cause: string | null
  classification_path: string | null
  /** Already in rupees -- the Python export converts from paise exactly once. */
  amount_rupees: number | null
  execution_status: ExecutionStatus | null
  decision_action: string | null
  /** Precomputed audit.get_audit_trail() text, so no backend is needed. */
  audit_trail: string
}

export interface CauseBreakdownRow {
  cause: string
  cases: number
  total_amount_rupees: number
}

export interface Comparison {
  real_recovered_rupees: number
  baseline_recovered_rupees: number
  delta_rupees: number
  real_retry_attempts: number
  baseline_retry_attempts: number
}

export interface Batch {
  completed: number
  total: number
  is_partial: boolean
}

export interface DashboardData {
  generated_at: number
  batch: Batch
  comparison: Comparison
  cause_breakdown: CauseBreakdownRow[]
  cases: CaseRow[]
}
