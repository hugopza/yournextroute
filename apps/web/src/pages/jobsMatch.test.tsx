import '@testing-library/jest-dom/vitest'
import { toast } from 'sonner'
import { cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { mockApi, user } from '@/test/mockApi'
import { renderRoot, stubBrowser } from '@/test/render'

beforeEach(stubBrowser)
afterEach(() => {
  cleanup()
  toast.dismiss()
  vi.unstubAllGlobals()
})

// All data below is fictional.
const JOB_ID = '00000000-0000-4000-8000-0000000000b1'

const match = {
  score: 82,
  label: 'strong',
  strengths: ['Junior-level role fits your target seniority.', 'Skills you have: Python, SQL.'],
  gaps: ['Required skills not in your profile: Kubernetes.'],
  hard_flags: [],
  evidence: [],
  dimensions: [
    { key: 'experience', weight: 30, score: 100, note: null },
    { key: 'skills', weight: 25, score: 70, note: null },
    { key: 'role', weight: 20, score: 100, note: null },
    { key: 'company_type', weight: 15, score: null, note: null },
    { key: 'location', weight: 10, score: null, note: null },
  ],
  confidence: 'medium',
  coverage: 0.75,
  blocks_recommended: false,
  profile_empty: false,
  rules_version: 'test',
}

const job = {
  id: JOB_ID,
  title: 'Junior Data Engineer',
  company_id: null,
  company_name: 'Fictional Analytics',
  location_raw: 'Dublin, Ireland',
  city: 'Dublin',
  country: 'IE',
  workplace: 'hybrid',
  employment_type: null,
  department: null,
  seniority: 'junior',
  canonical_url: 'https://jobs.example.test/b1',
  apply_url: null,
  posted_at: '2026-12-01T09:00:00Z',
  first_seen_at: '2026-12-02T09:00:00Z',
  last_seen_at: '2026-12-08T09:00:00Z',
  status: 'open',
  closed_at: null,
  possible_duplicate_of_id: null,
  is_private: false,
  state: 'new',
  has_notes: false,
  match,
}

const detail = {
  ...job,
  description_html_safe: null,
  description_text: 'Fictional description.',
  seniority_evidence: null,
  closed_evidence: null,
  notes: null,
  sources: [],
  match: { ...match, hard_flags: [{ code: 'years', message: 'Requires 5+ years (you have ~1)', quote: '5+ years of experience' }] },
}

function routes(extra: Record<string, object | ((r: Request) => Response | Promise<Response>)> = {}) {
  return {
    'GET /api/health': { status: 'ok', version: '0.1.0' },
    'GET /api/v1/auth/status': { setup_required: false, registration_open: false },
    'GET /api/v1/me': user,
    'GET /api/v1/jobs': { items: [job], next_cursor: null },
    'GET /api/v1/sources': { items: [] },
    ...extra,
  }
}

const lastQuery = (api: ReturnType<typeof mockApi>) => {
  const requests = api.fn.mock.calls
    .map(([input]) => (input instanceof Request ? input : new Request(new URL(input as string, 'http://localhost'))))
    .filter((request) => request.method === 'GET' && new URL(request.url).pathname === '/api/v1/jobs')
  return new URL(requests.at(-1)!.url).searchParams
}

test('jobs default to Recommended sorted by match and show the match pill', async () => {
  const api = mockApi(routes())
  renderRoot('/jobs')

  const table = await screen.findByRole('table', { name: 'Jobs' })
  expect(await within(table).findByText('Junior Data Engineer')).toBeVisible()
  expect(within(table).getByText('Strong 82')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Recommended' })).toHaveAttribute('aria-pressed', 'true')
  expect(lastQuery(api).get('fit')).toBe('recommended')
  expect(lastQuery(api).get('sort')).toBe('match')
})

test('the segmented control switches fit and persists it in the URL', async () => {
  const api = mockApi(routes())
  const typing = userEvent.setup()
  renderRoot('/jobs')
  await screen.findByRole('table', { name: 'Jobs' })

  await typing.click(screen.getByRole('button', { name: 'Low match' }))
  await waitFor(() => expect(lastQuery(api).get('fit')).toBe('low'))
  expect(screen.getByRole('button', { name: 'Low match' })).toHaveAttribute('aria-pressed', 'true')

  await typing.click(screen.getByRole('button', { name: 'All' }))
  await waitFor(() => expect(lastQuery(api).get('fit')).toBe('all'))
  expect(lastQuery(api).get('sort')).toBeNull()
})

test('a fit stored in the URL is honoured on load', async () => {
  const api = mockApi(routes())
  renderRoot('/jobs?fit=low')
  await screen.findByRole('table', { name: 'Jobs' })
  expect(screen.getByRole('button', { name: 'Low match' })).toHaveAttribute('aria-pressed', 'true')
  expect(lastQuery(api).get('fit')).toBe('low')
})

test('an empty recommended list explains that nothing is hidden for good', async () => {
  mockApi(routes({ 'GET /api/v1/jobs': { items: [], next_cursor: null } }))
  const typing = userEvent.setup()
  renderRoot('/jobs')
  expect(await screen.findByText('No recommended jobs right now')).toBeVisible()
  await typing.click(screen.getByRole('button', { name: 'Show all jobs' }))
  expect(await screen.findByText('No jobs yet')).toBeVisible()
})

test('an empty profile shows a hint linking to My Profile', async () => {
  mockApi(
    routes({
      'GET /api/v1/jobs': { items: [{ ...job, match: { ...match, score: null, label: 'unknown', profile_empty: true } }], next_cursor: null },
    }),
  )
  renderRoot('/jobs')
  const hint = (await screen.findByText(/Your profile is empty, so jobs are not filtered/)).closest('p')!
  expect(within(hint).getByRole('link', { name: /My Profile/ })).toHaveAttribute('href', '/profile')
})

test('the drawer explains why a job matches and that it is not a hiring probability', async () => {
  mockApi(routes({ [`GET /api/v1/jobs/${JOB_ID}`]: detail }))
  const typing = userEvent.setup()
  renderRoot('/jobs')
  await typing.click(await screen.findByText('Junior Data Engineer'))

  const dialog = await screen.findByRole('dialog', { name: 'Junior Data Engineer' })
  const why = await within(dialog).findByRole('region', { name: 'Why this match' })
  expect(within(why).getByText('Strong 82')).toBeVisible()
  expect(within(why).getByText('Skills you have: Python, SQL.')).toBeVisible()
  expect(within(why).getByText('Required skills not in your profile: Kubernetes.')).toBeVisible()
  expect(within(why).getByText(/Requires 5\+ years \(you have ~1\)/)).toBeVisible()
  expect(within(why).getByText(/medium confidence, based on 3 of 5 dimensions/)).toBeVisible()
  expect(within(why).getByText(/not a probability of being hired/)).toBeVisible()
})
