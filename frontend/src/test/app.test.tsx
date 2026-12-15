import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { HEALTH, job, mockApi, OPTIONS, PROPOSAL, renderApp } from './utils'

afterEach(() => vi.unstubAllGlobals())

const configured = { configured: true, proposal: PROPOSAL, options: OPTIONS }
const jobs = (list: ReturnType<typeof job>[]) => ({ total: list.length, limit: 25, offset: 0, jobs: list })
const filterOptions = { sources: ['linkedin', 'greenhouse:stripe'], regions: ['europe', 'global'], interview_statuses: [] }

describe('first run', () => {
  it('sends someone without a profile to setup', async () => {
    mockApi({
      'GET /api/profile': () => ({ configured: false, proposal: null, options: OPTIONS }),
      'GET /api/health': () => ({ ...HEALTH, rows: 0 }),
    })
    const { router } = renderApp('/')
    expect(await screen.findByRole('heading', { name: 'Start with your CV' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/setup')
    // No nav or fetch buttons before there is a profile.
    expect(screen.queryByRole('navigation', { name: 'Main' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Fetch new jobs' })).not.toBeInTheDocument()
  })

  it('uploads a CV, shows the review, saves and starts a fetch', async () => {
    const user = userEvent.setup()
    let saved: unknown = null
    const calls = mockApi({
      'GET /api/profile': () => ({ configured: saved !== null, proposal: saved, options: OPTIONS }),
      'GET /api/health': () => ({ ...HEALTH, rows: 0 }),
      'POST /api/profile/cv': () => ({
        proposal: { ...PROPOSAL, home_location: '' },
        problems: ['home_location is required'],
        detected: { role_families: [['backend', 4]], skills: [['Django', 3], ['Docker', 2]], location_guess: null },
        options: OPTIONS,
      }),
      'PUT /api/profile': async (req) => {
        saved = await req.json()
        return { saved: ['profile.yaml'], proposal: saved, rescore_started: false }
      },
      'POST /api/ingest': () => Response.json({ status: 'ingest started', detail: '' }, { status: 202 }),
      'GET /api/jobs': () => jobs([]),
      'GET /api/filter-options': () => filterOptions,
    })
    const { router } = renderApp('/setup')

    const file = new File(['Backend engineer, Python'], 'cv.txt', { type: 'text/plain' })
    await user.upload(await screen.findByLabelText(/Drop your CV here/), file)
    await user.click(screen.getByRole('button', { name: 'Analyse my CV' }))

    expect(await screen.findByRole('heading', { name: 'Check what we found' })).toBeInTheDocument()
    // The CV had no location: the gap is flagged straight away.
    expect(screen.getByRole('alert')).toHaveTextContent('Say where you live')

    await user.type(screen.getByLabelText('Where do you live?'), 'Lagos, Nigeria')
    expect(screen.queryByText(/Say where you live/)).not.toBeInTheDocument()
    // Country-specific boards are offered, and can be unticked.
    await user.click(screen.getByRole('checkbox', { name: /jobberman/ }))
    // Skill suggestions from the CV that aren't added yet.
    await user.click(screen.getByRole('button', { name: '+ Docker' }))
    await user.click(screen.getByRole('button', { name: 'Save and find jobs' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
    expect(saved).toMatchObject({
      home_location: 'Lagos, Nigeria',
      boost_keywords: ['Django', 'Docker'],
      regional_sources: [{ id: 'jobberman', country: 'nigeria', enabled: false }],
    })
    const put = calls.find((c) => c.method === 'PUT')!
    expect(put.url.searchParams.get('rescore')).toBe('false') // nothing stored to re-rank yet
    expect(calls.some((c) => c.method === 'POST' && c.path === '/api/ingest')).toBe(true)
  })
})

describe('profile form', () => {
  it('adds and removes a family’s job titles with its toggle', async () => {
    const user = userEvent.setup()
    mockApi({
      'GET /api/profile': () => configured,
      'GET /api/health': () => HEALTH,
    })
    renderApp('/profile')
    const titles = await screen.findByLabelText('Job titles')
    const box = titles.closest('div')!.parentElement!
    expect(within(box).queryByText('Data Analyst')).not.toBeInTheDocument()

    await user.click(screen.getByRole('checkbox', { name: /Data Analysis/ }))
    expect(within(box).getByText('Data Analyst')).toBeInTheDocument()

    await user.click(screen.getByRole('checkbox', { name: /Backend/ }))
    expect(within(box).queryByText('Backend Engineer')).not.toBeInTheDocument()
    expect(within(box).getByText('Data Analyst')).toBeInTheDocument()
  })
})

describe('jobs page', () => {
  it('lists jobs, sends filters to the API and keeps them in the URL', async () => {
    const user = userEvent.setup()
    const calls = mockApi({
      'GET /api/profile': () => configured,
      'GET /api/health': () => HEALTH,
      'GET /api/filter-options': () => filterOptions,
      'GET /api/jobs': () => jobs([job(1, { match_percentage: 91 }), job(2, { title: 'Data Engineer' })]),
    })
    const { router } = renderApp('/')

    expect(await screen.findByRole('button', { name: 'Job 1' })).toBeInTheDocument()
    expect(screen.getByText('91%')).toBeInTheDocument()
    // Freshest first by default.
    const first = calls.find((c) => c.path === '/api/jobs')!
    expect(first.url.searchParams.get('sort')).toBe('posted')
    expect(screen.getByRole('combobox', { name: 'Sort by' })).toHaveValue('posted')

    await user.click(await screen.findByRole('button', { name: 'Europe' }))
    await waitFor(() => expect(router.state.location.search).toBe('?region=europe'))
    await waitFor(() =>
      expect(calls.some((c) => c.path === '/api/jobs' && c.url.searchParams.get('region') === 'europe')).toBe(true),
    )

    await user.click(screen.getByRole('button', { name: 'Applied' }))
    await waitFor(() => expect(router.state.location.search).toBe('?status=applied&region=europe'))
  })

  it('opens a job, and marking it applied sends a PATCH', async () => {
    const user = userEvent.setup()
    let current = { ...job(1), description: '<p>Build APIs</p><script>alert(1)</script>' }
    const calls = mockApi({
      'GET /api/profile': () => configured,
      'GET /api/health': () => HEALTH,
      'GET /api/filter-options': () => filterOptions,
      'GET /api/jobs': () => jobs([current]),
      'GET /api/jobs/1': () => current,
      'PATCH /api/jobs/1': async (req) => {
        const patch = await req.json()
        current = { ...current, ...patch, applied_date: '2026-12-03T10:00:00Z' }
        return current
      },
    })
    const { router } = renderApp('/')
    await user.click(await screen.findByRole('button', { name: 'Job 1' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/jobs/1'))

    const panel = await screen.findByRole('complementary', { name: 'Job details' })
    expect(await within(panel).findByText('Build APIs')).toBeInTheDocument()
    expect(panel.querySelector('script')).toBeNull()
    expect(within(panel).getByRole('link', { name: /Open the job posting/ })).toHaveAttribute(
      'rel',
      'noopener noreferrer',
    )

    await user.click(within(panel).getByRole('checkbox', { name: /I've applied/ }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PATCH')).toBe(true))
    expect(within(panel).getByRole('checkbox', { name: /I've applied/ })).toBeChecked()

    await user.click(within(panel).getByRole('button', { name: 'Close details' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
  })

  it('hides a job when marked not interested', async () => {
    const user = userEvent.setup()
    let hidden = false
    const calls = mockApi({
      'GET /api/profile': () => configured,
      'GET /api/health': () => HEALTH,
      'GET /api/filter-options': () => filterOptions,
      'GET /api/jobs': () => jobs([job(1), ...(hidden ? [] : [job(2, { title: 'Data Engineer' })])]),
      'PATCH /api/jobs/2': async (req) => {
        hidden = true
        return { ...job(2, { title: 'Data Engineer' }), ...(await req.json()) }
      },
    })
    renderApp('/')

    const button = await screen.findByRole('button', { name: 'Not interested: Data Engineer' })
    await user.click(button)

    await waitFor(() =>
      expect(calls.some((c) => c.method === 'PATCH' && c.path === '/api/jobs/2')).toBe(true),
    )
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Data Engineer' })).not.toBeInTheDocument())
  })

  it('shows an empty state with a reset when filters hide everything', async () => {
    mockApi({
      'GET /api/profile': () => configured,
      'GET /api/health': () => HEALTH,
      'GET /api/filter-options': () => filterOptions,
      'GET /api/jobs': () => jobs([]),
    })
    renderApp('/?min=95')
    expect(await screen.findByText('No jobs match these filters')).toBeInTheDocument()
  })
})

describe('task status', () => {
  it('disables the actions while a fetch is running', async () => {
    mockApi({
      'GET /api/profile': () => configured,
      'GET /api/health': () => ({
        ...HEALTH,
        tasks: { ingest: { state: 'running', started: Date.now() / 1000 - 120 }, rescore: { state: 'idle' } },
      }),
      'GET /api/filter-options': () => filterOptions,
      'GET /api/jobs': () => jobs([]),
    })
    renderApp('/')
    expect(await screen.findByText('Fetching jobs… started 2 min ago')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Rescore' })).toBeDisabled()
    expect(screen.getByRole('button', { name: /Fetching/ })).toBeDisabled()
    // No step counts yet: the bar runs without a position.
    const bar = screen.getByRole('progressbar', { name: 'Fetching new jobs' })
    expect(bar).not.toHaveAttribute('aria-valuenow')
  })

  it('shows how far a fetch has got and what it is doing', async () => {
    mockApi({
      'GET /api/profile': () => configured,
      'GET /api/health': () => ({
        ...HEALTH,
        tasks: {
          ingest: {
            state: 'running',
            started: Date.now() / 1000 - 60,
            progress: { done: 5, total: 20, step: 'jobspy:python developer @ Lagos, Nigeria' },
          },
          rescore: { state: 'idle' },
        },
      }),
      'GET /api/filter-options': () => filterOptions,
      'GET /api/jobs': () => jobs([]),
    })
    renderApp('/')
    const banner = await screen.findByRole('region', { name: 'Background task' })
    expect(within(banner).getByText('Searching job boards for “python developer” in Lagos, Nigeria')).toBeInTheDocument()
    expect(banner).toHaveTextContent('step 6 of 20')
    const value = Number(within(banner).getByRole('progressbar').getAttribute('aria-valuenow'))
    expect(value).toBeGreaterThanOrEqual(25)
    expect(value).toBeLessThan(30)
    expect(screen.getByRole('status')).toHaveTextContent(/Fetching jobs… \d+%/)
  })
})

describe('settings page', () => {
  it('loads the saved settings and sends only what changed', async () => {
    const user = userEvent.setup()
    let saved: unknown = null
    mockApi({
      'GET /api/profile': () => configured,
      'GET /api/health': () => HEALTH,
      'GET /api/settings': () => ({
        telegram: { bot_token_set: true, bot_token_hint: '…ABCD', chat_id: '99' },
        retention_days: 3,
      }),
      'PUT /api/settings': async (req) => {
        saved = await req.json()
        return {
          telegram: { bot_token_set: true, bot_token_hint: '…WXYZ', chat_id: '99' },
          retention_days: 7,
        }
      },
    })
    renderApp('/settings')

    const token = await screen.findByLabelText('Bot token')
    expect(token).toHaveAttribute('placeholder', expect.stringContaining('…ABCD'))
    await user.type(token, 'new-token-WXYZ')
    const days = screen.getByLabelText('Days')
    await user.clear(days)
    await user.type(days, '7')
    await user.click(screen.getByRole('button', { name: 'Save settings' }))

    await waitFor(() =>
      expect(saved).toEqual({
        telegram_bot_token: 'new-token-WXYZ',
        telegram_chat_id: '99',
        retention_days: 7,
      }),
    )
    expect(await screen.findByText('Saved.')).toBeInTheDocument()
  })
})
