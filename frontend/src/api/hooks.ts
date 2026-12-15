/**
 * React Query hooks over the API. Query keys:
 *   ['jobs', filters] · ['job', id] · ['filter-options'] · ['health']
 *   ['stats'] · ['profile']
 */
import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import {
  api,
  ApiError,
  unwrap,
  type ApplicationRunDetail,
  type CvAnalysis,
  type Health,
  type Job,
  type JobDetail,
  type JobList,
  type JobUpdate,
  type ProfileState,
  type Proposal,
  type SettingsUpdate,
} from './client'

export interface JobFilters {
  min_score?: number
  source?: string[]
  region?: string[]
  applied?: boolean
  date_from?: string
  date_to?: string
  q?: string
  sort?: 'match' | 'posted' | 'added'
  limit?: number
  offset?: number
}

export function useJobs(filters: JobFilters, enabled = true) {
  return useQuery({
    queryKey: ['jobs', filters],
    queryFn: () => unwrap(api.GET('/api/jobs', { params: { query: filters } })),
    placeholderData: keepPreviousData,
    enabled,
  })
}

export function useSettings() {
  return useQuery({
    queryKey: ['settings'],
    queryFn: () => unwrap(api.GET('/api/settings')),
  })
}

export function useSaveSettings() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: SettingsUpdate) => unwrap(api.PUT('/api/settings', { body })),
    onSuccess: (data) => qc.setQueryData(['settings'], data),
  })
}

export function useJob(id: number | null) {
  return useQuery({
    queryKey: ['job', id],
    queryFn: () =>
      unwrap(api.GET('/api/jobs/{job_id}', { params: { path: { job_id: id! } } })),
    enabled: id !== null,
  })
}

export function useFilterOptions() {
  return useQuery({
    queryKey: ['filter-options'],
    queryFn: () => unwrap(api.GET('/api/filter-options')),
    staleTime: 60_000,
  })
}

export function useStats() {
  return useQuery({
    queryKey: ['stats'],
    queryFn: () => unwrap(api.GET('/api/stats/summary')),
  })
}

export function useProfile() {
  return useQuery({
    queryKey: ['profile'],
    queryFn: () => unwrap(api.GET('/api/profile')),
    staleTime: 5 * 60_000,
  })
}

const isRunning = (h?: Health) =>
  !!h && Object.values(h.tasks).some((t) => t.state === 'running')

/** /health, polled every 2 s only while a background task runs. When a task
 *  finishes, everything that task can change is refetched. */
export function useHealth() {
  const qc = useQueryClient()
  const query = useQuery({
    queryKey: ['health'],
    queryFn: () => unwrap(api.GET('/api/health')),
    refetchInterval: (q) => (isRunning(q.state.data) ? 2000 : false),
  })
  const prev = useRef<Health | undefined>(undefined)
  useEffect(() => {
    const before = prev.current
    const now = query.data
    if (before && now) {
      for (const [name, task] of Object.entries(now.tasks)) {
        if (before.tasks[name]?.state === 'running' && task.state !== 'running') {
          invalidateData(qc)
        }
      }
    }
    prev.current = now
  }, [query.data, qc])
  return query
}

export function invalidateData(qc: QueryClient) {
  for (const key of ['jobs', 'job', 'stats', 'filter-options']) {
    void qc.invalidateQueries({ queryKey: [key] })
  }
}

/** POST /ingest or /rescore. 409 (already running) is not an error for the
 *  person: the task they asked for is happening. */
export function useStartTask(task: 'ingest' | 'rescore') {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (opts?: { onlyUnscored?: boolean }) => {
      try {
        if (task === 'ingest') return await unwrap(api.POST('/api/ingest'))
        return await unwrap(
          api.POST('/api/rescore', {
            params: { query: { only_unscored: opts?.onlyUnscored ?? false } },
          }),
        )
      } catch (e) {
        if (e instanceof ApiError && e.status === 409) {
          return { status: 'already running', detail: '' }
        }
        throw e
      }
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ['health'] }),
  })
}

/** PATCH a job's tracking fields with an optimistic update everywhere the
 *  job is cached (lists + detail), rolled back if the server says no. */
