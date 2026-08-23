import type { Comparison } from '../types'
import { formatRupees } from '../theme'

interface Props {
  comparison: Comparison
}

interface CardProps {
  label: string
  value: string
  sub?: string
  accent?: boolean
}

function Card({ label, value, sub, accent = false }: CardProps) {
  return (
    <div
      className={`rounded-lg border p-5 ${
        accent
          ? 'border-blue-300 bg-blue-50 dark:border-blue-800 dark:bg-blue-950/40'
          : 'border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900'
      }`}
    >
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
        {label}
      </p>
      <p
        className={`mt-2 text-2xl font-semibold tabular-nums ${
          accent ? 'text-blue-700 dark:text-blue-300' : ''
        }`}
      >
        {value}
      </p>
      {sub && <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{sub}</p>}
    </div>
  )
}

export function MetricCards({ comparison }: Props) {
  const saved = comparison.baseline_retry_attempts - comparison.real_retry_attempts

  return (
    <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <Card
        label="Real policy"
        value={formatRupees(comparison.real_recovered_rupees)}
        sub="Expected recovery (simulated)"
      />
      <Card
        label="Naive baseline"
        value={formatRupees(comparison.baseline_recovered_rupees)}
        sub="Blind 3x retry, no diagnosis"
      />
      <Card
        label="Delta"
        value={formatRupees(comparison.delta_rupees)}
        sub="Real policy advantage"
        accent
      />
      <Card
        label="Retry attempts"
        value={`${comparison.real_retry_attempts} vs ${comparison.baseline_retry_attempts}`}
        sub={`${saved} fewer attempts than the baseline`}
      />
    </section>
  )
}
