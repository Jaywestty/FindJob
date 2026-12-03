/** First run: upload CV → review what was found → save and fetch jobs. */
import { useId, useState, type DragEvent, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type CvAnalysis, type Proposal } from '../api/client'
import { useAnalyseCv, useSaveProfile } from '../api/hooks'
import { ProfileForm } from '../components/ProfileForm'
import { Button, cx, inputClass, Label, Spinner, TagInput } from '../components/ui'

const ACCEPT = '.pdf,.docx,.txt,.md'
const MAX_BYTES = 10 * 1024 * 1024

function Steps({ current }: { current: 1 | 2 | 3 }) {
  const steps = ['Upload your CV', 'Check what we found', 'Find jobs']
  return (
    <ol className="mb-8 flex items-center gap-3 text-sm" aria-label="Setup steps">
      {steps.map((label, i) => {
        const n = i + 1
        const state = n < current ? 'done' : n === current ? 'now' : 'next'
        return (
          <li key={label} className="flex items-center gap-3" aria-current={state === 'now' ? 'step' : undefined}>
            {i > 0 && <span className="h-px w-8 bg-line" aria-hidden />}
            <span
              className={cx(
                'grid size-6 place-items-center rounded-full text-xs font-semibold',
                state === 'now' && 'bg-accent text-accent-ink',
                state === 'done' && 'bg-accent-tint text-accent-text',
                state === 'next' && 'border border-line text-faint',
              )}
            >
              {n}
            </span>
            <span className={state === 'next' ? 'text-faint' : 'text-ink'}>{label}</span>
          </li>
        )
      })}
    </ol>
  )
}

function UploadStep({
  onAnalysed,
}: {
  onAnalysed: (a: CvAnalysis, remote: boolean) => void
}) {
  const fileId = useId()
  const homeId = useId()
  const [file, setFile] = useState<File | null>(null)
  const [home, setHome] = useState('')
  const [targets, setTargets] = useState<string[]>([])
  const [remote, setRemote] = useState(true)
  const [dragging, setDragging] = useState(false)
  const [fileError, setFileError] = useState<string | null>(null)
  const analyse = useAnalyseCv()

  const pick = (f: File | undefined) => {
    if (!f) return
    const ext = f.name.slice(f.name.lastIndexOf('.')).toLowerCase()
    if (!ACCEPT.split(',').includes(ext)) {
      setFileError('Use a PDF, Word (.docx) or text file.')
      return
    }
    if (f.size > MAX_BYTES) {
      setFileError('That file is over 10 MB.')
      return
    }
    setFileError(null)
    setFile(f)
  }

  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    setDragging(false)
    pick(e.dataTransfer.files[0])
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!file) {
      setFileError('Choose your CV first.')
      return
    }
    analyse.mutate(
      { file, location: home, targetLocations: targets },
      { onSuccess: (a) => onAnalysed(a, remote) },
    )
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-semibold">Start with your CV</h1>
        <p className="mt-1 text-muted">
          JobTool reads it to work out what jobs to look for and how to rank them. You can change
          everything on the next screen.
        </p>
      </div>

      <label
        htmlFor={fileId}
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cx(
          'flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors',
          dragging ? 'border-accent bg-accent-tint' : 'border-line bg-panel hover:border-faint',
        )}
      >
        <svg viewBox="0 0 24 24" className="size-8 text-accent" fill="none" aria-hidden>
          <path
            d="M12 16V4m0 0l-4 4m4-4l4 4M5 16v2a2 2 0 002 2h10a2 2 0 002-2v-2"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
        {file ? (
          <>
            <span className="mt-3 font-medium">{file.name}</span>
            <span className="mt-1 text-sm text-muted">Click or drop another file to change it</span>
          </>
        ) : (
          <>
            <span className="mt-3 font-medium">Drop your CV here, or click to choose</span>
            <span className="mt-1 text-sm text-muted">PDF, Word (.docx) or text · up to 10 MB</span>
          </>
        )}
        <input
          id={fileId}
          type="file"
          accept={ACCEPT}
          className="sr-only"
          onChange={(e) => pick(e.target.files?.[0])}
        />
      </label>
      {fileError && (
        <p role="alert" className="-mt-3 text-sm text-bad-text">
          {fileError}
        </p>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <Label htmlFor={homeId}>Where do you live?</Label>
          <input
            id={homeId}
            className={inputClass}
            value={home}
            onChange={(e) => setHome(e.target.value)}
            placeholder="City, Country — e.g. Lagos, Nigeria"
          />
          <p className="mt-1.5 text-xs text-faint">Leave empty to use the place on your CV.</p>
        </div>
        <TagInput
          label="Places you'd move to (optional)"
          value={targets}
          onChange={setTargets}
          placeholder="e.g. Berlin, Germany — press Enter"
        />
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={remote} onChange={(e) => setRemote(e.target.checked)} />
        Include remote jobs
      </label>

      <p className="rounded-lg bg-panel px-4 py-3 text-sm text-muted">
        Your CV stays on this computer: it is read by the JobTool API running here and saved only
        as your local profile. Job boards only see the search phrases you approve.
      </p>

      {analyse.error && (
        <p role="alert" className="rounded-lg border border-warn-line bg-warn-tint px-4 py-3 text-sm text-warn-text">
          {analyse.error.message}
        </p>
      )}

      <div className="flex justify-end">
        <button
          type="submit"
          disabled={analyse.isPending}
          className="inline-flex h-10 items-center gap-2 rounded-lg bg-accent px-5 text-sm font-semibold text-accent-ink hover:bg-accent-hover disabled:bg-raised disabled:text-faint"
        >
          {analyse.isPending ? (
            <>
              <Spinner /> Reading your CV…
            </>
          ) : (
            'Analyse my CV'
          )}
        </button>
      </div>
    </form>
  )
}

