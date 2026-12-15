import { NavLink, Outlet } from 'react-router'
import { useHealth, useProfile, useStartTask } from '../api/hooks'
import type { Health } from '../api/client'
import { relativeTime } from '../lib/format'
import { runningTask, TaskBanner, useNow, useTaskProgress } from './TaskProgress'
import { Button, cx, Spinner } from './ui'

export function Logo() {
  return (
    <svg viewBox="0 0 28 28" className="size-7" fill="none" aria-hidden>
      <rect x="1" y="1" width="26" height="26" rx="7" stroke="currentColor" strokeWidth="2" />
      <path
        d="M8 15l4 4 8-10"
        stroke="currentColor"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

const NAV = [
  { to: '/', label: 'Jobs', end: true },
  { to: '/applications', label: 'Applications' },
  { to: '/applied', label: 'Applied' },
  { to: '/dashboard', label: 'Dashboard' },
  { to: '/profile', label: 'Profile' },
  { to: '/settings', label: 'Settings' },
]

const TASK_RUNNING_LABEL: Record<string, string> = {
  ingest: 'Fetching jobs…',
  rescore: 'Rescoring…',
}

function TaskStatus() {
  const { data: health, isError } = useHealth()
  const now = useNow(running(health) ? 5_000 : 30_000)

  let dot = 'bg-faint'
  let text: string
  let title: string | undefined
  const run = runningTask(health)
  const progress = useTaskProgress(run)
  const failed = health
    ? Object.entries(health.tasks).find(([, t]) => t.state === 'error')
    : undefined

  if (isError) {
    dot = 'bg-bad-text'
    text = 'API offline'
    title = 'Start it with: uv run uvicorn api:app'
  } else if (!health) {
    text = 'Connecting…'
  } else if (run) {
    dot = 'bg-accent animate-pulse'
    text =
      progress?.fraction !== undefined
        ? `${TASK_RUNNING_LABEL[run.name] ?? 'Working…'} ${Math.round(progress.fraction * 100)}%`
        : `${TASK_RUNNING_LABEL[run.name] ?? 'Working…'} started ${relativeTime(run.started, now)}`
    title = progress?.label ?? undefined
  } else if (failed) {
    dot = 'bg-warn'
    text = failed[0] === 'ingest' ? 'Last fetch failed' : 'Last rescore failed'
    title = failed[1].detail ?? undefined
  } else {
    text = `Idle · last fetch ${relativeTime(health.last_ingested, now)}`
  }

  return (
    <div
      role="status"
      title={title}
      className="flex h-8 shrink-0 items-center gap-2 rounded-full border border-line bg-panel px-3 text-[13px] whitespace-nowrap text-muted"
    >
      <span className={cx('size-2 rounded-full', dot)} aria-hidden />
      <span>{text}</span>
    </div>
  )
}

const running = (h?: Health) => runningTask(h) !== null

function TaskActions() {
  const { data: health } = useHealth()
  const ingest = useStartTask('ingest')
  const rescore = useStartTask('rescore')
  const busy = running(health) || ingest.isPending || rescore.isPending
  const error = ingest.error ?? rescore.error

  return (
    <div className="flex items-center gap-2">
      {error && (
        <span role="alert" className="max-w-64 truncate text-xs text-bad-text" title={error.message}>
          {error.message}
        </span>
      )}
      <Button
        size="sm"
        disabled={busy}
        onClick={() => rescore.mutate({ onlyUnscored: false })}
        title="Score every stored job again against your profile"
      >
        Rescore
      </Button>
      <Button size="sm" variant="primary" disabled={busy} onClick={() => ingest.mutate(undefined)}>
        {running(health) && runningTask(health)?.name === 'ingest' ? (
          <>
            <Spinner /> Fetching…
          </>
        ) : (
          'Fetch new jobs'
        )}
      </Button>
    </div>
  )
}

export function AppShell() {
  const { data: profile } = useProfile()
  const configured = profile?.configured ?? false

  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-20 border-b border-line bg-bar/95 backdrop-blur">
        <div className="mx-auto flex min-h-14 max-w-[1440px] flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2 sm:gap-x-6 sm:px-6">
          <NavLink to="/" className="flex items-center gap-2 text-accent">
            <Logo />
            <span className="font-display text-lg font-semibold text-ink">JobTool</span>
          </NavLink>
          {configured && (
            <nav
              aria-label="Main"
              className="order-3 -mx-1 flex w-full items-center gap-1 overflow-x-auto px-1 md:order-none md:mx-0 md:w-auto md:overflow-visible md:px-0"
            >
              {NAV.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    cx(
                      'rounded-md px-3 py-1.5 text-sm transition-colors',
                      isActive ? 'bg-raised text-ink' : 'text-muted hover:text-ink',
                    )
                  }
                >
                  {item.label}
                </NavLink>
              ))}
            </nav>
          )}
          <div className="ml-auto flex flex-wrap items-center justify-end gap-2 sm:gap-3">
            <TaskStatus />
            {configured && <TaskActions />}
          </div>
        </div>
      </header>
      <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-5 sm:px-6 sm:py-6">
        <TaskBanner />
        <Outlet />
      </main>
    </div>
  )
}
