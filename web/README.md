# Reclaim — polished view

Vite + React + TypeScript + Tailwind frontend for the recovery pipeline.

It reads a **static JSON snapshot** at `public/data/dashboard.json`, written
by `metrics/export_dashboard_data.py`. There is no backend and no API — see
the root [README](../README.md#the-polished-view-react) for how to run it and
[CHALLENGES.md](../CHALLENGES.md) for why it was scoped that way.

```bash
npm install
npm run dev
```

Regenerate the data from the repository root after any batch run:

```bash
python -m metrics.export_dashboard_data
```