export function useUpdateJob() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, patch }: { id: number; patch: JobUpdate }) =>
      unwrap(
        api.PATCH('/api/jobs/{job_id}', { params: { path: { job_id: id } }, body: patch }),
      ),
    onMutate: async ({ id, patch }) => {
      await qc.cancelQueries({ queryKey: ['jobs'] })
      await qc.cancelQueries({ queryKey: ['job', id] })
      const lists = qc.getQueriesData<JobList>({ queryKey: ['jobs'] })
      const detail = qc.getQueryData<JobDetail>(['job', id])
      const apply = <T extends Job>(j: T): T =>
        j.id !== id
          ? j
          : {
              ...j,
              ...(patch.applied !== undefined && patch.applied !== null
                ? {
                    applied: patch.applied,
                    applied_date: patch.applied ? new Date().toISOString() : null,
                  }
                : {}),
              ...('interview_status' in patch ? { interview_status: patch.interview_status } : {}),
              ...('notes' in patch ? { notes: patch.notes } : {}),
              ...(patch.not_interested !== undefined && patch.not_interested !== null
                ? { not_interested: patch.not_interested }
                : {}),
            }
      qc.setQueriesData<JobList>({ queryKey: ['jobs'] }, (old) =>
        old ? { ...old, jobs: old.jobs.map(apply) } : old,
      )
      if (patch.not_interested) {
        // A hidden job leaves the list at once; the refetch confirms it.
        qc.setQueriesData<JobList>({ queryKey: ['jobs'] }, (old) =>
          old ? { ...old, jobs: old.jobs.filter((j) => j.id !== id) } : old,
        )
      }
      if (detail) qc.setQueryData<JobDetail>(['job', id], apply(detail))
      return { lists, detail }
    },
    onError: (_e, { id }, ctx) => {
      ctx?.lists.forEach(([key, data]) => qc.setQueryData(key, data))
      if (ctx?.detail) qc.setQueryData(['job', id], ctx.detail)
    },
    onSuccess: (job) => qc.setQueryData(['job', job.id], job),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['jobs'] })
      void qc.invalidateQueries({ queryKey: ['stats'] })
    },
  })
}

export function useAnalyseCv() {
  return useMutation({
    mutationFn: ({
      file,
      location,
      targetLocations,
    }: {
      file: File
      location: string
      targetLocations: string[]
    }) =>
      unwrap(
        api.POST('/api/profile/cv', {
          // openapi-fetch sends FormData as multipart/form-data.
          body: {} as never,
          bodySerializer: () => {
            const fd = new FormData()
            fd.append('file', file)
            if (location.trim()) fd.append('location', location.trim())
            targetLocations.forEach((t) => fd.append('target_locations', t))
            return fd
          },
        }),
      ).then((d) => d as CvAnalysis),
  })
}

export function useSaveProfile() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ proposal, rescore }: { proposal: Proposal; rescore: boolean }) =>
      unwrap(api.PUT('/api/profile', { params: { query: { rescore } }, body: proposal })),
    onSuccess: (res) => {
      qc.setQueryData<ProfileState>(['profile'], (old) =>
        old ? { ...old, configured: true, proposal: res.proposal } : old,
      )
      void qc.invalidateQueries({ queryKey: ['profile'] })
      void qc.invalidateQueries({ queryKey: ['health'] })
      void qc.invalidateQueries({ queryKey: ['filter-options'] })
    },
  })
}

// ---------------------------------------------------------------------------
// Application agent runs
// ---------------------------------------------------------------------------

export interface ApplicationFilters {
  status?: string
  job_id?: number
}

export function useApplications(filters: ApplicationFilters = {}) {
  return useQuery({
    queryKey: ['applications', filters],
    queryFn: () => unwrap(api.GET('/api/applications', { params: { query: filters } })),
    placeholderData: keepPreviousData,
  })
}

/** One run. Polls while it is running so a long step's progress shows up. */
export function useApplication(id: number | null) {
  return useQuery({
    queryKey: ['application', id],
    queryFn: () =>
      unwrap(
        api.GET('/api/applications/{run_id}', { params: { path: { run_id: id! } } }),
      ),
    enabled: id !== null,
    refetchInterval: (q) => (q.state.data?.status === 'running' ? 3000 : false),
  })
}

/** A run can change the run itself, its list, the job (applied + notes are
 *  written when a submission is recorded) and the dashboard. */
function invalidateRun(qc: QueryClient, run?: ApplicationRunDetail) {
  if (run) qc.setQueryData(['application', run.id], run)
  void qc.invalidateQueries({ queryKey: ['applications'] })
  void qc.invalidateQueries({ queryKey: ['jobs'] })
  void qc.invalidateQueries({ queryKey: ['stats'] })
  if (run) void qc.invalidateQueries({ queryKey: ['job', run.job_id] })
}

export function useCreateApplication() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (jobId: number) =>
      unwrap(api.POST('/api/applications', { body: { job_id: jobId } })),
    onSuccess: (run) => {
      qc.setQueryData(['application', run.id], run)
      void qc.invalidateQueries({ queryKey: ['applications'] })
    },
  })
}

/** Run the next step, or resume a handoff with a decision. */
export function useAdvanceApplication() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      id,
      decision,
    }: {
      id: number
      decision?: 'approved' | 'rejected'
    }) =>
      unwrap(
        api.POST('/api/applications/{run_id}/advance', {
          params: { path: { run_id: id } },
          body: decision ? { decision } : {},
        }),
      ),
    onSuccess: (run) => invalidateRun(qc, run),
  })
}

export function useCancelApplication() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) =>
      unwrap(
        api.POST('/api/applications/{run_id}/cancel', {
          params: { path: { run_id: id } },
        }),
      ),
    onSuccess: (run) => invalidateRun(qc, run),
  })
}
