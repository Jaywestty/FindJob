import { describe, expect, it } from 'vitest'
import { estimateProgress, formatRemaining, stepLabel } from './progress'

const S = 1000
const base = { startedAt: 0 }

describe('estimateProgress', () => {
  it('is empty without a total', () => {
    expect(estimateProgress({ ...base, done: 0, total: 0, stepStartedAt: 0, now: 5 * S })).toEqual({
      fraction: 0,
      remainingMs: null,
    })
  })

  it('creeps within a step but never past 90% of it', () => {
    // 4 of 10 steps done in 40 s (10 s each); 5 s into step 5.
    const half = estimateProgress({ ...base, done: 4, total: 10, stepStartedAt: 40 * S, now: 45 * S })
    expect(half.fraction).toBeCloseTo(0.45)
    // A step running far longer than average stalls at 4.9 / 10.
    const slow = estimateProgress({ ...base, done: 4, total: 10, stepStartedAt: 40 * S, now: 400 * S })
    expect(slow.fraction).toBeCloseTo(0.49)
  })

  it('estimates the time left from the average step', () => {
    const est = estimateProgress({ ...base, done: 4, total: 10, stepStartedAt: 40 * S, now: 45 * S })
    // 6 steps × 10 s, minus the 5 s already spent on this one.
    expect(est.remainingMs).toBe(55 * S)
  })

  it('waits for some history before guessing', () => {
    expect(estimateProgress({ ...base, done: 0, total: 10, stepStartedAt: 0, now: 30 * S }).remainingMs).toBeNull()
    expect(estimateProgress({ ...base, done: 1, total: 10, stepStartedAt: 5 * S, now: 6 * S }).remainingMs).toBeNull()
  })

  it('never shows 100% before the task reports done', () => {
    const end = estimateProgress({ ...base, done: 10, total: 10, stepStartedAt: 50 * S, now: 60 * S })
    expect(end.fraction).toBe(0.99)
  })
})

describe('labels', () => {
  it('formats the time left', () => {
    expect(formatRemaining(null)).toBeNull()
    expect(formatRemaining(30 * S)).toBe('less than a minute left')
    expect(formatRemaining(150 * S)).toBe('about 3 min left')
  })

  it('names every kind of step', () => {
    expect(stepLabel('jobspy:python developer @ Lagos, Nigeria')).toBe(
      'Searching job boards for “python developer” in Lagos, Nigeria',
    )
    expect(stepLabel('greenhouse:stripe')).toBe('Checking Stripe (Greenhouse)')
    expect(stepLabel('remoteok')).toBe('Checking RemoteOK')
    expect(stepLabel('ats-check')).toBe('Checking company career pages')
    expect(stepLabel('score')).toBe('Scoring new jobs against your profile')
    expect(stepLabel(undefined)).toBe('Starting…')
  })
})
