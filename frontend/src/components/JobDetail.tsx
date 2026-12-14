import DOMPurify from 'dompurify'
import { useEffect, useId, useMemo, useState } from 'react'
import { useNavigate } from 'react-router'
import type { JobDetail as Job } from '../api/client'
import { useCreateApplication, useJob, useUpdateJob } from '../api/hooks'
import {
  formatDate,
  formatSalary,
  matchBand,
  regionLabel,
  relativeDay,
  sourceLabel,
  STATUS_LABELS,
  STATUS_ORDER,
} from '../lib/format'
import { Button, ErrorState, inputClass, Label, MatchBadge, ScopeTag, Spinner } from './ui'

const BAND_TEXT = {
  high: 'A strong match for your profile.',
  mid: 'A good match for your profile.',
  low: 'A weaker match — worth a look if the title fits.',
  none: 'Not scored yet. Use Rescore to score it.',
}

// Links in a posting open in a new tab and send no referrer.
DOMPurify.addHook('afterSanitizeAttributes', (node) => {
  if (node.tagName === 'A') {
    node.setAttribute('target', '_blank')
    node.setAttribute('rel', 'noopener noreferrer')
  }
})

/** Descriptions are HTML from job boards (sanitised) or plain text. */
function Description({ text }: { text: string | null }) {
  const [full, setFull] = useState(false)
  const html = useMemo(() => {
    if (!text || !/<[a-z][\s\S]*>/i.test(text)) return null
    return DOMPurify.sanitize(text, {
      FORBID_TAGS: ['img', 'style', 'iframe', 'form', 'input', 'button'],
      FORBID_ATTR: ['style'],
    })
  }, [text])

  if (!text?.trim()) return <p className="text-sm text-faint">The posting has no description.</p>
  const long = text.length > 1600
  return (
    <div>
      <div className={long && !full ? 'relative max-h-96 overflow-hidden' : undefined}>
        {html !== null ? (
          <div className="job-description text-sm leading-relaxed text-ink-2" dangerouslySetInnerHTML={{ __html: html }} />
        ) : (
          <p className="text-sm leading-relaxed whitespace-pre-wrap text-ink-2">{text}</p>
        )}
        {long && !full && (
          <div className="pointer-events-none absolute inset-x-0 bottom-0 h-24 bg-gradient-to-t from-panel" />
        )}
      </div>
      {long && (
        <Button size="sm" variant="ghost" className="mt-2 -ml-3" onClick={() => setFull(!full)}>
          {full ? 'Show less' : 'Show full description'}
        </Button>
      )}
    </div>
  )
}

function Tracking({ job }: { job: Job }) {
  const update = useUpdateJob()
  const ids = { status: useId(), notes: useId() }
  const [notes, setNotes] = useState(job.notes ?? '')
  const [savedNotes, setSavedNotes] = useState(false)


  const saveNotes = () => {
    const next = notes.trim() ? notes : null
    if ((job.notes ?? null) === next) return
    update.mutate(
      { id: job.id, patch: { notes: next } },
      { onSuccess: () => setSavedNotes(true) },
    )
  }

  return (
    <section className="rounded-xl border border-line bg-well p-4">
      <h3 className="text-sm font-semibold">Your progress</h3>
      <label className="mt-3 flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={job.applied}
          onChange={(e) => update.mutate({ id: job.id, patch: { applied: e.target.checked } })}
        />
        I've applied
        {job.applied && job.applied_date && (
          <span className="text-faint">· {formatDate(job.applied_date)}</span>
        )}
      </label>
      <div className="mt-3">
        <Label htmlFor={ids.status}>Status</Label>
        <select
          id={ids.status}
          className={inputClass}
          value={job.interview_status ?? ''}
          onChange={(e) =>
            update.mutate({ id: job.id, patch: { interview_status: e.target.value || null } })
          }
        >
          <option value="">{STATUS_LABELS.none}</option>
          {STATUS_ORDER.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABELS[s]}
            </option>
          ))}
        </select>
      </div>
      <div className="mt-3">
        <Label htmlFor={ids.notes}>Notes</Label>
        <textarea
          id={ids.notes}
          rows={3}
          value={notes}
          maxLength={5000}
          placeholder="Recruiter name, follow-up date…"
          onChange={(e) => {
            setNotes(e.target.value)
            setSavedNotes(false)
          }}
          onBlur={saveNotes}
          className="w-full rounded-lg border border-line bg-panel p-2.5 text-sm text-ink placeholder:text-faint focus:border-accent-line focus:outline-none"
        />
        <p className="h-4 text-xs text-faint" aria-live="polite">
          {update.isPending ? 'Saving…' : savedNotes ? 'Saved' : ''}
        </p>
      </div>
      {update.error && (
        <p role="alert" className="mt-1 text-sm text-bad-text">
          Couldn't save: {update.error.message}
        </p>
      )}
    </section>
  )
}

