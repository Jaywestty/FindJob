import { useCallback, useEffect, useId, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router'
import { useFilterOptions, useHealth, useJobs, useUpdateJob } from '../api/hooks'
import { JobDetailPanel } from '../components/JobDetail'
import {
  Button,
  Chip,
  cx,
  EmptyState,
  ErrorState,
  inputClass,
  Label,
  MatchBadge,
  ScopeTag,
  Spinner,
} from '../components/ui'
import { boardLabel, plural, regionLabel, relativeDay, sourceLabel } from '../lib/format'
import {
  DEFAULTS,
  isFiltered,
  PAGE_SIZE,
  parseFilters,
  toApiFilters,
  toParams,
  type FilterState,
  type StatusFilter,
} from '../lib/jobFilters'

/** Text that settles `ms` after typing stops. */
function useDebounced<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setSettled(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return settled
}

function Filters({
  state,
  update,
  reset,
}: {
  state: FilterState
  update: (patch: Partial<FilterState>) => void
  reset: () => void
}) {
  const { data: options } = useFilterOptions()
  const ids = { min: useId(), from: useId(), to: useId() }
  const [min, setMin] = useState(state.min)
  const settledMin = useDebounced(min, 250)
  useEffect(() => setMin(state.min), [state.min])
  useEffect(() => {
    if (settledMin !== state.min) update({ min: settledMin })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settledMin])

  const toggle = (list: string[], item: string) =>
    list.includes(item) ? list.filter((x) => x !== item) : [...list, item]

  const statuses: [StatusFilter, string][] = [
    ['all', 'All'],
    ['open', 'Not applied'],
    ['applied', 'Applied'],
  ]

  return (
    <aside aria-label="Filters" className="space-y-6">
      <div>
        <div className="flex items-baseline justify-between">
          <Label htmlFor={ids.min}>Minimum match</Label>
          <span className="font-mono text-sm text-accent-text">{min ? `${min}%+` : 'Any'}</span>
        </div>
        <input
          id={ids.min}
          type="range"
          min={0}
          max={95}
          step={5}
          value={min}
          onChange={(e) => setMin(Number(e.target.value))}
          className="w-full"
        />
      </div>

      <fieldset>
        <legend className="mb-2 text-[13px] font-medium text-ink-2">Status</legend>
        <div className="flex flex-wrap gap-1.5">
          {statuses.map(([value, label]) => (
            <Chip key={value} pressed={state.status === value} onClick={() => update({ status: value })}>
              {label}
            </Chip>
          ))}
        </div>
      </fieldset>

      {options && options.regions.length > 0 && (
        <fieldset>
          <legend className="mb-2 text-[13px] font-medium text-ink-2">Region</legend>
          <div className="flex flex-wrap gap-1.5">
            {options.regions.map((r) => (
              <Chip
                key={r}
                pressed={state.region.includes(r)}
                onClick={() => update({ region: toggle(state.region, r) })}
              >
                {regionLabel(r)}
              </Chip>
            ))}
          </div>
        </fieldset>
      )}

      {options && options.sources.length > 0 && (
        <fieldset>
          <legend className="mb-2 text-[13px] font-medium text-ink-2">Sources</legend>
          <div className="max-h-56 space-y-1.5 overflow-y-auto pr-1">
            {options.sources.map((s) => (
              <label key={s} className="flex items-center gap-2 text-sm text-ink-2">
                <input
                  type="checkbox"
                  checked={state.source.includes(s)}
                  onChange={() => update({ source: toggle(state.source, s) })}
                />
                <span className="truncate">{sourceLabel(s)}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )}

      <fieldset>
        <legend className="mb-2 text-[13px] font-medium text-ink-2">Posted</legend>
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label htmlFor={ids.from} className="mb-1 block text-xs text-faint">From</label>
            <input
              id={ids.from}
              type="date"
              className={cx(inputClass, 'px-2 [color-scheme:dark]')}
              value={state.from}
              max={state.to || undefined}
              onChange={(e) => update({ from: e.target.value })}
            />
          </div>
          <div>
            <label htmlFor={ids.to} className="mb-1 block text-xs text-faint">To</label>
            <input
              id={ids.to}
              type="date"
              className={cx(inputClass, 'px-2 [color-scheme:dark]')}
              value={state.to}
              min={state.from || undefined}
              onChange={(e) => update({ to: e.target.value })}
            />
          </div>
        </div>
      </fieldset>

      {isFiltered(state) && (
        <Button size="sm" variant="ghost" className="-ml-3" onClick={reset}>
          Reset filters
        </Button>
      )}
    </aside>
  )
}

export function JobsPage() {
  const [params, setParams] = useSearchParams()
  const { jobId } = useParams()
  const navigate = useNavigate()
  const state = parseFilters(params)
  const selected = jobId && /^\d+$/.test(jobId) ? Number(jobId) : null

  const [search, setSearch] = useState(state.q)
  const settledSearch = useDebounced(search, 300)

  const update = useCallback(
    (patch: Partial<FilterState>) => {
      const current = parseFilters(params)
      // Any filter change goes back to page 1.
      const next = { ...current, page: 1, ...patch }
      setParams(toParams(next), { replace: true })
    },
    [params, setParams],
  )

  const reset = () => {
    setSearch('')
    update({ ...DEFAULTS, sort: state.sort })
  }

  useEffect(() => {
    if (settledSearch.trim() !== state.q.trim()) update({ q: settledSearch })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settledSearch])

  const { data, isPending, isFetching, error, refetch } = useJobs(toApiFilters(state))
  const { data: health } = useHealth()
  const hide = useUpdateJob()

  const query = params.toString() ? `?${params.toString()}` : ''
  const open = (id: number) => navigate(`/jobs/${id}${query}`)
  const close = useCallback(() => navigate(`/${query}`), [navigate, query])

  const total = data?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const first = total ? (state.page - 1) * PAGE_SIZE + 1 : 0
  const last = Math.min(total, state.page * PAGE_SIZE)

  let body
  if (error) {
    body = <ErrorState message={error.message} onRetry={() => void refetch()} />
  } else if (isPending) {
    body = (
      <div className="grid place-items-center py-24 text-muted">
        <Spinner />
      </div>
    )
  } else if (!data.jobs.length) {
    body =
      health && health.rows === 0 ? (
        <EmptyState title="No jobs yet">
          Use <strong className="text-ink">Fetch new jobs</strong> at the top to search the job boards. It takes
          a few minutes; this list fills in when it's done.
        </EmptyState>
      ) : (
        <EmptyState title="No jobs match these filters">
          <Button size="sm" className="mt-3" onClick={reset}>
            Reset filters
          </Button>
        </EmptyState>
      )
  } else {
    body = (
      <div className="overflow-hidden rounded-xl border border-line bg-panel">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] table-fixed text-left text-sm">
          <thead className="border-b border-line text-xs text-faint">
            <tr>
              <th scope="col" className="w-20 px-4 py-2.5 font-medium">Match</th>
              <th scope="col" className="px-4 py-2.5 font-medium">Role</th>
              {selected === null && (
                <th scope="col" className="hidden w-48 px-4 py-2.5 font-medium lg:table-cell">Location</th>
              )}
              <th scope="col" className="w-28 px-4 py-2.5 font-medium">Remote</th>
              <th scope="col" className="w-28 px-4 py-2.5 font-medium">Posted</th>
              <th scope="col" className="w-28 px-4 py-2.5">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody className={cx(isFetching && 'opacity-70 transition-opacity')}>
            {data.jobs.map((job) => (
              <tr
                key={job.id}
                onClick={() => open(job.id)}
                aria-selected={job.id === selected}
                className={cx(
                  'cursor-pointer border-b border-line-soft last:border-0',
                  job.id === selected ? 'bg-raised' : 'hover:bg-well',
                )}
              >
                <td className="px-4 py-3 align-top">
                  <MatchBadge score={job.match_percentage} />
                </td>
                <td className="min-w-0 px-4 py-3">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation()
                      open(job.id)
                    }}
                    className="block max-w-full truncate text-left font-medium text-ink hover:text-accent-text"
                  >
                    {job.title ?? 'Untitled job'}
                  </button>
                  <p className="mt-0.5 flex items-center gap-2 truncate text-[13px] text-muted">
                    <span className="truncate">
                      {[job.company, boardLabel(job.source)].filter(Boolean).join(' · ')}
                    </span>
                    {job.applied && (
                      <span className="shrink-0 rounded bg-accent-tint px-1.5 text-[11px] text-accent-text">
                        Applied
                      </span>
                    )}
                  </p>
                </td>
                {selected === null && (
                  <td className="hidden truncate px-4 py-3 text-ink-2 lg:table-cell" title={job.location ?? undefined}>
                    {job.location || '—'}
                  </td>
                )}
                <td className="px-4 py-3">
                  <ScopeTag scope={job.remote_scope} isRemote={job.is_remote} />
                </td>
                <td className="px-4 py-3 whitespace-nowrap text-muted">{relativeDay(job.posted_date)}</td>
                <td className="px-4 py-3 text-right">
                  <button
                    type="button"
                    aria-label={`Not interested: ${job.title ?? 'this job'}`}
                    title="Hide this job from the list and the hunt"
                    onClick={(e) => {
                      e.stopPropagation()
                      hide.mutate({ id: job.id, patch: { not_interested: true } })
                    }}
                    className="whitespace-nowrap rounded px-2 py-1 text-[12px] text-muted hover:bg-well hover:text-ink"
                  >
                    Not interested
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-2.5 text-[13px] text-muted">
          <span>
            {first}–{last} of {total.toLocaleString()}
          </span>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              disabled={state.page <= 1}
              onClick={() => update({ page: state.page - 1 })}
            >
              Previous
            </Button>
            <span>
              Page {state.page} of {pages}
            </span>
            <Button
              size="sm"
              disabled={state.page >= pages}
              onClick={() => update({ page: state.page + 1 })}
            >
              Next
            </Button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div
      className={cx(
        'grid grid-cols-1 items-start gap-4 sm:gap-6 lg:grid-cols-[220px_minmax(0,1fr)]',
        selected !== null && 'xl:grid-cols-[220px_minmax(0,1fr)_minmax(380px,460px)]',
      )}
    >
      <Filters state={state} update={update} reset={reset} />

      <section aria-labelledby="matches-heading" className="min-w-0">
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <h1 id="matches-heading" className="font-display text-2xl font-semibold">
            Your matches
          </h1>
          {data && <span className="text-sm text-muted">{plural(data.total, 'job')}</span>}
          <div className="ml-auto flex items-center gap-2">
            <input
              type="search"
              aria-label="Search jobs"
              placeholder="Search title, company, text…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className={cx(inputClass, 'w-64')}
            />
            <select
              aria-label="Sort by"
              value={state.sort}
              onChange={(e) => update({ sort: e.target.value as FilterState['sort'] })}
              className={cx(inputClass, 'w-auto')}
            >
              <option value="posted">Newest first</option>
              <option value="match">Best match</option>
              <option value="added">Recently found</option>
            </select>
          </div>
        </div>
        {body}
      </section>

      {selected !== null && <JobDetailPanel id={selected} onClose={close} />}
    </div>
  )
}
