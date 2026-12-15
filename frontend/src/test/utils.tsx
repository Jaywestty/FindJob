import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { vi } from 'vitest'
import type { Proposal } from '../api/client'
import { routes } from '../routes'

type Handler = (req: Request, url: URL) => unknown | Response | Promise<unknown | Response>

/** Stub fetch with handlers keyed "METHOD /path". Returns the call log. */
export function mockApi(handlers: Record<string, Handler>) {
  const calls: { method: string; path: string; url: URL; req: Request }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      const key = `${input.method} ${url.pathname}`
      calls.push({ method: input.method, path: url.pathname, url, req: input })
      const handler = handlers[key]
      if (!handler) return Response.json({ detail: `no mock for ${key}` }, { status: 404 })
      const out = await handler(input, url)
      return out instanceof Response ? out : Response.json(out)
    }),
  )
  return calls
}

export function renderApp(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return { router, qc }
}

export const OPTIONS = {
  role_families: {
    backend: ['Backend Engineer', 'Python Developer'],
    data_analysis: ['Data Analyst'],
  },
  gate_languages: ['german', 'french'],
}

export const PROPOSAL: Proposal = {
  home_location: 'Lagos, Nigeria',
  target_locations: [],
  open_to_remote: true,
  years_experience: 3,
  role_families: ['backend'],
  target_roles: ['Backend Engineer', 'Python Developer'],
  search_terms: ['python developer'],
  boost_keywords: ['Django'],
  spoken_languages: [],
  regional_sources: [{ id: 'jobberman', country: 'nigeria', enabled: true }],
  profile_text: 'Backend engineer with Python and Django.',
}

export const HEALTH = {
  status: 'ok',
  rows: 2,
  scored_rows: 2,
  last_ingested: null,
  tasks: { ingest: { state: 'idle' }, rescore: { state: 'idle' } },
}

export function job(id: number, extra: Record<string, unknown> = {}) {
  return {
    id,
    title: `Job ${id}`,
    company: `Company ${id}`,
    location: 'Remote',
    region: 'global',
    remote_scope: 'worldwide',
    url: `https://example.com/jobs/${id}`,
    posted_date: '2026-12-01T00:00:00Z',
    source: 'linkedin',
    is_remote: true,
    salary_min: null,
    salary_max: null,
    match_percentage: 80,
    applied: false,
    applied_date: null,
    interview_status: null,
    notes: null,
    not_interested: false,
    ...extra,
  }
}
