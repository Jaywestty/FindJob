/** Jobs-page filters <-> URL search params, so every view can be bookmarked. */
import type { JobFilters } from '../api/hooks'

export const PAGE_SIZE = 25

export type StatusFilter = 'all' | 'open' | 'applied'
export type Sort = 'match' | 'posted' | 'added'

export interface FilterState {
  min: number
  status: StatusFilter
  region: string[]
  source: string[]
  from: string
  to: string
  q: string
  sort: Sort
  page: number
}

export const DEFAULTS: FilterState = {
  min: 0,
  status: 'all',
  region: [],
  source: [],
  from: '',
  to: '',
  q: '',
  // Freshest first: new postings are the ones worth acting on today.
  sort: 'posted',
  page: 1,
}

const SORTS: Sort[] = ['match', 'posted', 'added']
const STATUSES: StatusFilter[] = ['all', 'open', 'applied']
const isDate = (s: string | null) => !!s && /^\d{4}-\d{2}-\d{2}$/.test(s)

export function parseFilters(params: URLSearchParams): FilterState {
  const num = (k: string, lo: number, hi: number, d: number) => {
    const n = Number(params.get(k))
    return params.has(k) && Number.isFinite(n) ? Math.min(hi, Math.max(lo, Math.round(n))) : d
  }
  const status = params.get('status') as StatusFilter
  const sort = params.get('sort') as Sort
  return {
    min: num('min', 0, 100, 0),
    status: STATUSES.includes(status) ? status : 'all',
    region: params.getAll('region'),
    source: params.getAll('source'),
    from: isDate(params.get('from')) ? params.get('from')! : '',
    to: isDate(params.get('to')) ? params.get('to')! : '',
    q: (params.get('q') ?? '').slice(0, 200),
    sort: SORTS.includes(sort) ? sort : 'posted',
    page: num('page', 1, 10_000, 1),
  }
}

/** Only non-default values go in the URL. */
export function toParams(state: FilterState): URLSearchParams {
  const p = new URLSearchParams()
  if (state.min) p.set('min', String(state.min))
  if (state.status !== 'all') p.set('status', state.status)
  state.region.forEach((r) => p.append('region', r))
  state.source.forEach((s) => p.append('source', s))
  if (state.from) p.set('from', state.from)
  if (state.to) p.set('to', state.to)
  if (state.q.trim()) p.set('q', state.q.trim())
  if (state.sort !== DEFAULTS.sort) p.set('sort', state.sort)
  if (state.page > 1) p.set('page', String(state.page))
  return p
}

export function toApiFilters(state: FilterState): JobFilters {
  const f: JobFilters = {
    sort: state.sort,
    limit: PAGE_SIZE,
    offset: (state.page - 1) * PAGE_SIZE,
  }
  if (state.min) f.min_score = state.min
  if (state.status !== 'all') f.applied = state.status === 'applied'
  if (state.region.length) f.region = state.region
  if (state.source.length) f.source = state.source
  if (state.from) f.date_from = state.from
  if (state.to) f.date_to = state.to
  if (state.q.trim()) f.q = state.q.trim()
  return f
}

export function isFiltered(state: FilterState): boolean {
  return (
    state.min > 0 ||
    state.status !== 'all' ||
    state.region.length > 0 ||
    state.source.length > 0 ||
    !!state.from ||
    !!state.to ||
    !!state.q.trim()
  )
}
