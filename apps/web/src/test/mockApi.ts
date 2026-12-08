import { vi } from 'vitest'

type Handler = (request: Request) => Response | Promise<Response>

/** Stubs fetch for the typed client. Keys are "METHOD /path". Unknown routes answer 500. */
export function mockApi(routes: Record<string, Handler | Response | object | null>) {
  const calls: { key: string; body: unknown }[] = []
  const fn = vi.fn(async (input: Request | string, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(input, 'http://localhost'), init)
    const key = `${request.method} ${new URL(request.url).pathname}`
    const text = request.method === 'GET' ? '' : await request.clone().text()
    const isJson = (request.headers.get('content-type') ?? '').includes('json')
    calls.push({ key, body: text ? (isJson ? JSON.parse(text) : text) : undefined })
    const route = routes[key]
    if (route === undefined) return Response.json({ title: `Unmocked ${key}`, status: 500 }, { status: 500 })
    if (typeof route === 'function') return route(request)
    if (route instanceof Response) return route.clone()
    if (route === null) return new Response(null, { status: 204 })
    return Response.json(route)
  })
  vi.stubGlobal('fetch', fn)
  return { fn, calls, callsTo: (key: string) => calls.filter((c) => c.key === key) }
}

export const problem = (status: number, detail: string, errors?: object[]) =>
  Response.json({ title: detail, status, detail, errors }, { status, headers: { 'content-type': 'application/problem+json' } })

/** Fictional test user. */
export const user = {
  id: '00000000-0000-4000-8000-000000000001',
  email: 'alex@example.test',
  display_name: 'Alex Example',
  timezone: 'UTC',
  role: 'owner',
  created_at: '2026-12-08T10:00:00Z',
}

export const emptyProfile = {
  facts: { headline: null, summary: null, experience: [], education: [], projects: [], languages: [], skills: [] },
  preferences: {
    locations: [], open_to_relocation: null, target_roles: [], seniority: [], company_types: [],
    sectors: [], work_modes: [], work_authorization: null,
  },
  current_version: null,
  updated_at: '2026-12-08T10:00:00Z',
}
