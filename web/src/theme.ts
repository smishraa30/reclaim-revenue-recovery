/**
 * Colour semantics, kept in one place so a status or cause can never be
 * styled two different ways in two different components.
 *
 * Flat only: background + border + text. No gradients, no shadows.
 * Full class strings are written out rather than composed, because
 * Tailwind only emits classes it can see literally in the source.
 */

import type { ExecutionStatus } from './types'

const NEUTRAL = 'bg-slate-100 text-slate-700 border-slate-300 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700'

/** executed=success, simulated=accent, scheduled=warning, failed=danger, stopped=neutral. */
export const STATUS_STYLES: Record<ExecutionStatus, string> = {
  executed:
    'bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-950 dark:text-emerald-300 dark:border-emerald-800',
  simulated:
    'bg-blue-100 text-blue-800 border-blue-300 dark:bg-blue-950 dark:text-blue-300 dark:border-blue-800',
  scheduled:
    'bg-amber-100 text-amber-800 border-amber-300 dark:bg-amber-950 dark:text-amber-300 dark:border-amber-800',
  failed:
    'bg-red-100 text-red-800 border-red-300 dark:bg-red-950 dark:text-red-300 dark:border-red-800',
  stopped: NEUTRAL,
  skipped_duplicate: NEUTRAL,
}

export function statusStyle(status: ExecutionStatus | null): string {
  if (status && status in STATUS_STYLES) return STATUS_STYLES[status]
  return NEUTRAL
}

/** One distinct colour per root-cause class (the six from CLAUDE.md). */
const CAUSE_STYLES: Record<string, string> = {
  insufficient_funds:
    'bg-violet-100 text-violet-800 border-violet-300 dark:bg-violet-950 dark:text-violet-300 dark:border-violet-800',
  issuer_downtime:
    'bg-orange-100 text-orange-800 border-orange-300 dark:bg-orange-950 dark:text-orange-300 dark:border-orange-800',
  expired_card:
    'bg-cyan-100 text-cyan-800 border-cyan-300 dark:bg-cyan-950 dark:text-cyan-300 dark:border-cyan-800',
  otp_timeout:
    'bg-pink-100 text-pink-800 border-pink-300 dark:bg-pink-950 dark:text-pink-300 dark:border-pink-800',
  mandate_revoked:
    'bg-rose-100 text-rose-800 border-rose-300 dark:bg-rose-950 dark:text-rose-300 dark:border-rose-800',
  unknown: NEUTRAL,
}

export function causeStyle(cause: string | null): string {
  if (cause && cause in CAUSE_STYLES) return CAUSE_STYLES[cause]
  return NEUTRAL
}

/** snake_case -> "Snake case", for display only. */
export function humanise(value: string | null): string {
  if (!value) return 'unclassified'
  return value.replace(/_/g, ' ')
}

export function formatRupees(amount: number | null): string {
  if (amount === null) return '--'
  return `₹${amount.toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`
}
