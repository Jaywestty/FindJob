/**
 * One application run: the step timeline, the current handoff and the actions
 * a person can take (run the next step, approve/reject a handoff, cancel).
 */
import { Link } from 'react-router'
import type { ApplicationRunDetail, ApplicationStep, Handoff } from '../api/client'
import { useAdvanceApplication, useApplication, useCancelApplication } from '../api/hooks'
import { Button, cx, ErrorState, Spinner } from './ui'

const RUN_STATUS: Record<string, { label: string; dot: string; chip: string }> = {
  planned: { label: 'Planned', dot: 'bg-faint', chip: 'border-line text-muted' },
  running: {
    label: 'Running',
    dot: 'bg-accent animate-pulse',
    chip: 'border-accent-line bg-accent-tint text-accent-text',
  },
  waiting_for_user: {
    label: 'Waiting for you',
    dot: 'bg-warn',
    chip: 'border-warn-line bg-warn-tint text-warn-text',
  },
  completed: {
    label: 'Completed',
    dot: 'bg-accent',
    chip: 'border-accent-line bg-accent-tint text-accent-text',
  },
  failed: {
    label: 'Failed',
    dot: 'bg-bad-text',
    chip: 'border-line bg-bad-tint text-bad-text',
  },
  cancelled: { label: 'Cancelled', dot: 'bg-faint', chip: 'border-line text-faint' },
}

const FALLBACK_STATUS = { label: 'Unknown', dot: 'bg-faint', chip: 'border-line text-muted' }

const STEP_DOT: Record<string, string> = {
  pending: 'border border-line bg-transparent',
  running: 'bg-accent animate-pulse',
  done: 'bg-accent',
  waiting_for_user: 'bg-warn',
  failed: 'bg-bad-text',
  skipped: 'bg-line',
}

const STEP_LABEL: Record<string, string> = {
  pending: 'Pending',
  running: 'Running',
  done: 'Done',
  waiting_for_user: 'Waiting for you',
  failed: 'Failed',
  skipped: 'Skipped',
}

const STEP_TEXT: Record<string, string> = {
  running: 'text-accent-text',
  done: 'text-accent-text',
  waiting_for_user: 'text-warn-text',
  failed: 'text-bad-text',
}

const TERMINAL = ['completed', 'failed', 'cancelled']

export function RunStatusChip({ status }: { status: string }) {
  const style = RUN_STATUS[status] ?? FALLBACK_STATUS
  return (
    <span
      className={cx(
        'inline-flex h-6 shrink-0 items-center gap-1.5 rounded-full border px-2.5 text-xs',
        style.chip,
      )}
    >
      <span className={cx('size-1.5 rounded-full', style.dot)} aria-hidden />
      {style.label}
    </span>
  )
}

function StepRow({ step }: { step: ApplicationStep }) {
  return (
    <li className="relative">
      <span
        aria-hidden
        className={cx(
          'absolute top-1.5 -left-[21px] size-2.5 rounded-full',
          STEP_DOT[step.status] ?? 'bg-faint',
        )}
      />
      <div className="flex flex-wrap items-baseline gap-x-2">
        <span className="font-mono text-[13px] text-ink">{step.name.replace(/_/g, ' ')}</span>
        <span className={cx('text-xs', STEP_TEXT[step.status] ?? 'text-faint')}>
          {STEP_LABEL[step.status] ?? step.status}
        </span>
      </div>
      {step.detail && <p className="mt-0.5 text-xs leading-relaxed text-muted">{step.detail}</p>}
    </li>
  )
}

function HandoffCard({ handoff }: { handoff: Handoff }) {
  return (
    <div className="mt-4 rounded-lg border border-warn-line bg-warn-tint p-3">
      <p className="text-xs font-semibold tracking-wide text-warn-text uppercase">
        {(handoff.kind ?? 'action').replace(/_/g, ' ')}
      </p>
      <p className="mt-1 text-sm text-ink-2">{handoff.message}</p>
      {handoff.url && (
        <a
          href={handoff.url}
          target="_blank"
          rel="noopener noreferrer"
          className="mt-2 inline-block text-sm font-medium text-accent hover:underline"
        >
          Open the page
        </a>
      )}
    </div>
  )
}

