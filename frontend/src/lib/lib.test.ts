import { describe, expect, it } from 'vitest'
import { errorMessage } from '../api/client'
import {
  formatMatch,
  formatSalary,
  matchBand,
  relativeDay,
  seniorityForYears,
  sourceLabel,
  statusLabel,
} from './format'
import { DEFAULTS, parseFilters, toApiFilters, toParams } from './jobFilters'

describe('format', () => {
  it('bands match scores at 85 and 70', () => {
    expect(matchBand(null)).toBe('none')
    expect(matchBand(85)).toBe('high')
    expect(matchBand(84.9)).toBe('mid')
    expect(matchBand(70)).toBe('mid')
    expect(matchBand(69)).toBe('low')
    expect(formatMatch(72.6)).toBe('73%')
    expect(formatMatch(null)).toBe('—')
  })

  it('names sources, including board:company ones', () => {
    expect(sourceLabel('linkedin')).toBe('LinkedIn')
    expect(sourceLabel('greenhouse:stripe')).toBe('Stripe (Greenhouse)')
    expect(sourceLabel('some_new_board')).toBe('Some New Board')
    expect(sourceLabel(null)).toBe('Unknown source')
  })

  it('labels statuses, with null as no status', () => {
    expect(statusLabel(null)).toBe('No status yet')
    expect(statusLabel('interview_completed')).toBe('Interview done')
  })

  it('describes days relative to now', () => {
    const now = new Date('2026-12-03T12:00:00Z')
    expect(relativeDay('2026-12-03T08:00:00Z', now)).toBe('today')
    expect(relativeDay('2026-12-02T08:00:00Z', now)).toBe('yesterday')
    expect(relativeDay('2026-11-28T08:00:00Z', now)).toBe('5 days ago')
    expect(relativeDay(null, now)).toBe('—')
    expect(relativeDay('not a date', now)).toBe('—')
  })

  it('formats salary ranges', () => {
    expect(formatSalary(50000, 70000)).toBe('50k–70k')
    expect(formatSalary(null, null)).toBeNull()
    expect(formatSalary(60000, null)).toBe('from 60k')
  })

  it('mirrors the server seniority rules', () => {
    expect(seniorityForYears(0.5).exclude).toContain('manager')
    expect(seniorityForYears(0.5).excludeInterns).toBe(false)
    expect(seniorityForYears(3).exclude).toContain('senior')
    expect(seniorityForYears(5).exclude).not.toContain('senior')
    expect(seniorityForYears(10).exclude).toEqual(['director', 'vp', 'chief'])
    expect(seniorityForYears(null).maxYears).toBe(5) // 2 years assumed
    // "architect" is a real role title for engineering profiles.
    expect(seniorityForYears(2).exclude).toContain('architect')
    expect(seniorityForYears(2, ['civil_structural']).exclude).not.toContain('architect')
    expect(seniorityForYears(2, ['construction_pm']).exclude).not.toContain('architect')
    expect(seniorityForYears(2, ['backend']).exclude).toContain('architect')
  })
})

describe('job filters in the URL', () => {
  it('round-trips through search params', () => {
    const state = {
      ...DEFAULTS,
      min: 70,
      status: 'open' as const,
      region: ['europe', 'global'],
      source: ['linkedin'],
      from: '2026-11-01',
      q: 'python',
      sort: 'match' as const,
      page: 3,
    }
    expect(parseFilters(toParams(state))).toEqual(state)
  })

  it('keeps defaults out of the URL and ignores junk', () => {
    expect(toParams(DEFAULTS).toString()).toBe('')
    const parsed = parseFilters(new URLSearchParams('min=900&status=nope&sort=x&from=yesterday&page=-2'))
    expect(parsed).toEqual({ ...DEFAULTS, min: 100 })
  })

  it('turns state into API query params', () => {
    expect(toApiFilters({ ...DEFAULTS, status: 'applied', page: 2, q: '  go  ' })).toEqual({
      sort: 'posted',
      limit: 25,
      offset: 25,
      applied: true,
      q: 'go',
    })
  })
})

describe('errorMessage', () => {
  it('reads every FastAPI detail shape', () => {
    expect(errorMessage({ detail: 'ingest already running' }, 409)).toBe('ingest already running')
    expect(errorMessage({ detail: ['add at least one target role', 'x'] }, 422)).toBe(
      'add at least one target role; x',
    )
    expect(errorMessage({ detail: [{ msg: 'field required', loc: ['body'] }] }, 422)).toBe('field required')
    expect(errorMessage(undefined, 500)).toBe('Request failed (500).')
  })
})
