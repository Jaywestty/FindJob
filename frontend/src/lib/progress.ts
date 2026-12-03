/** Turning a task's step counts into a bar position and a time estimate. */
import { sourceLabel } from './format'

export interface ProgressInput {
  done: number
  total: number
  /** ms epoch */
  startedAt: number
  /** ms epoch: when `done` last changed (the current step began). */
  stepStartedAt: number
  now: number
}

export interface ProgressEstimate {
  /** 0..1 */
  fraction: number
  /** null until there is enough history to guess */
  remainingMs: number | null
}

/** Guess for one step before any has finished (a job-board search). */
const FIRST_STEP_MS = 20_000

/**
 * Steps take very different times (one job-board search can take a
 * minute), and the API is polled every 2 s, so the bar would sit still for
 * long stretches. Within the current step it creeps towards (never past)
 * 90 % of the step, using the average time of the finished steps.
 */
export function estimateProgress(p: ProgressInput): ProgressEstimate {
  if (p.total <= 0) return { fraction: 0, remainingMs: null }
  const done = Math.min(p.done, p.total)
  const avgStep = done > 0 ? Math.max(1000, (p.stepStartedAt - p.startedAt) / done) : FIRST_STEP_MS
  const inStep = Math.max(0, p.now - p.stepStartedAt)
  const partial = done < p.total ? Math.min(0.9, inStep / avgStep) : 0
  const fraction = Math.min(0.99, (done + partial) / p.total)
  const elapsed = p.now - p.startedAt
  const remainingMs =
    done >= 1 && elapsed >= 15_000
      ? Math.max(0, avgStep * (p.total - done) - Math.min(inStep, avgStep * 0.9))
      : null
  return { fraction, remainingMs }
}

export function formatRemaining(ms: number | null): string | null {
  if (ms === null) return null
  if (ms < 60_000) return 'less than a minute left'
  return `about ${Math.ceil(ms / 60_000)} min left`
}

/** What the API's step key means, in words. */
export function stepLabel(step: string | undefined): string {
  if (!step) return 'Starting…'
  if (step === 'ats-check') return 'Checking company career pages'
  if (step === 'save') return 'Filtering and saving new jobs'
  if (step === 'score') return 'Scoring new jobs against your profile'
  if (step.startsWith('jobspy:')) {
    const [term, where] = step.slice('jobspy:'.length).split(' @ ')
    return where ? `Searching job boards for “${term}” in ${where}` : `Searching job boards for “${term}”`
  }
  return `Checking ${sourceLabel(step)}`
}
