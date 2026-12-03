/** Small shared pieces: buttons, badges, tags, states, chip input. */
import { useId, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { formatMatch, matchBand, SCOPE_HINTS, SCOPE_LABELS } from '../lib/format'

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ')
}

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger'

const VARIANTS: Record<Variant, string> = {
  primary:
    'bg-accent text-accent-ink hover:bg-accent-hover disabled:bg-raised disabled:text-faint',
  secondary:
    'border border-line bg-raised text-ink hover:border-faint disabled:text-faint disabled:hover:border-line',
  ghost: 'text-muted hover:text-ink hover:bg-raised disabled:text-faint',
  danger: 'border border-line bg-raised text-bad-text hover:border-bad-text',
}

export function Button({
  variant = 'secondary',
  size = 'md',
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: 'sm' | 'md' }) {
  return (
    <button
      type="button"
      {...props}
      className={cx(
        'inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors disabled:cursor-not-allowed',
        size === 'sm' ? 'h-8 px-3 text-[13px]' : 'h-9 px-4 text-sm',
        VARIANTS[variant],
        className,
      )}
    />
  )
}

export function MatchBadge({ score, size = 'md' }: { score: number | null; size?: 'md' | 'lg' }) {
  const band = matchBand(score)
  return (
    <span
      className={cx(
        'inline-flex items-center justify-center rounded-md font-mono font-semibold tabular-nums',
        size === 'lg' ? 'h-10 min-w-16 px-3 text-xl' : 'h-6 min-w-12 px-2 text-[13px]',
        band === 'high' && 'bg-accent-tint text-accent-text ring-1 ring-accent-line',
        band === 'mid' && 'bg-mid-tint text-mid-text',
        band === 'low' && 'bg-raised text-muted',
        band === 'none' && 'bg-raised text-faint',
      )}
      title={score === null ? 'Not scored yet' : `Matches your profile ${formatMatch(score)}`}
    >
      {formatMatch(score)}
    </span>
  )
}

export function ScopeTag({ scope, isRemote }: { scope: string | null; isRemote: boolean }) {
  if (!isRemote) return <span className="text-[13px] text-faint">On-site</span>
  const key = scope && SCOPE_LABELS[scope] ? scope : 'unknown'
  return (
    <span
      title={SCOPE_HINTS[key]}
      className={cx(
        'inline-flex h-6 items-center rounded-full border px-2.5 text-xs font-medium',
        key === 'worldwide' && 'border-accent-line text-accent-text',
        key === 'restricted' && 'border-line text-muted',
        key === 'unknown' && 'border-dashed border-line text-faint',
      )}
    >
      {SCOPE_LABELS[key]}
    </span>
  )
}

export function Spinner({ className }: { className?: string }) {
  return (
    <span
      aria-hidden
      className={cx(
        'inline-block size-3.5 animate-spin rounded-full border-2 border-current border-t-transparent',
        className,
      )}
    />
  )
}

