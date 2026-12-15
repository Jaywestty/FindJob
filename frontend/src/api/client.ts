/**
 * Typed client for the local JobTool API (everything under /api).
 *
 * Types come from src/api/schema.d.ts, generated from the API's own
 * /openapi.json (`npm run gen:api` with the API running) — never edit them
 * by hand; regenerate in the same change as any API change.
 */
import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

export type Schemas = components['schemas']
export type Job = Schemas['JobOut']
export type JobDetail = Schemas['JobDetailOut']
export type JobList = Schemas['JobListOut']
export type FilterOptions = Schemas['FilterOptionsOut']
export type Health = Schemas['HealthOut']
export type TaskState = Schemas['TaskStateOut']
export type Stats = Schemas['StatsOut']
export type Proposal = Schemas['ProfileProposal']
export type ProfileState = Schemas['ProfileStateOut']
export type CvAnalysis = Schemas['CvAnalysisOut']
export type JobUpdate = Schemas['JobUpdate']
export type Settings = Schemas['SettingsOut']
export type SettingsUpdate = Schemas['SettingsUpdate']
export type ApplicationRun = Schemas['ApplicationRunOut']
export type ApplicationRunDetail = Schemas['ApplicationRunDetailOut']
export type ApplicationList = Schemas['ApplicationListOut']
export type ApplicationStep = Schemas['ApplicationStepOut']

/** A step's handoff payload (stored as free-form JSON by the API). */
export type Handoff = {
  kind?: string
  message?: string
  url?: string | null
}

// Absolute base so the same code works in the browser and under jsdom tests.
const baseUrl =
  import.meta.env.VITE_API_BASE ??
  (typeof window !== 'undefined' ? window.location.origin : 'http://127.0.0.1:8000')

// fetch is looked up per call (not captured once) so tests can stub it.
export const api = createClient<paths>({ baseUrl, fetch: (req) => globalThis.fetch(req) })

/** An API error with a message fit to show a person. */
export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** FastAPI `detail` is a string, a list of strings (ours), or a list of
 *  validation objects ({msg, loc}). Turn any of them into one sentence. */
export function errorMessage(error: unknown, status: number): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((d) => (typeof d === 'string' ? d : (d as { msg?: string }).msg ?? ''))
      .filter(Boolean)
      .join('; ')
  }
  return status === 0 ? 'Cannot reach the JobTool API.' : `Request failed (${status}).`
}

/** Return data or throw ApiError — for use inside react-query fns. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result
  try {
    result = await call
  } catch {
    throw new ApiError(0, 'Cannot reach the JobTool API. Is it running? (uv run uvicorn api:app)')
  }
  const { data, error, response } = result
  if (error !== undefined || !response.ok) {
    throw new ApiError(response.status, errorMessage(error, response.status))
  }
  return data as T
}
