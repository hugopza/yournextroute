import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

export type Schemas = components['schemas']

/**
 * Typed client generated from apps/api/openapi.json. Requests are same-origin
 * (Vite proxies /api in dev), so the session cookie travels with credentials
 * 'include' and the API's Origin check sees our own origin. `fetch` is resolved
 * lazily so tests can stub `globalThis.fetch`.
 */
export const api = createClient<paths>({
  baseUrl: typeof window === 'undefined' ? 'http://localhost' : window.location.origin,
  credentials: 'include',
  fetch: (request) => globalThis.fetch(request),
})

export type Problem = Schemas['Problem']

export class ApiError extends Error {
  readonly status: number
  readonly problem: Problem | undefined

  constructor(status: number, problem?: Problem) {
    super(problem?.detail ?? problem?.title ?? `Request failed with status ${status}`)
    this.name = 'ApiError'
    this.status = status
    this.problem = problem
  }
}

function asProblem(error: unknown): Problem | undefined {
  return typeof error === 'object' && error !== null && 'title' in error ? (error as Problem) : undefined
}

/** Unwraps an openapi-fetch result, throwing ApiError on non-2xx. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    throw new ApiError(result.response.status, asProblem(result.error))
  }
  return result.data as T
}

/**
 * Maps a 422 problem to `{ 'facts.experience.0.title': 'message' }`.
 * The leading "body" segment is dropped.
 */
export function fieldErrors(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError) || error.status !== 422) return {}
  const out: Record<string, string> = {}
  for (const item of error.problem?.errors ?? []) {
    const loc = Array.isArray(item.loc) ? (item.loc as (string | number)[]) : []
    const path = (loc[0] === 'body' ? loc.slice(1) : loc).join('.')
    const msg = typeof item.msg === 'string' ? item.msg.replace(/^Value error, /, '') : 'Invalid value.'
    if (path && !(path in out)) out[path] = msg
  }
  return out
}
