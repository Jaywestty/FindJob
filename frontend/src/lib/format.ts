/** Display helpers shared by every screen. Pure functions, no React. */

export type MatchBand = 'high' | 'mid' | 'low' | 'none'

/** ≥85 strong (accent), 70–84 good (blue), below that neutral. */
export function matchBand(score: number | null | undefined): MatchBand {
  if (score === null || score === undefined) return 'none'
  if (score >= 85) return 'high'
  if (score >= 70) return 'mid'
  return 'low'
}

export function formatMatch(score: number | null | undefined): string {
  return score === null || score === undefined ? '—' : `${Math.round(score)}%`
}

export const SCOPE_LABELS: Record<string, string> = {
  worldwide: 'Worldwide',
  restricted: 'Restricted',
  unknown: 'Unclear',
}

export const SCOPE_HINTS: Record<string, string> = {
  worldwide: 'Remote and open to applicants from anywhere.',
  restricted: 'Remote, but limited to certain countries or time zones.',
  unknown: 'Remote, but the posting does not say where you can work from.',
}

export const STATUS_ORDER = [
  'pending',
  'no_response',
  'rejected',
  'interview_scheduled',
  'interview_completed',
  'offer',
] as const

export const STATUS_LABELS: Record<string, string> = {
  none: 'No status yet',
  pending: 'Pending',
  no_response: 'No response',
  rejected: 'Rejected',
  interview_scheduled: 'Interview scheduled',
  interview_completed: 'Interview done',
  offer: 'Offer',
}

export function statusLabel(status: string | null | undefined): string {
  return STATUS_LABELS[status ?? 'none'] ?? status ?? STATUS_LABELS.none
}

export const SOURCE_LABELS: Record<string, string> = {
  linkedin: 'LinkedIn',
  indeed: 'Indeed',
  glassdoor: 'Glassdoor',
  google: 'Google',
  zip_recruiter: 'ZipRecruiter',
  remoteok: 'RemoteOK',
  remotive: 'Remotive',
  weworkremotely: 'We Work Remotely',
  arbeitnow: 'Arbeitnow',
  nordictechjobs: 'Nordic Tech Jobs',
  hackernews: 'Hacker News',
  himalayas: 'Himalayas',
  jobberman: 'Jobberman',
  myjobmag: 'MyJobMag',
  hotnigerianjobs: 'HotNigerianJobs',
  jobicy: 'Jobicy',
  englishjobs: 'EnglishJobs',
  pythonorg: 'Python.org',
  workingnomads: 'Working Nomads',
  ashby: 'Ashby',
  greenhouse: 'Greenhouse',
  lever: 'Lever',
  openai: 'OpenAI',
}

/** The board only: "greenhouse:stripe" → "Greenhouse". For rows that
 *  already show the company. */
export function boardLabel(source: string | null | undefined): string {
  return sourceLabel(source?.split(':', 1)[0])
}

/** "linkedin" → "LinkedIn"; "greenhouse:stripe" → "Stripe (Greenhouse)". */
export function sourceLabel(source: string | null | undefined): string {
  if (!source) return 'Unknown source'
  const [board, company] = source.split(':', 2)
  const name = (s: string) => SOURCE_LABELS[s] ?? titleCase(s.replace(/[_-]+/g, ' '))
  return company ? `${name(company)} (${name(board)})` : name(board)
}

export function regionLabel(region: string): string {
  if (region === 'global') return 'Global'
  if (region === 'other') return 'Other'
  return titleCase(region.replace(/[_-]+/g, ' '))
}

export function titleCase(s: string): string {
  return s.replace(/\b\w/g, (c) => c.toUpperCase())
}

function toDate(value: string | number | null | undefined): Date | null {
  if (value === null || value === undefined || value === '') return null
  const d = typeof value === 'number' ? new Date(value * 1000) : new Date(value)
  return Number.isNaN(d.getTime()) ? null : d
}

/** "3 Dec 2026" */
export function formatDate(value: string | null | undefined): string {
  const d = toDate(value)
  if (!d) return '—'
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}

/** "today", "yesterday", "5 days ago", then a date past 30 days. */
export function relativeDay(value: string | null | undefined, now = new Date()): string {
  const d = toDate(value)
  if (!d) return '—'
  const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime()
  const days = Math.round((start(now) - start(d)) / 86_400_000)
  if (days <= 0) return 'today'
  if (days === 1) return 'yesterday'
  if (days < 30) return `${days} days ago`
  return formatDate(value)
}

/** For task times (epoch seconds): "just now", "4 min ago", "2 h ago". */
export function relativeTime(value: string | number | null | undefined, now = Date.now()): string {
  const d = toDate(value)
  if (!d) return 'never'
  const s = Math.max(0, Math.round((now - d.getTime()) / 1000))
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86_400) return `${Math.floor(s / 3600)} h ago`
  return relativeDay(d.toISOString(), new Date(now))
}

export function formatSalary(min: number | null, max: number | null): string | null {
  const k = (n: number) => (n >= 1000 ? `${Math.round(n / 1000)}k` : String(Math.round(n)))
  if (min && max) return min === max ? k(min) : `${k(min)}–${k(max)}`
  if (min) return `from ${k(min)}`
  if (max) return `up to ${k(max)}`
  return null
}

/** Mirror of job_profile.generate.seniority_for_years, for the review
 *  screen's "titles you won't see" preview. The server is the authority. */
export const ARCHITECT_ROLE_FAMILIES = [
  'civil_structural',
  'construction_pm',
  'quantity_surveying',
]

export function seniorityForYears(
  years: number | null | undefined,
  families: string[] = [],
) {
  const y = years === null || years === undefined || Number.isNaN(years) ? 2 : years
  let exclude: string[]
  let interns: boolean
  if (y < 1) {
    exclude = ['senior', 'staff', 'principal', 'lead', 'director', 'head of', 'vp', 'architect', 'manager', 'chief']
    interns = false
  } else if (y < 4) {
    exclude = ['senior', 'staff', 'principal', 'lead', 'director', 'head of', 'vp', 'architect', 'chief']
    interns = true
  } else if (y < 8) {
    exclude = ['staff', 'principal', 'director', 'head of', 'vp', 'chief']
    interns = true
  } else {
    exclude = ['director', 'vp', 'chief']
    interns = true
  }
  // "architect" is a software seniority title only; engineering profiles
  // can legitimately target Project Architect / Site Architect titles.
  if (families.some((f) => ARCHITECT_ROLE_FAMILIES.includes(f))) {
    exclude = exclude.filter((k) => k !== 'architect')
  }
  return { exclude, excludeInterns: interns, maxYears: Math.max(2, Math.round(y) + 3) }
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString()} ${n === 1 ? one : many}`
}
