import { Navigate, Outlet, type RouteObject } from 'react-router'
import { useProfile } from '../api/hooks'
import { AppShell } from '../components/AppShell'
import { ErrorState, Spinner } from '../components/ui'
import { AppliedPage } from './Applied'
import { ApplicationsPage } from './Applications'
import { DashboardPage } from './Dashboard'
import { JobsPage } from './Jobs'
import { ProfilePage } from './Profile'
import { SettingsPage } from './Settings'
import { SetupPage } from './Setup'

/** Until a profile exists there is nothing to show: send people to /setup. */
function RequireProfile() {
  const { data, isPending, error, refetch } = useProfile()
  if (isPending) {
    return (
      <div className="grid place-items-center py-24 text-muted">
        <Spinner />
      </div>
    )
  }
  if (error) {
    return (
      <ErrorState
        title="Cannot reach JobTool"
        message={error.message}
        onRetry={() => void refetch()}
      />
    )
  }
  if (!data.configured) return <Navigate to="/setup" replace />
  return <Outlet />
}

function NotFound() {
  return <ErrorState title="Page not found" message="That address does not exist in JobTool." />
}

export const routes: RouteObject[] = [
  {
    element: <AppShell />,
    children: [
      { path: 'setup', element: <SetupPage /> },
      {
        element: <RequireProfile />,
        children: [
          {
            // One JobsPage for the list and an open job, so opening a job
            // keeps the list, its scroll position and the search box as they are.
            element: <JobsPage />,
            children: [{ index: true }, { path: 'jobs/:jobId' }],
          },
          { path: 'applications', element: <ApplicationsPage /> },
          { path: 'applications/:runId', element: <ApplicationsPage /> },
          { path: 'applied', element: <AppliedPage /> },
          { path: 'dashboard', element: <DashboardPage /> },
          { path: 'profile', element: <ProfilePage /> },
          { path: 'settings', element: <SettingsPage /> },
        ],
      },
      { path: '*', element: <NotFound /> },
    ],
  },
]