export function ErrorState({
  title = 'Something went wrong',
  message,
  onRetry,
}: {
  title?: string
  message: string
  onRetry?: () => void
}) {
  return (
    <div role="alert" className="rounded-xl border border-line bg-panel p-6 text-center">
      <p className="font-display text-base font-semibold">{title}</p>
      <p className="mt-1 text-sm text-muted">{message}</p>
      {onRetry && (
        <Button className="mt-4" size="sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-line p-8 text-center">
      <p className="font-display text-base font-semibold">{title}</p>
      {children && <div className="mt-1 text-sm text-muted">{children}</div>}
    </div>
  )
}

export function Card({
  title,
  description,
  children,
  className,
}: {
  title?: ReactNode
  description?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={cx('rounded-xl border border-line bg-panel p-5', className)}>
      {title && <h2 className="font-display text-base font-semibold">{title}</h2>}
      {description && <p className="mt-1 text-sm text-muted">{description}</p>}
      <div className={title || description ? 'mt-4' : undefined}>{children}</div>
    </section>
  )
}

export function Label({ htmlFor, children }: { htmlFor?: string; children: ReactNode }) {
  return (
    <label htmlFor={htmlFor} className="mb-1.5 block text-[13px] font-medium text-ink-2">
      {children}
    </label>
  )
}

export const inputClass =
  'h-9 w-full rounded-lg border border-line bg-well px-3 text-sm text-ink placeholder:text-faint focus:border-accent-line focus:outline-none'

/**
 * A list of short strings edited as chips. Enter or comma adds what was
 * typed, Backspace on an empty field removes the last chip, each chip has
 * its own remove button. `suggestions` show as one-click additions.
 */
export function TagInput({
  label,
  value,
  onChange,
  placeholder,
  suggestions = [],
  suggestionsLabel = 'Suggestions',
  hint,
}: {
  label: string
  value: string[]
  onChange: (next: string[]) => void
  placeholder?: string
  suggestions?: string[]
  suggestionsLabel?: string
  hint?: ReactNode
}) {
  const id = useId()
  const [draft, setDraft] = useState('')
  const has = (s: string) => value.some((v) => v.toLowerCase() === s.toLowerCase())
  const add = (raw: string) => {
    const items = raw
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    const next = [...value]
    for (const item of items) {
      if (!next.some((v) => v.toLowerCase() === item.toLowerCase())) next.push(item)
    }
    if (next.length !== value.length) onChange(next)
    setDraft('')
  }
  const remove = (item: string) => onChange(value.filter((v) => v !== item))
  const open = suggestions.filter((s) => !has(s))

  return (
    <div>
      <Label htmlFor={id}>{label}</Label>
      <div className="flex min-h-9 flex-wrap items-center gap-1.5 rounded-lg border border-line bg-well px-2 py-1.5 focus-within:border-accent-line">
        {value.map((item) => (
          <span
            key={item}
            className="inline-flex h-6 items-center gap-1 rounded-md bg-raised pl-2 pr-1 text-[13px] text-ink"
          >
            {item}
            <button
              type="button"
              onClick={() => remove(item)}
              aria-label={`Remove ${item}`}
              className="grid size-4 place-items-center rounded text-faint hover:bg-line hover:text-ink"
            >
              <svg viewBox="0 0 12 12" className="size-2.5" aria-hidden>
                <path d="M3 3l6 6M9 3l-6 6" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
              </svg>
            </button>
          </span>
        ))}
        <input
          id={id}
          value={draft}
          placeholder={value.length ? '' : placeholder}
          onChange={(e) => {
            const v = e.target.value
            if (v.includes(',')) add(v)
            else setDraft(v)
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              if (draft.trim()) add(draft)
            } else if (e.key === 'Backspace' && !draft && value.length) {
              remove(value[value.length - 1])
            }
          }}
          onBlur={() => draft.trim() && add(draft)}
          className="h-6 min-w-32 flex-1 bg-transparent text-sm text-ink placeholder:text-faint focus:outline-none"
        />
      </div>
      {hint && <p className="mt-1.5 text-xs text-faint">{hint}</p>}
      {open.length > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-faint">{suggestionsLabel}:</span>
          {open.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => onChange([...value, s])}
              className="h-6 rounded-md border border-dashed border-line px-2 text-xs text-muted hover:border-accent-line hover:text-accent-text"
            >
              + {s}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

/** Toggle chip (aria-pressed), used for status and region filters. */
export function Chip({
  pressed,
  onClick,
  children,
}: {
  pressed: boolean
  onClick: () => void
  children: ReactNode
}) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      onClick={onClick}
      className={cx(
        'h-7 rounded-full border px-3 text-[13px] transition-colors',
        pressed
          ? 'border-accent-line bg-accent-tint text-accent-text'
          : 'border-line text-muted hover:border-faint hover:text-ink',
      )}
    >
      {children}
    </button>
  )
}
