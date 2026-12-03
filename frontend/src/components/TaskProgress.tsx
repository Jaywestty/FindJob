/** Progress of the background fetch / rescore: a bar, the step running and
 *  a time estimate, shown in a banner above every page while it runs. */
import { useEffect, useState } from 'react'
import type { Health, TaskState } from '../api/client'
import { useHealth } from '../api/hooks'
import { estimateProgress, formatRemaining, stepLabel } from '../lib/progress'
import { cx, Spinner } from './ui'

/** Re-render every `ms` so relative times ("4 min ago") stay true. */
export function useNow(ms = 30_000): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), ms)
    return () => clearInterval(t)
  }, [ms])
  return now
}

export type RunningTask = TaskState & { name: string }

export function runningTask(health?: Health): RunningTask | null {
  if (!health) return null
  const entry = Object.entries(health.tasks).find(([, t]) => t.state === 'running')
  return entry ? { name: entry[0], ...entry[1] } : null
}

/** 0..1 for a known position, undefined for "working, length unknown". */
export function ProgressBar({
  value,
  label,
  className,
}: {
  value?: number
  label: string
  className?: string
}) {
  const known = value !== undefined
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={known ? Math.round(value * 100) : undefined}
      className={cx('relative h-2 overflow-hidden rounded-full bg-well', className)}
    >
      {known ? (
        <div
          className="h-full rounded-full bg-accent transition-[width] duration-1000 ease-linear"
          style={{ width: `${Math.max(2, value * 100)}%` }}
        />
      ) : (
        <div className="progress-indeterminate absolute inset-y-0 w-1/3 rounded-full bg-accent" />
      )}
    </div>
  )
}

/**
 * Where a running task is. Ticks every second so the bar keeps moving
 * between the 2-second /health polls.
 */
export function useTaskProgress(task: RunningTask | null) {
  const now = useNow(1000)
  const done = task?.progress?.done ?? null
  // When the step count last changed = when the current step began.
  const [step, setStep] = useState<{ done: number | null; at: number }>(() => ({ done, at: Date.now() }))
  if (step.done !== done) setStep({ done, at: now })

  if (!task) return null
  const startedAt = (task.started ?? now / 1000) * 1000
  const p = task.progress
  if (!p) return { fraction: undefined, remaining: null, label: null, done: 0, total: 0 }
  const est = estimateProgress({
    done: p.done,
    total: p.total,
    startedAt,
    stepStartedAt: Math.max(step.at, startedAt),
    now,
  })
  return {
    fraction: est.fraction,
    remaining: formatRemaining(est.remainingMs),
    label: stepLabel(p.step),
    done: p.done,
    total: p.total,
  }
}

const TITLES: Record<string, string> = {
  ingest: 'Fetching new jobs',
  rescore: 'Re-ranking your jobs',
}

export function TaskBanner() {
  const { data: health } = useHealth()
  const task = runningTask(health)
  const progress = useTaskProgress(task)
  if (!task || !progress) return null

  const known = progress.fraction !== undefined
  return (
    <section
      aria-label="Background task"
      className="mb-6 rounded-xl border border-accent-line bg-accent-tint/40 px-5 py-4"
    >
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 className="flex items-center gap-2 font-display text-base font-semibold">
          <Spinner className="text-accent" />
          {TITLES[task.name] ?? 'Working'}
        </h2>
        {progress.label && (
          <p className="min-w-0 truncate text-sm text-ink-2" aria-live="polite">
            {progress.label}
          </p>
        )}
        <p className="ml-auto text-sm text-muted tabular-nums">
          {known && (
            <span className="font-mono text-accent-text">{Math.round(progress.fraction! * 100)}%</span>
          )}
          {known && progress.total > 0 && (
            <span>
              {' '}
              · step {Math.min(progress.done + 1, progress.total)} of {progress.total}
            </span>
          )}
          {progress.remaining && <span> · {progress.remaining}</span>}
        </p>
      </div>
      <ProgressBar
        className="mt-3"
        value={progress.fraction}
        label={TITLES[task.name] ?? 'Working'}
      />
      <p className="mt-2 text-xs text-faint">
        {task.name === 'ingest'
          ? 'You can keep using JobTool. New jobs appear in the list when this finishes.'
          : 'You can keep using JobTool. Match scores update when this finishes.'}
      </p>
    </section>
  )
}
