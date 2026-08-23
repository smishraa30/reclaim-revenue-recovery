const STEPS = [
  { name: 'Detect', detail: 'Failure event arrives' },
  { name: 'Diagnose', detail: 'Table first, LLM for the tail' },
  { name: 'Decide', detail: 'One bounded action, guardrails first' },
  { name: 'Execute', detail: 'Razorpay test-mode call' },
  { name: 'Record', detail: 'Every step, stops included' },
]

/** The five-step loop from CLAUDE.md, in execution order. */
export function RecoveryLoop() {
  return (
    <section>
      <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
        Recovery loop
      </h2>

      <ol className="grid grid-cols-1 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {STEPS.map((step, index) => (
          <li
            key={step.name}
            className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
          >
            <div className="flex items-center gap-2">
              <span className="flex h-6 w-6 items-center justify-center rounded-full border border-slate-300 text-xs font-medium tabular-nums text-slate-600 dark:border-slate-700 dark:text-slate-400">
                {index + 1}
              </span>
              <span className="font-medium">{step.name}</span>
            </div>
            <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">{step.detail}</p>
          </li>
        ))}
      </ol>
    </section>
  )
}
