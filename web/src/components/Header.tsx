import type { Batch } from '../types'

interface Props {
  batch: Batch
}

/**
 * The status pill text is composed from the real counts in the snapshot --
 * it flips to "complete" on its own once the full batch has run, with no
 * code change here.
 */
export function Header({ batch }: Props) {
  const { completed, total, is_partial } = batch
  const label = `${completed} of ${total} cases -- ${is_partial ? 'full batch pending' : 'complete'}`

  const pill = is_partial
    ? 'bg-amber-100 text-amber-800 border-amber-300 dark:bg-amber-950 dark:text-amber-300 dark:border-amber-800'
    : 'bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-950 dark:text-emerald-300 dark:border-emerald-800'

  return (
    <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-6 dark:border-slate-800">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">Reclaim</h1>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">AI revenue recovery</p>
      </div>

      <span className={`rounded-full border px-3 py-1 text-xs font-medium ${pill}`}>{label}</span>
    </header>
  )
}