export function SetupPage() {
  const [analysis, setAnalysis] = useState<CvAnalysis | null>(null)
  const [initial, setInitial] = useState<Proposal | null>(null)
  const [startError, setStartError] = useState<string | null>(null)
  const [starting, setStarting] = useState(false)
  const save = useSaveProfile()
  const navigate = useNavigate()
  const qc = useQueryClient()

  const finish = async (proposal: Proposal) => {
    setStartError(null)
    setStarting(true)
    try {
      // Jobs already stored (setting up again): re-rank them for the new
      // profile. A first run has none, so go straight to fetching.
      const health = await unwrap(api.GET('/api/health'))
      const hasJobs = health.rows > 0
      await save.mutateAsync({ proposal, rescore: hasJobs })
      if (!hasJobs) {
        try {
          await unwrap(api.POST('/api/ingest'))
        } catch {
          // 409: a fetch is already running, which is what we want.
        }
      }
      await qc.invalidateQueries({ queryKey: ['health'] })
      navigate('/', { replace: true })
    } catch (e) {
      setStartError(e instanceof Error ? e.message : String(e))
    } finally {
      setStarting(false)
    }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <Steps current={starting ? 3 : analysis ? 2 : 1} />
      {!analysis || !initial ? (
        <UploadStep
          onAnalysed={(a, remote) => {
            setAnalysis(a)
            setInitial({ ...a.proposal, open_to_remote: remote })
            window.scrollTo({ top: 0 })
          }}
        />
      ) : (
        <>
          <div className="mb-6">
            <h1 className="font-display text-2xl font-semibold">Check what we found</h1>
            <p className="mt-1 text-muted">
              This decides which jobs are fetched and kept. Fix anything that's off, then save.
            </p>
          </div>
          {startError && (
            <p role="alert" className="mb-4 rounded-lg border border-warn-line bg-warn-tint px-4 py-3 text-sm text-warn-text">
              {startError}
            </p>
          )}
          <ProfileForm
            initial={initial}
            options={analysis.options}
            detected={analysis.detected}
            checkNow={analysis.problems.length > 0}
            submitting={starting}
            submitLabel="Save and find jobs"
            onSubmit={(p) => void finish(p)}
            secondary={
              <Button
                variant="ghost"
                onClick={() => {
                  setAnalysis(null)
                  setInitial(null)
                }}
              >
                Use a different CV
              </Button>
            }
          />
        </>
      )}
    </div>
  )
}
