import { useMemo, useState } from 'react'
import type { CaseRow } from '../types'
import { causeStyle, formatRupees, humanise, statusStyle } from '../theme'

interface Props {
  cases: CaseRow[]
}

const ALL = 'all'

export function CaseList({ cases }: Props) {
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState<string>(ALL)
  const [expanded, setExpanded] = useState<string | null>(null)

  const statuses = useMemo(() => {
    const present = new Set<string>()
    cases.forEach((row) => row.execution_status && present.add(row.execution_status))
    return Array.from(present).sort()
  }, [cases])

  const visible = useMemo(() => {
    const needle = search.trim().toLowerCase()
    return cases.filter((row) => {
      const matchesStatus = status === ALL || row.execution_status === status
      const matchesSearch =
        needle === '' ||
        row.transaction_id.toLowerCase().includes(needle) ||
        (row.cause ?? '').toLowerCase().includes(needle)
      return matchesStatus && matchesSearch
    })
  }, [cases, search, status])

  return (
    <section>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-sm font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
          Cases
          <span className="ml-2 tabular-nums text-slate-400 dark:text-slate-500">
            {visible.length}
          </span>
        </h2>

        <div className="flex flex-wrap gap-2">
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search transaction or cause"
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm outline-none focus:border-blue-500 dark:border-slate-700 dark:bg-slate-900"
          />
          <select
            value={status}
            onChange={(event) => setStatus(event.target.value)}
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm outline-none focus:border-blue-500 dark:border-slate-700 dark:bg-slate-900"
          >
            <option value={ALL}>All statuses</option>
            {statuses.map((value) => (
              <option key={value} value={value}>
                {humanise(value)}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="overflow-hidden rounded-lg border border-slate-200 dark:border-slate-800">
        {visible.length === 0 && (
          <p className="p-6 text-center text-sm text-slate-500 dark:text-slate-400">
            No cases match this filter.
          </p>
        )}

        {visible.map((row, index) => {
          const isOpen = expanded === row.transaction_id
          return (
            <div
              key={row.transaction_id}
              className={index > 0 ? 'border-t border-slate-200 dark:border-slate-800' : ''}
            >
              <button
                type="button"
                onClick={() => setExpanded(isOpen ? null : row.transaction_id)}
                aria-expanded={isOpen}
                className="flex w-full flex-wrap items-center gap-3 bg-white px-4 py-3 text-left hover:bg-slate-50 dark:bg-slate-900 dark:hover:bg-slate-800/60"
              >
                <span className="font-mono text-sm">{row.transaction_id}</span>

                <span
                  className={`rounded-full border px-2 py-0.5 text-xs ${causeStyle(row.cause)}`}
                >
                  {humanise(row.cause)}
                </span>

                <span className="ml-auto tabular-nums text-sm">
                  {formatRupees(row.amount_rupees)}
                </span>

                <span
                  className={`rounded-full border px-2 py-0.5 text-xs font-medium ${statusStyle(
                    row.execution_status,
                  )}`}
                >
                  {humanise(row.execution_status)}
                </span>
              </button>

              {isOpen && (
                <pre className="overflow-x-auto whitespace-pre-wrap border-t border-slate-200 bg-slate-50 px-4 py-3 font-mono text-xs leading-relaxed text-slate-700 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-300">
                  {row.audit_trail}
                </pre>
              )}
            </div>
          )
        })}
      </div>
    </section>
  )
}
