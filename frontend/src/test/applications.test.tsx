import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { HEALTH, job, mockApi, OPTIONS, PROPOSAL, renderApp } from './utils'

afterEach(() => vi.unstubAllGlobals())

const configured = { configured: true, proposal: PROPOSAL, options: OPTIONS }
const jobs = (list: ReturnType<typeof job>[]) => ({
  total: list.length,
  limit: 25,
  offset: 0,
  jobs: list,
})
const filterOptions = {
  sources: ['linkedin', 'greenhouse:acme'],
  regions: ['global'],
  interview_statuses: [],
}

const step = (id: number, name: string, status: string, extra: Record<string, unknown> = {}) => ({
  id,
  name,
  position: id,
  status,
  detail: null,
  handoff: null,
  started_at: null,
  finished_at: null,
  ...extra,
})

const run = (over: Record<string, unknown> = {}) => ({
  id: 1,
  job_id: 5,
  job_title: 'Backend Engineer',
  job_company: 'Acme Corp',
  route: 'ats',
  status: 'waiting_for_user',
  current_step: 'await_form_submission',
  created_at: '2026-12-14 10:00:00',
  updated_at: '2026-12-14 10:00:00',
  finished_at: null,
  ...over,
})

const detail = (over: Record<string, unknown> = {}, steps: Record<string, unknown>[] = []) => ({
  ...run(over),
  steps: steps.length
    ? steps
    : [
        step(1, 'fetch_jd', 'done', { detail: 'captured 4200 characters' }),
        step(2, 'await_form_submission', 'waiting_for_user', {
          detail: 'Waiting for you to submit the application',
          handoff: {
            kind: 'submit_form',
            message: 'Fill the form using application_pack.md, then approve.',
            url: 'https://boards.greenhouse.io/acme/jobs/7',
          },
        }),
      ],
  events: [
    {
      id: 1,
      step_id: null,
      event: 'run_created',
      detail: 'route=ats',
      created_at: '2026-12-14 10:00:00',
    },
  ],
})

describe('applications page', () => {
  it('lists runs, opens one and approves the handoff', async () => {
    const user = userEvent.setup()
    let current = detail()
    let list = { total: 1, limit: 50, offset: 0, runs: [run()] }
    let advanceBody: unknown = null
    mockApi({
      'GET /api/profile': () => configured,
      'GET /api/health': () => HEALTH,
      'GET /api/applications': () => list,
      'GET /api/applications/1': () => current,
      'POST /api/applications/1/advance': async (req) => {
        advanceBody = await req.json()
        current = detail({ status: 'completed', current_step: null }, [
          step(1, 'fetch_jd', 'done'),
          step(2, 'await_form_submission', 'done'),
        ])
        list = { ...list, runs: [run({ status: 'completed' })] }
        return current
      },
    })
    const { router } = renderApp('/applications')

    expect(await screen.findByText('Backend Engineer')).toBeInTheDocument()
    const row = screen.getByRole('button', { name: /Backend Engineer/ })
    expect(within(row).getByText('Waiting for you')).toBeInTheDocument()

    await user.click(row)
    await waitFor(() => expect(router.state.location.pathname).toBe('/applications/1'))

    const panel = await screen.findByRole('complementary', { name: 'Application run' })
    expect(
      await within(panel).findByText(/Fill the form using application_pack/),
    ).toBeInTheDocument()
    expect(within(panel).getByRole('link', { name: 'Open the page' })).toHaveAttribute(
      'href',
      'https://boards.greenhouse.io/acme/jobs/7',
    )

    await user.click(within(panel).getByRole('button', { name: 'Approve and continue' }))
    await waitFor(() => expect(advanceBody).toEqual({ decision: 'approved' }))
    expect(await within(panel).findByText('Completed')).toBeInTheDocument()
  })

  it('runs the next step when nothing is waiting', async () => {
    const user = userEvent.setup()
    let current = detail({ status: 'running', current_step: 'extract_requirements' }, [
      step(1, 'fetch_jd', 'done'),
      step(2, 'extract_requirements', 'pending'),
    ])
    let advanceBody: unknown = null
    mockApi({
      'GET /api/profile': () => configured,
      'GET /api/health': () => HEALTH,
      'GET /api/applications': () => ({
        total: 1,
        limit: 50,
        offset: 0,
        runs: [run({ status: 'running' })],
      }),
      'GET /api/applications/1': () => current,
      'POST /api/applications/1/advance': async (req) => {
        advanceBody = await req.json()
        current = detail()
        return current
      },
    })
    renderApp('/applications/1')

    const panel = await screen.findByRole('complementary', { name: 'Application run' })
    await user.click(await within(panel).findByRole('button', { name: 'Run next step' }))
    await waitFor(() => expect(advanceBody).toEqual({}))
    expect(
      await within(panel).findByRole('button', { name: 'Approve and continue' }),
    ).toBeInTheDocument()
  })

  it('starts a run from a job and opens it', async () => {
    const user = userEvent.setup()
    const created = detail({ id: 2, status: 'planned', current_step: 'fetch_jd' }, [
      step(1, 'fetch_jd', 'pending'),
    ])
    let createBody: unknown = null
    mockApi({
      'GET /api/profile': () => configured,
      'GET /api/health': () => HEALTH,
      'GET /api/filter-options': () => filterOptions,
      'GET /api/jobs': () => jobs([job(5, { title: 'Backend Engineer' })]),
      'GET /api/jobs/5': () => ({
        ...job(5, { title: 'Backend Engineer' }),
        description: 'Build APIs',
      }),
      'POST /api/applications': async (req) => {
        createBody = await req.json()
        return created
      },
      'GET /api/applications': () => ({
        total: 1,
        limit: 50,
        offset: 0,
        runs: [created],
      }),
      'GET /api/applications/2': () => created,
    })
    const { router } = renderApp('/jobs/5')

    const jobPanel = await screen.findByRole('complementary', { name: 'Job details' })
    await user.click(await within(jobPanel).findByRole('button', { name: 'Prepare application' }))
    await waitFor(() => expect(createBody).toEqual({ job_id: 5 }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/applications/2'))
    expect(
      await screen.findByRole('complementary', { name: 'Application run' }),
    ).toBeInTheDocument()
  })
})
