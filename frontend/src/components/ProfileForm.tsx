/**
 * The editable profile ("review" step of setup, and the Profile page).
 * Every field maps 1:1 to ProfileProposal; the server re-validates on save.
 */
import { useId, useState, type FormEvent, type ReactNode } from 'react'
import type { CvAnalysis, Proposal } from '../api/client'
import { seniorityForYears, titleCase } from '../lib/format'
import { Card, cx, inputClass, Label, TagInput } from './ui'

type Options = CvAnalysis['options']
type Detected = CvAnalysis['detected']

export function familyLabel(id: string): string {
  const special: Record<string, string> = {
    ai_ml: 'AI / ML',
    qa: 'QA & testing',
    devops: 'DevOps & cloud',
    fullstack: 'Full-stack',
    civil_structural: 'Civil / structural',
    construction_pm: 'Construction & project management',
    quantity_surveying: 'Quantity surveying',
  }
  return special[id] ?? titleCase(id.replace(/_/g, ' '))
}

/** Problems the server would report, checked before sending. */
export function localProblems(p: Proposal): string[] {
  const out: string[] = []
  if (!p.home_location.trim()) out.push('Say where you live, e.g. "Lagos, Nigeria".')
  if (!p.target_roles.length) out.push('Add at least one job title.')
  if (!p.search_terms.length) out.push('Add at least one search phrase.')
  if (!p.profile_text.trim()) out.push('The profile text is empty.')
  return out
}