function AgentAction({ job }: { job: Job }) {
  const create = useCreateApplication()
  const navigate = useNavigate()
  return (
    <section className="rounded-xl border border-line bg-well p-4">
      <h3 className="text-sm font-semibold">Application agent</h3>
      <p className="mt-1 text-xs text-muted">
        Tailor your CV to this posting, check it for ATS, and prepare the application.
      </p>
      <Button
        variant="primary"
        className="mt-3 w-full"
        disabled={create.isPending}
        onClick={() =>
          create.mutate(job.id, { onSuccess: (run) => navigate(`/applications/${run.id}`) })
        }
      >
        {create.isPending ? (
          <>
            <Spinner /> Preparing…
          </>
        ) : (
          'Prepare application'
        )}
      </Button>
      {create.error && (
        <p role="alert" className="mt-2 text-xs text-bad-text">
          {create.error.message}
        </p>
      )}
    </section>
  )
}

export function JobDetailPanel({ id, onClose }: { id: number; onClose: () => void }) {
  const { data: job, isPending, error, refetch } = useJob(id)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement
      if (e.key === 'Escape' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)) onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <aside
      aria-label="Job details"
      className="sticky top-20 max-h-[calc(100vh-6rem)] overflow-y-auto rounded-xl border border-line bg-panel"
    >
      <div className="sticky top-0 z-10 flex justify-end bg-panel/95 px-3 pt-3 backdrop-blur">
        <Button size="sm" variant="ghost" onClick={onClose} aria-label="Close details">
          <svg viewBox="0 0 12 12" className="size-3" aria-hidden>
            <path d="M3 3l6 6M9 3l-6 6" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
          </svg>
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
          <div className="space-y-5">
            <div>
              <h2 className="font-display text-xl leading-snug font-semibold">
                {job.title ?? 'Untitled job'}
              </h2>
              <p className="mt-1 text-sm text-muted">
                {[job.company, job.location].filter(Boolean).join(' · ') || 'Company not given'}
              </p>
            </div>

            <div className="flex items-center gap-4 rounded-xl bg-well p-4">
              <MatchBadge score={job.match_percentage} size="lg" />
              <p className="text-sm text-ink-2">{BAND_TEXT[matchBand(job.match_percentage)]}</p>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted">
              <ScopeTag scope={job.remote_scope} isRemote={job.is_remote} />
              <span className="rounded-full border border-line px-2.5 py-0.5">{regionLabel(job.region)}</span>
              <span className="rounded-full border border-line px-2.5 py-0.5">{sourceLabel(job.source)}</span>
              {formatSalary(job.salary_min, job.salary_max) && (
                <span className="rounded-full border border-line px-2.5 py-0.5">
                  {formatSalary(job.salary_min, job.salary_max)}
                </span>
              )}
              <span>Posted {relativeDay(job.posted_date)}</span>
            </div>

            {job.url && (
              <a
                href={job.url}
                target="_blank"
                rel="noopener noreferrer"
                className="flex h-10 items-center justify-center gap-2 rounded-lg bg-accent text-sm font-semibold text-accent-ink hover:bg-accent-hover"
              >
                Open the job posting
                <svg viewBox="0 0 12 12" className="size-3" fill="none" aria-hidden>
                  <path d="M4 2h6v6M10 2L3 9" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
                </svg>
              </a>
            )}

            <Tracking key={job.id} job={job} />

            <AgentAction job={job} />

            <section>
              <h3 className="mb-2 text-sm font-semibold">Description</h3>
              <Description text={job.description} />
            </section>
          </div>
        )}
      </div>
    </aside>
  )
}
