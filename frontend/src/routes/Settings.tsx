import { type FormEvent, useState } from 'react'
import { useSaveSettings, useSettings } from '../api/hooks'
import { Button, Card, ErrorState, inputClass, Label, Spinner } from '../components/ui'

/** Telegram credentials and retention. The files behind them (.env,
 *  config.local.yaml) are written by the API: nobody edits them by hand. */
export function SettingsPage() {
  const { data, isPending, error, refetch } = useSettings()
  const save = useSaveSettings()
  const [token, setToken] = useState('')
  const [chatId, setChatId] = useState<string | null>(null)
  const [retention, setRetention] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)

  if (isPending) {
    return (
      <div className="grid place-items-center py-24 text-muted">
        <Spinner />
      </div>
    )
  }
  if (error) {
    return <ErrorState title="Cannot load settings" message={error.message} onRetry={() => void refetch()} />
  }

  const chat = chatId ?? data.telegram.chat_id ?? ''
  const days = retention ?? String(data.retention_days)

  const submit = (e: FormEvent) => {
    e.preventDefault()
    setSaved(false)
    save.mutate(
      {
        ...(token.trim() ? { telegram_bot_token: token.trim() } : {}),
        telegram_chat_id: chat.trim(),
        retention_days: Number(days),
      },
      {
        onSuccess: () => {
          setToken('')
          setChatId(null)
          setRetention(null)
          setSaved(true)
        },
      },
    )
  }

  return (
    <form onSubmit={submit} className="mx-auto max-w-xl space-y-5">
      <h1 className="font-display text-2xl font-semibold text-ink">Settings</h1>

      <Card className="space-y-4 p-5">
        <div>
          <h2 className="font-display text-lg font-semibold text-ink">Telegram digest</h2>
          <p className="mt-1 text-sm text-muted">
            The daily run sends its best new matches to this chat. Leave a field untouched to keep it.
          </p>
        </div>
        <div>
          <Label htmlFor="bot-token">Bot token</Label>
          <input
            id="bot-token"
            type="password"
            autoComplete="off"
            className={inputClass}
            value={token}
            placeholder={
              data.telegram.bot_token_set
                ? `Configured (${data.telegram.bot_token_hint}) - leave blank to keep`
                : '123456:ABC-DEF...'
            }
            onChange={(e) => setToken(e.target.value)}
          />
        </div>
        <div>
          <Label htmlFor="chat-id">Chat id</Label>
          <input
            id="chat-id"
            className={inputClass}
            value={chat}
            placeholder="123456789"
            onChange={(e) => setChatId(e.target.value)}
          />
        </div>
      </Card>

      <Card className="space-y-4 p-5">
        <div>
          <h2 className="font-display text-lg font-semibold text-ink">Retention</h2>
          <p className="mt-1 text-sm text-muted">
            Postings no fetch has seen for this many days are deleted. Jobs you applied to, gave a
            status or wrote notes on are never deleted.
          </p>
        </div>
        <div className="max-w-40">
          <Label htmlFor="retention">Days</Label>
          <input
            id="retention"
            type="number"
            min={0}
            className={inputClass}
            value={days}
            onChange={(e) => setRetention(e.target.value)}
          />
        </div>
      </Card>

      <div className="flex items-center gap-3">
        <Button type="submit" variant="primary" disabled={save.isPending}>
          {save.isPending ? (
            <>
              <Spinner /> Saving…
            </>
          ) : (
            'Save settings'
          )}
        </Button>
        {saved && (
          <span role="status" className="text-sm text-accent-text">
            Saved.
          </span>
        )}
        {save.error && (
          <span role="alert" className="text-sm text-bad-text">
            {save.error.message}
          </span>
        )}
      </div>
    </form>
  )
}
