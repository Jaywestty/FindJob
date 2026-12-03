import { useState } from 'react'
import { Link } from 'react-router'
import { useProfile, useSaveProfile } from '../api/hooks'
import { ProfileForm } from '../components/ProfileForm'
import { Spinner } from '../components/ui'

export function ProfilePage() {
  const { data } = useProfile()
  const save = useSaveProfile()
  const [rescore, setRescore] = useState(true)
  // Remount the form after a save so it starts from what the server kept.
  const [version, setVersion] = useState(0)

  if (!data?.proposal) {
    return (
      <div className="grid place-items-center py-24 text-muted">
        <Spinner />
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-3xl">
      <div className="mb-6 flex items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Your profile</h1>
          <p className="mt-1 text-muted">What JobTool searches for, keeps and ranks highly.</p>
        </div>
        <Link to="/setup" className="text-sm text-accent hover:underline">
          Start again from a new CV
        </Link>
      </div>

      {save.isSuccess && (
        <p role="status" className="mb-4 rounded-lg border border-accent-line bg-accent-tint px-4 py-3 text-sm text-accent-text">
          Saved.{' '}
          {save.data.rescore_started
            ? 'Your jobs are being re-ranked — the list updates when it finishes.'
            : 'New settings apply from the next fetch.'}
        </p>
      )}
      {save.error && (
        <p role="alert" className="mb-4 rounded-lg border border-warn-line bg-warn-tint px-4 py-3 text-sm text-warn-text">
          {save.error.message}
        </p>
      )}

      <ProfileForm
        key={version}
        initial={data.proposal}
        options={data.options}
        submitting={save.isPending}
        submitLabel="Save profile"
        onSubmit={(proposal) =>
          save.mutate({ proposal, rescore }, { onSuccess: () => setVersion((v) => v + 1) })
        }
        secondary={
          <label className="flex items-center gap-2 text-sm text-ink-2">
            <input type="checkbox" checked={rescore} onChange={(e) => setRescore(e.target.checked)} />
            Re-rank my saved jobs after saving
          </label>
        }
      />
    </div>
  )
}