export function ProfileForm({
  initial,
  options,
  detected,
  checkNow = false,
  submitting,
  submitLabel,
  secondary,
  extra,
  onSubmit,
}: {
  initial: Proposal
  options: Options
  detected?: Detected
  /** Show what's missing straight away (the CV left gaps), not only after Save. */
  checkNow?: boolean
  submitting: boolean
  submitLabel: string
  secondary?: ReactNode
  extra?: ReactNode
  onSubmit: (p: Proposal) => void
}) {
  const [p, setP] = useState<Proposal>(initial)
  const [tried, setTried] = useState(checkNow)
  const set = <K extends keyof Proposal>(key: K, value: Proposal[K]) =>
    setP((prev) => ({ ...prev, [key]: value }))
  const ids = { home: useId(), years: useId(), text: useId() }

  const shown = tried ? localProblems(p) : []

  const detectedFamilies = new Set((detected?.role_families ?? []).map(([f]) => f))
  const cvSkills = (detected?.skills ?? []).map(([s]) => s)
  const sen = seniorityForYears(p.years_experience, p.role_families)

  const toggleFamily = (fam: string, on: boolean) => {
    setP((prev) => {
      const families = on
        ? [...prev.role_families, fam]
        : prev.role_families.filter((f) => f !== fam)
      const famRoles = options.role_families[fam] ?? []
      let roles = prev.target_roles
      if (on) {
        roles = [...roles, ...famRoles.filter((r) => !roles.includes(r))]
      } else {
        const keep = new Set(families.flatMap((f) => options.role_families[f] ?? []))
        roles = roles.filter((r) => !famRoles.includes(r) || keep.has(r))
      }
      return { ...prev, role_families: families, target_roles: roles }
    })
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    setTried(true)
    if (localProblems(p).length) return
    onSubmit({
      ...p,
      home_location: p.home_location.trim(),
      profile_text: p.profile_text.trim(),
    })
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      {shown.length > 0 && (
        <div
          role="alert"
          className="rounded-xl border border-warn-line bg-warn-tint px-4 py-3 text-sm text-warn-text"
        >
          <p className="font-medium">Fix these before saving:</p>
          <ul className="mt-1 list-disc pl-5">
            {shown.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </div>
      )}

      <Card title="Where you'll work" description="Jobs are searched in these places.">
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <Label htmlFor={ids.home}>Where do you live?</Label>
            <input
              id={ids.home}
              className={inputClass}
              value={p.home_location}
              placeholder="City, Country"
              onChange={(e) => set('home_location', e.target.value)}
            />
          </div>
          <TagInput
            label="Places you'd move to"
            value={p.target_locations}
            onChange={(v) => set('target_locations', v)}
            placeholder="e.g. Berlin, Germany — press Enter"
          />
        </div>
        {(p.regional_sources ?? []).length > 0 && (
          <fieldset className="mt-4">
            <legend className="text-sm font-medium text-ink">Regional job boards</legend>
            <p className="mt-0.5 text-[13px] text-muted">
              Country-specific boards for the places you search in. Untick any you don't want.
            </p>
            <div className="mt-2 flex flex-wrap gap-x-5 gap-y-2">
              {(p.regional_sources ?? []).map((r) => (
                <label key={r.id} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={r.enabled}
                    onChange={(e) =>
                      set(
                        'regional_sources',
                        (p.regional_sources ?? []).map((x) =>
                          x.id === r.id ? { ...x, enabled: e.target.checked } : x,
                        ),
                      )
                    }
                  />
                  <span className="capitalize">{r.id}</span>
                  <span className="text-muted">({r.country})</span>
                </label>
              ))}
            </div>
          </fieldset>
        )}
        <label className="mt-4 flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={p.open_to_remote}
            onChange={(e) => set('open_to_remote', e.target.checked)}
          />
          Include remote jobs
        </label>
      </Card>

      <Card
        title="Experience"
        description="Used to hide jobs that are clearly too senior for you."
      >
        <div className="flex flex-wrap items-start gap-6">
          <div className="w-40">
            <Label htmlFor={ids.years}>Years of experience</Label>
            <input
              id={ids.years}
              type="number"
              min={0}
              max={50}
              step={0.5}
              className={inputClass}
              value={p.years_experience ?? ''}
              placeholder="e.g. 3"
              onChange={(e) =>
                set('years_experience', e.target.value === '' ? null : Number(e.target.value))
              }
            />
          </div>
          <div className="min-w-64 flex-1 text-sm">
            <p className="text-ink-2">Titles you won't see:</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {sen.exclude.map((w) => (
                <span key={w} className="rounded-md bg-raised px-2 py-0.5 text-[13px] text-muted">
                  {w}
                </span>
              ))}
              {!sen.excludeInterns && (
                <span className="rounded-md bg-raised px-2 py-0.5 text-[13px] text-muted">
                  intern
                </span>
              )}
            </div>
            <p className="mt-2 text-xs text-faint">
              Jobs asking for more than {sen.maxYears} years are hidden too.
            </p>
          </div>
        </div>
      </Card>

      {options.gate_languages.length > 0 && (
        <Card
          title="Languages you can work in"
          description="English is assumed. Jobs written in, or requiring, a language you don't tick are hidden."
        >
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            {options.gate_languages.map((lang) => (
              <label key={lang} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={p.spoken_languages.includes(lang)}
                  onChange={(e) =>
                    set(
                      'spoken_languages',
                      e.target.checked
                        ? [...p.spoken_languages, lang]
                        : p.spoken_languages.filter((l) => l !== lang),
                    )
                  }
                />
                {titleCase(lang)}
              </label>
            ))}
          </div>
        </Card>
      )}

      <Card
        title="Kinds of role"
        description="Turning one on adds its usual job titles below; you can edit them after."
      >
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {Object.keys(options.role_families).map((fam) => {
            const on = p.role_families.includes(fam)
            return (
              <label
                key={fam}
                className={cx(
                  'flex cursor-pointer items-start gap-3 rounded-lg border px-3 py-2.5 transition-colors',
                  on ? 'border-accent-line bg-accent-tint' : 'border-line hover:border-faint',
                )}
              >
                <input
                  type="checkbox"
                  className="mt-0.5"
                  checked={on}
                  onChange={(e) => toggleFamily(fam, e.target.checked)}
                />
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-2 text-sm font-medium">
                    {familyLabel(fam)}
                    {detectedFamilies.has(fam) && (
                      <span className="rounded bg-raised px-1.5 text-[11px] font-normal text-accent-text">
                        In CV
                      </span>
                    )}
                  </span>
                  <span className="block truncate text-xs text-faint">
                    {(options.role_families[fam] ?? []).slice(0, 3).join(', ')}
                  </span>
                </span>
              </label>
            )
          })}
        </div>
      </Card>

      <Card title="What you're looking for">
        <div className="space-y-5">
          <TagInput
            label="Job titles"
            value={p.target_roles}
            onChange={(v) => set('target_roles', v)}
            placeholder="e.g. Backend Engineer"
            hint="A job must have one of these in its title to be kept."
          />
          <TagInput
            label="Search for"
            value={p.search_terms}
            onChange={(v) => set('search_terms', v)}
            placeholder="e.g. python developer"
            hint="What JobTool types into job boards. Fewer, broader phrases fetch faster."
          />
          <TagInput
            label="Skills"
            value={p.boost_keywords}
            onChange={(v) => set('boost_keywords', v)}
            placeholder="e.g. Django"
            hint="Jobs mentioning these rank higher."
            suggestions={cvSkills}
            suggestionsLabel="Also in your CV"
          />
        </div>
      </Card>

      <Card>
        <details>
          <summary className="cursor-pointer text-sm font-medium">
            Profile text <span className="font-normal text-faint">— what jobs are matched against</span>
          </summary>
          <div className="mt-3">
            <Label htmlFor={ids.text}>Taken from your CV. Edit to change what counts as a good match.</Label>
            <textarea
              id={ids.text}
              rows={10}
              value={p.profile_text}
              onChange={(e) => set('profile_text', e.target.value)}
              className="w-full rounded-lg border border-line bg-well p-3 font-mono text-[13px] leading-relaxed text-ink focus:border-accent-line focus:outline-none"
            />
          </div>
        </details>
      </Card>

      {extra}

      <div className="sticky bottom-0 -mx-1 flex items-center justify-between gap-3 border-t border-line bg-bg/95 px-1 py-4 backdrop-blur">
        <div>{secondary}</div>
        <button
          type="submit"
          disabled={submitting}
          className="inline-flex h-10 items-center gap-2 rounded-lg bg-accent px-5 text-sm font-semibold text-accent-ink hover:bg-accent-hover disabled:bg-raised disabled:text-faint"
        >
          {submitting ? 'Saving…' : submitLabel}
        </button>
      </div>
    </form>
  )
}
