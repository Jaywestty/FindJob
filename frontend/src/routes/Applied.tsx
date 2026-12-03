/** Every job marked applied, as a board by status (drag or "Move to") or a table. */
import { useState, type DragEvent } from 'react'
import { Link } from 'react-router'
import type { Job } from '../api/client'
import { useJobs, useUpdateJob } from '../api/hooks'
import { Button, cx, EmptyState, ErrorState, inputClass, MatchBadge, Spinner } from '../components/ui'
import { formatDate, sourceLabel, STATUS_LABELS, STATUS_ORDER } from '../lib/format'

const COLUMNS = ['none', ...STATUS_ORDER] as const
type Column = (typeof COLUMNS)[number]

const DOT: Record<Column, string> = {
  none: 'bg-faint',
  pending: 'bg-muted',
  no_response: 'border border-faint',
  rejected: 'bg-bad-text',
  interview_scheduled: 'bg-mid-text',
  interview_completed: 'bg-mid-text',
  offer: 'bg-accent',
}

const columnOf = (job: Job): Column =>
  (COLUMNS as readonly string[]).includes(job.interview_status ?? '')
    ? (job.interview_status as Column)
    : 'none'

function StatusSelect({ job, label }: { job: Job; label: string }) {
  const update = useUpdateJob()
  return (
    <select
      aria-label={label}
      value={job.interview_status ?? ''}
      onClick={(e) => e.stopPropagation()}
      onChange={(e) =>
        update.mutate({ id: job.id, patch: { interview_status: e.target.value || null } })
      }
      className={cx(inputClass, 'h-8 text-[13px]')}
    >
      <option value="">{STATUS_LABELS.none}</option>
      {STATUS_ORDER.map((s) => (
        <option key={s} value={s}>
          {STATUS_LABELS[s]}
        </option>
      ))}
    </select>
  )
}

function Board({ jobs }: { jobs: Job[] }) {
  const update = useUpdateJob()
  const [over, setOver] = useState<Column | null>(null)
  const [dragging, setDragging] = useState<number | null>(null)

  const onDrop = (col: Column) => (e: DragEvent) => {
    e.preventDefault()
    setOver(null)
    const id = Number(e.dataTransfer.getData('text/plain'))
    const job = jobs.find((j) => j.id === id)
    if (!job || columnOf(job) === col) return
    update.mutate({ id, patch: { interview_status: col === 'none' ? null : col } })
  }

  return (
    <div className="grid auto-cols-[minmax(176px,1fr)] grid-flow-col gap-3 overflow-x-auto pb-2">
      {COLUMNS.map((col) => {
        const items = jobs.filter((j) => columnOf(j) === col)
        return (
          <section
            key={col}
            aria-label={STATUS_LABELS[col]}
            onDragOver={(e) => {
              e.preventDefault()
              setOver(col)
            }}
            onDragLeave={() => setOver((c) => (c === col ? null : c))}
            onDrop={onDrop(col)}
            className={cx(
              'flex min-h-80 flex-col rounded-xl border p-2 transition-colors',
              over === col ? 'border-accent-line bg-accent-tint/40' : 'border-line bg-well',
            )}
          >
            <h2 className="flex items-center gap-2 px-2 py-1.5 text-[13px] font-medium text-ink-2">
              <span className={cx('size-2 rounded-full', DOT[col])} aria-hidden />
              {STATUS_LABELS[col]}
              <span className="ml-auto font-mono text-faint">{items.length}</span>
            </h2>
            <div className="mt-1 flex flex-1 flex-col gap-2">
              {items.map((job) => (
                <article
                  key={job.id}
                  draggable
                  onDragStart={(e) => {
                    e.dataTransfer.setData('text/plain', String(job.id))
                    e.dataTransfer.effectAllowed = 'move'
                    setDragging(job.id)
                  }}
                  onDragEnd={() => setDragging(null)}
                  className={cx(
                    'cursor-grab rounded-lg border border-line bg-card p-3 active:cursor-grabbing',
                    dragging === job.id && 'opacity-50',
                  )}
                >
                  <div className="flex items-start justify-between gap-2">
                    <Link
                      to={`/jobs/${job.id}`}
                      className="line-clamp-2 text-sm leading-snug font-medium hover:text-accent-text"
                    >
                      {job.title ?? 'Untitled job'}
                    </Link>
                    <MatchBadge score={job.match_percentage} />
                  </div>
                  <p className="mt-1 truncate text-xs text-muted">{job.company ?? sourceLabel(job.source)}</p>
                  <p className="mt-0.5 text-xs text-faint">Applied {formatDate(job.applied_date)}</p>
                  <div className="mt-2">
                    <StatusSelect job={job} label={`Move ${job.title ?? 'job'} to`} />
                  </div>
                </article>
              ))}
              {items.length === 0 && (
                <p className="grid flex-1 place-items-center rounded-lg border border-dashed border-line-soft p-4 text-center text-xs text-faint">
                  Drag a card here
                </p>
              )}
            </div>
          </section>
        )
      })}
    </div>
  )
}

