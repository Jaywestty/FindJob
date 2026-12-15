/** Application runs: what the agent is doing and where it waits for you. */
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { useApplications } from '../api/hooks'
import { ApplicationDetailPanel, RunStatusChip } from '../components/ApplicationDetail'
import { Chip, cx, EmptyState, ErrorState, Spinner } from '../components/ui'
import { plural } from '../lib/format'

const FILTERS = [
  ['all', 'All'],
  ['waiting_for_user', 'Waiting for you'],
  ['running', 'Running'],
  ['completed', 'Completed'],
  ['failed', 'Failed'],
] as const
type Filter = (typeof FILTERS)[number][0]

export function ApplicationsPage() {
  const { runId } = useParams()
  const navigate = useNavigate()
  const selected = runId && /^\d+$/.test(runId) ? Number(runId) : null
  const [filter, setFilter] = useState<Filter>('all')
  const { data, isPending, error, refetch } = useApplications(
    filter === 'all' ? {} : { status: filter },
  )

  let body
  if (error) {
    body = <ErrorState message={error.message} onRetry={() => void refetch()} />
  } else if (isPending) {
    body = (
      <div className="grid place-items-center py-24 text-muted">
        <Spinner />
      </div>
    )
  } else if (!data.runs.length) {
    body = (
      <EmptyState title="No application runs yet">
        Open a job on the{' '}
        <button
          type="button"
          onClick={() => navigate('/')}
          className="text-accent hover:underline"
        >
          Jobs
        </button>{' '}
        page and choose “Prepare application”. The agent tailors your CV for that
        posting, checks it for ATS, and prepares the application.
      </EmptyState>
    )
  } else {
    body = (
      <ul className="overflow-hidden rounded-xl border border-line bg-panel">
        {data.runs.map((run) => (
          <li key={run.id}>
            <button
              type="button"
              onClick={() => navigate(`/applications/${run.id}`)}
              aria-current={run.id === selected ? 'true' : undefined}
              className={cx(
                'flex w-full items-center gap-3 border-b border-line-soft px-4 py-3 text-left last:border-0',
                run.id === selected ? 'bg-raised' : 'hover:bg-well',
              )}
            >
              <RunStatusChip status={run.status} />
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium text-ink">
                  {run.job_title ?? `Job ${run.job_id}`}
                </span>
                <span className="block truncate text-[13px] text-muted">
                  {[run.job_company, run.current_step?.replace(/_/g, ' ')]
                    .filter(Boolean)
                    .join(' · ') || 'No step yet'}
                </span>
              </span>
              <span className="shrink-0 font-mono text-xs text-faint">#{run.id}</span>
            </button>
          </li>
        ))}
      </ul>
    )
  }

  return (
    <div
      className={cx(
        'grid items-start gap-4 sm:gap-6',
        selected === null
          ? 'grid-cols-1'
          : 'grid-cols-1 xl:grid-cols-[minmax(0,1fr)_minmax(380px,460px)]',
      )}
    >
      <section aria-labelledby="runs-heading" className="min-w-0">
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <h1 id="runs-heading" className="font-display text-2xl font-semibold">
            Applications
          </h1>
          {data && <span className="text-sm text-muted">{plural(data.total, 'run')}</span>}
          <div role="group" aria-label="Filter runs" className="ml-auto flex flex-wrap gap-1.5">
            {FILTERS.map(([value, label]) => (
              <Chip key={value} pressed={filter === value} onClick={() => setFilter(value)}>
                {label}
              </Chip>
            ))}
          </div>
        </div>
        {body}
      </section>

      {selected !== null && (
        <ApplicationDetailPanel
          key={selected}
          id={selected}
          onClose={() => navigate('/applications')}
        />
      )}
    </div>
  )
}
