# JobTool web app

React 19 + Vite + TypeScript, React Router, TanStack Query, Tailwind CSS.
It talks only to the local JobTool API (`/api`); see the root
[README](../README.md) for the API and how to run everything.

```bash
npm ci
npm run dev       # http://localhost:5173, proxies /api to 127.0.0.1:8000
npm test          # Vitest + Testing Library, fetch stubbed
npm run build     # type-check + build to dist/, served by the API at /
npm run gen:api   # API running: regenerate src/api/schema.d.ts
```

| Path | What it is |
| --- | --- |
| `src/api/` | Generated `schema.d.ts`, typed client, React Query hooks |
| `src/routes/` | Pages: Jobs (+ detail), Applied, Dashboard, Profile, Setup |
| `src/components/` | App shell, profile form, job detail, shared UI |
| `src/lib/` | Formatting and URL-filter helpers (pure functions) |
| `src/test/` | Test setup, fetch stub, app-level tests |