function Table({ jobs }: { jobs: Job[] }) {
  return (
    <div className="overflow-hidden rounded-xl border border-line bg-panel">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-line text-xs text-faint">
          <tr>
            <th scope="col" className="px-4 py-2.5 font-medium">Role</th>
            <th scope="col" className="px-4 py-2.5 font-medium">Company</th>
            <th scope="col" className="w-32 px-4 py-2.5 font-medium">Applied</th>
            <th scope="col" className="w-20 px-4 py-2.5 font-medium">Match</th>
            <th scope="col" className="w-56 px-4 py-2.5 font-medium">Status</th>
          </tr>
        </thead>
        <tbody>
          {jobs.map((job) => (
            <tr key={job.id} className="border-b border-line-soft last:border-0">
              <td className="px-4 py-2.5">
                <Link to={`/jobs/${job.id}`} className="font-medium hover:text-accent-text">
                  {job.title ?? 'Untitled job'}
                </Link>
              </td>
              <td className="px-4 py-2.5 text-ink-2">{job.company ?? '—'}</td>
              <td className="px-4 py-2.5 text-muted">{formatDate(job.applied_date)}</td>
              <td className="px-4 py-2.5">
                <MatchBadge score={job.match_percentage} />
              </td>
              <td className="px-4 py-2.5">
                <StatusSelect job={job} label={`Status of ${job.title ?? 'job'}`} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function AppliedPage() {
  const [view, setView] = useState<'board' | 'table'>('board')
  const { data, isPending, error, refetch } = useJobs({ applied: true, limit: 2000, sort: 'added' })

  const jobs = [...(data?.jobs ?? [])].sort((a, b) =>
    (b.applied_date ?? '').localeCompare(a.applied_date ?? ''),
  )

  return (
    <div>
      <div className="mb-5 flex items-center gap-3">
        <h1 className="font-display text-2xl font-semibold">Applied</h1>
        {data && <span className="text-sm text-muted">{data.total.toLocaleString()} applications</span>}
        <div role="group" aria-label="View" className="ml-auto flex rounded-lg border border-line p-0.5">
          {(['board', 'table'] as const).map((v) => (
            <Button
              key={v}
              size="sm"
              variant="ghost"
              aria-pressed={view === v}
              onClick={() => setView(v)}
              className={cx('h-7', view === v && 'bg-raised text-ink')}
            >
              {v === 'board' ? 'Board' : 'Table'}
            </Button>
          ))}
        </div>
      </div>

      {error ? (
        <ErrorState message={error.message} onRetry={() => void refetch()} />
      ) : isPending ? (
        <div className="grid place-items-center py-24 text-muted">
          <Spinner />
        </div>
      ) : jobs.length === 0 ? (
        <EmptyState title="No applications yet">
          Open a job on the <Link to="/" className="text-accent hover:underline">Jobs</Link> page and tick
          “I've applied”. It shows up here so you can track what happens next.
        </EmptyState>
      ) : view === 'board' ? (
        <Board jobs={jobs} />
      ) : (
        <Table jobs={jobs} />
      )}
    </div>
  )
}
