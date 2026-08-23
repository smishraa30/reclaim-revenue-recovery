import type { CauseBreakdownRow } from '../types'
import { causeStyle, formatRupees, humanise } from '../theme'

interface Props {
  rows: CauseBreakdownRow[]
}

export function CauseBreakdown({ rows }: Props) {
  if (rows.length === 0) return null

  return (
    <section>
      <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
        Diagnosed causes
      </h2>

      <div className="flex flex-wrap gap-2">
        {rows.map((row) => (
          <span
            key={row.cause}
            className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-sm ${causeStyle(
              row.cause,
            )}`}
            title={`${formatRupees(row.total_amount_rupees)} at risk`}
          >
            <span className="font-medium">{humanise(row.cause)}</span>
            <span className="tabular-nums opacity-75">{row.cases}</span>
          </span>
        ))}
      </div>
    </section>
  )
}