function RunBody({ run }: { run: ApplicationRunDetail }) {
  const advance = useAdvanceApplication()
  const cancel = useCancelApplication()
  const busy = advance.isPending || cancel.isPending
  const waiting = run.steps.find((s) => s.status === 'waiting_for_user')
  const handoff = (waiting?.handoff ?? null) as Handoff | null
  const active = !TERMINAL.includes(run.status)
  const actionError = advance.error ?? cancel.error

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <RunStatusChip status={run.status} />
        {run.route && <span className="text-xs text-faint">via {run.route}</span>}
      </div>
      <Link
        to={`/jobs/${run.job_id}`}
        className="mt-3 block font-display text-lg leading-snug font-semibold hover:text-accent-text"
      >
        {run.job_title ?? `Job ${run.job_id}`}
      </Link>
      <p className="text-sm text-muted">{run.job_company ?? 'Unknown company'}</p>

      {handoff && <HandoffCard handoff={handoff} />}

      {active && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          {waiting ? (
            <>
              <Button
                variant="primary"
                disabled={busy}
                onClick={() => advance.mutate({ id: run.id, decision: 'approved' })}
              >
                Approve and continue
              </Button>
              <Button
                variant="danger"
                disabled={busy}
                onClick={() => advance.mutate({ id: run.id, decision: 'rejected' })}
              >
                Reject
              </Button>
            </>
          ) : (
            <Button variant="primary" disabled={busy} onClick={() => advance.mutate({ id: run.id })}>
              {advance.isPending ? (
                <>
                  <Spinner /> Working…
                </>
              ) : (
                'Run next step'
              )}
            </Button>
          )}
          <Button
            variant="ghost"
            className="ml-auto"
            disabled={busy}
            onClick={() => cancel.mutate(run.id)}
          >
            Cancel run
          </Button>
        </div>
      )}

      {actionError && (
        <p role="alert" className="mt-2 text-sm text-bad-text">
          {actionError.message}
        </p>
      )}

      <h3 className="mt-6 mb-3 text-sm font-semibold">Steps</h3>
      <ol className="space-y-3 border-l border-line pl-4">
        {run.steps.map((step) => (
          <StepRow key={step.id} step={step} />
        ))}
      </ol>

      <details className="mt-5 rounded-lg border border-line bg-well p-3">
        <summary className="cursor-pointer text-sm font-medium">Event log</summary>
        <ul className="mt-2 space-y-1 font-mono text-[11px] text-muted">
          {run.events.map((event) => (
            <li key={event.id}>
              <span className="text-faint">{event.created_at?.slice(11, 19) ?? ''}</span>{' '}
              {event.event}
              {event.detail ? ` · ${event.detail}` : ''}
            </li>
          ))}
        </ul>
      </details>
    </>
  )
}

export function ApplicationDetailPanel({ id, onClose }: { id: number; onClose: () => void }) {
  const { data: run, isPending, error, refetch } = useApplication(id)

  return (
    <aside
      aria-label="Application run"
      className="sticky top-20 max-h-[calc(100vh-6rem)] overflow-y-auto rounded-xl border border-line bg-panel"
    >
      <div className="flex items-center justify-between px-4 pt-3">
        <span className="font-mono text-xs text-faint">run #{id}</span>
        <Button size="sm" variant="ghost" onClick={onClose} aria-label="Close run">
          Close
        </Button>
      </div>
      <div className="px-5 pb-5">
        {isPending ? (
          <div className="grid place-items-center py-16 text-muted">
            <Spinner />
          </div>
        ) : error ? (
          <ErrorState message={error.message} onRetry={() => void refetch()} />
        ) : (
          <RunBody run={run} />
        )}
      </div>
    </aside>
  )
}
