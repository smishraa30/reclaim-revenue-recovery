import { useEffect, useState } from 'react'
import type { DashboardData } from './types'
import { Header } from './components/Header'
import { MetricCards } from './components/MetricCards'
import { RecoveryLoop } from './components/RecoveryLoop'
import { CauseBreakdown } from './components/CauseBreakdown'
import { CaseList } from './components/CaseList'

/**
 * Reads a static snapshot written by metrics/export_dashboard_data.py.
 * There is no backend: see the README for why this is a file rather than
 * an API. Regenerate it after any batch run.
 */
const DATA_URL = `${import.meta.env.BASE_URL}data/dashboard.json`

export default function App() {
  const [data, setData] = useState<DashboardData | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    fetch(DATA_URL)
      .then((response) => {
        if (!response.ok) throw new Error(`${response.status} ${response.statusText}`)
        return response.json()
      })
      .then(setData)
      .catch((cause: unknown) => setError(cause instanceof Error ? cause.message : String(cause)))
  }, [])

  if (error) {
    return (
      <Shell>
        <div className="rounded-lg border border-red-300 bg-red-50 p-6 text-sm dark:border-red-800 dark:bg-red-950/40">
          <p className="font-medium text-red-800 dark:text-red-300">
            Could not load the data snapshot.
          </p>
          <p className="mt-2 text-red-700 dark:text-red-400">{error}</p>
          <p className="mt-3 text-slate-600 dark:text-slate-400">
            Generate it from the repository root with{' '}
            <code className="font-mono">python -m metrics.export_dashboard_data</code>.
          </p>
        </div>
      </Shell>
    )
  }

  if (!data) {
    return (
      <Shell>
        <p className="text-sm text-slate-500 dark:text-slate-400">Loading...</p>
      </Shell>
    )
  }

  return (
    <Shell>
      <Header batch={data.batch} />
      <MetricCards comparison={data.comparison} />
      <RecoveryLoop />
      <CauseBreakdown rows={data.cause_breakdown} />

      {data.cases.length > 0 ? (
        <CaseList cases={data.cases} />
      ) : (
        <p className="rounded-lg border border-slate-200 p-6 text-center text-sm text-slate-500 dark:border-slate-800 dark:text-slate-400">
          No cases recorded yet. Run <code className="font-mono">python -m src.run_batch</code>,
          then regenerate the snapshot.
        </p>
      )}

      <footer className="border-t border-slate-200 pt-4 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
        Rupee figures are expected recovery under a pre-registered outcome model
        (<code className="font-mono">src/outcomes.py</code>), not collected cash.
      </footer>
    </Shell>
  )
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-6 py-10">{children}</div>
  )
}
