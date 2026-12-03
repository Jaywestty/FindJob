/** Job-search dashboard: KPI tiles, pipeline, match histogram, status
 *  breakdown and applications per day. One hue (the accent) for every
 *  chart: series are told apart by position and text labels, never colour. */
import { useState, type ReactNode } from 'react'
import { useStats } from '../api/hooks'
import type { Stats } from '../api/client'
import { Button, Card, cx, ErrorState, Spinner } from '../components/ui'
import { formatDate, plural, STATUS_LABELS } from '../lib/format'

function Tile({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="rounded-xl border border-line bg-panel p-4">
      <p className="text-[13px] text-muted">{label}</p>
      <p className="mt-1 font-display text-3xl font-semibold tabular-nums">{value}</p>
      {sub && <p className="mt-1 text-xs text-faint">{sub}</p>}
    </div>
  )
}

interface Datum {
  key: string
  label: string
  /** Long label for tooltip and table. */
  name: string
  value: number
}

/** Vertical columns with a hover/focus tooltip and a table alternative. */
function ColumnChart({
  data,
  unit,
  tickEvery = 1,
  height = 180,
  caption,
}: {
  data: Datum[]
  unit: [string, string]
  tickEvery?: number
  height?: number
  caption: string
}) {
  const [active, setActive] = useState<number | null>(null)
  const [asTable, setAsTable] = useState(false)
  const max = Math.max(1, ...data.map((d) => d.value))
  const ticks = [0, Math.ceil(max / 2), max].filter((v, i, a) => a.indexOf(v) === i)
  const fmt = (n: number) => plural(n, unit[0], unit[1])

  return (
    <div>
      <div className="mb-2 flex justify-end">
        <Button size="sm" variant="ghost" onClick={() => setAsTable(!asTable)}>
          {asTable ? 'View as chart' : 'View as table'}
        </Button>
      </div>
      {asTable ? (
        <table className="w-full text-left text-sm">
          <caption className="sr-only">{caption}</caption>
          <thead className="text-xs text-faint">
            <tr>
              <th scope="col" className="py-1.5 font-medium">{caption}</th>
              <th scope="col" className="py-1.5 text-right font-medium">Count</th>
            </tr>
          </thead>
          <tbody>
            {data.map((d) => (
              <tr key={d.key} className="border-t border-line-soft">
                <td className="py-1.5 text-ink-2">{d.name}</td>
                <td className="py-1.5 text-right font-mono tabular-nums">{d.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="flex gap-2" role="img" aria-label={`${caption}. Use “View as table” for the numbers.`}>
          <div className="relative w-6 shrink-0 text-right text-[11px] text-faint" style={{ height }}>
            {ticks.map((t) => (
              <span key={t} className="absolute right-0 -translate-y-1/2" style={{ top: height - (t / max) * height }}>
                {t}
              </span>
            ))}
          </div>
          <div className="relative min-w-0 flex-1">
            {ticks.map((t) => (
              <div
                key={t}
                aria-hidden
                className="absolute inset-x-0 border-t border-line-soft"
                style={{ top: height - (t / max) * height }}
              />
            ))}
            <div className="relative flex items-end gap-[2px]" style={{ height }} onMouseLeave={() => setActive(null)}>
              {data.map((d, i) => (
                <div
                  key={d.key}
                  className="group relative flex h-full flex-1 items-end"
                  onMouseEnter={() => setActive(i)}
                  tabIndex={0}
                  onFocus={() => setActive(i)}
                  onBlur={() => setActive(null)}
                  aria-label={`${d.name}: ${fmt(d.value)}`}
                >
                  <div
                    className={cx(
                      'w-full rounded-t-[4px] transition-colors',
                      active === null || active === i ? 'bg-accent' : 'bg-accent/45',
                    )}
                    style={{ height: d.value ? Math.max(2, (d.value / max) * height) : 0 }}
                  />
                  {active === i && (
                    <div
                      role="tooltip"
                      className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-2 -translate-x-1/2 rounded-md border border-line bg-raised px-2.5 py-1.5 text-xs whitespace-nowrap shadow-lg"
                    >
                      <span className="text-muted">{d.name}</span>
                      <span className="ml-2 font-mono text-ink">{fmt(d.value)}</span>
                    </div>
                  )}
                </div>
              ))}
            </div>
            <div className="mt-1.5 flex gap-[2px] text-[11px] text-faint">
              {data.map((d, i) => (
                <span key={d.key} className="flex-1 truncate text-center">
                  {i % tickEvery === 0 ? d.label : ''}
                </span>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function BarList({ rows, total }: { rows: { key: string; label: string; value: number }[]; total: number }) {
  const max = Math.max(1, ...rows.map((r) => r.value))
  return (
    <ul className="space-y-2.5">
      {rows.map((r) => (
        <li key={r.key} className="grid grid-cols-[150px_1fr_72px] items-center gap-3 text-sm">
          <span className="truncate text-ink-2">{r.label}</span>
          <span className="h-2.5 rounded-full bg-well" aria-hidden>
            <span
              className="block h-full rounded-full bg-accent"
              style={{ width: `${(r.value / max) * 100}%`, minWidth: r.value ? 4 : 0 }}
            />
          </span>
          <span className="text-right font-mono text-[13px] tabular-nums">
            {r.value}
            <span className="ml-1 text-faint">{total ? Math.round((r.value / total) * 100) : 0}%</span>
          </span>
        </li>
      ))}
    </ul>
  )
}

function Pipeline({ stats }: { stats: Stats }) {
  const f = stats.funnel
  const stages = [
    { label: 'Jobs kept', value: f.total_kept, note: `from ${f.total_fetched.toLocaleString()} fetched` },
    { label: 'Applied', value: f.applied_count },
    { label: 'Interview', value: f.interview_count },
    { label: 'Offer', value: f.offer_count },
  ]
  return (
    <ol className="grid gap-3 sm:grid-cols-4">
      {stages.map((s, i) => {
        const prev = i > 0 ? stages[i - 1].value : null
        return (
          <li key={s.label} className="rounded-lg bg-well p-3">
            <p className="text-xs text-muted">{s.label}</p>
            <p className="mt-0.5 font-display text-2xl font-semibold tabular-nums">{s.value.toLocaleString()}</p>
            <p className="text-xs text-faint">
              {s.note ?? (prev ? `${Math.round((s.value / prev) * 100)}% of ${stages[i - 1].label.toLowerCase()}` : '—')}
            </p>
          </li>
        )
      })}
    </ol>
  )
}

const BREAKDOWN_LABELS: Record<string, string> = {
  not_applied: 'Not applied',
  no_status: 'Applied, no status',
}

export function DashboardPage() {
  const { data: stats, isPending, error, refetch } = useStats()

  if (error) return <ErrorState message={error.message} onRetry={() => void refetch()} />
  if (isPending) {
    return (
      <div className="grid place-items-center py-24 text-muted">
        <Spinner />
      </div>
    )
  }

  const f = stats.funnel
  const histogram: Datum[] = stats.score_distribution.map((b) => ({
    key: b.bin,
    label: b.bin.split('-')[0],
    name: `${b.bin.replace('-', '–')}% match`,
    value: b.count,
  }))
  const timeline: Datum[] = stats.applications_timeline.map((d) => ({
    key: d.date,
    label: formatDate(d.date).replace(/ \d{4}$/, ''),
    name: formatDate(d.date),
    value: d.count,
  }))
  const breakdownOrder = ['not_applied', 'no_status', 'pending', 'no_response', 'rejected', 'interview_scheduled', 'interview_completed', 'offer']
  const breakdown = Object.entries(stats.interview_breakdown)
    .map(([key, value]) => ({ key, value, label: BREAKDOWN_LABELS[key] ?? STATUS_LABELS[key] ?? key }))
    .sort((a, b) => breakdownOrder.indexOf(a.key) - breakdownOrder.indexOf(b.key))
  const breakdownTotal = breakdown.reduce((n, r) => n + r.value, 0)
  const days = stats.days_since_last_application
  const scored = histogram.reduce((n, d) => n + d.value, 0)
  const appliedLast30 = timeline.reduce((n, d) => n + d.value, 0)

  return (
    <div className="space-y-6">
      <h1 className="font-display text-2xl font-semibold">Dashboard</h1>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Tile label="Applications" value={f.applied_count.toLocaleString()} />
        <Tile
          label="Heard back"
          value={f.applied_count ? `${stats.response_rate}%` : '—'}
          sub="Rejected, interview or offer"
        />
        <Tile
          label="Got an interview"
          value={f.applied_count ? `${stats.interview_rate}%` : '—'}
          sub={plural(f.interview_count, 'application')}
        />
        <Tile label="Offers" value={f.offer_count.toLocaleString()} />
        <Tile
          label="Since last application"
          value={days === null ? '—' : days === 0 ? 'Today' : plural(days, 'day')}
        />
      </div>

      <Card title="Pipeline">
        <Pipeline stats={stats} />
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="How well jobs match you" description={`${plural(scored, 'scored job')}, by match %.`}>
          <ColumnChart data={histogram} unit={['job', 'jobs']} caption="Match range" />
        </Card>
        <Card title="Where every job stands" description={plural(breakdownTotal, 'job')}>
          <BarList rows={breakdown} total={breakdownTotal} />
        </Card>
      </div>

      <Card title="Applications per day · last 30 days">
        {appliedLast30 === 0 ? (
          <p className="rounded-lg border border-dashed border-line p-8 text-center text-sm text-muted">
            No applications in the last 30 days. Mark jobs as applied and they show up here.
          </p>
        ) : (
          <ColumnChart data={timeline} unit={['application', 'applications']} tickEvery={7} height={140} caption="Day" />
        )}
      </Card>
    </div>
  )
}
