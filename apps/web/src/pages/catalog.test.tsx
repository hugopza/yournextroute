import '@testing-library/jest-dom/vitest'
import { toast } from 'sonner'
import { cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { mockApi, problem, user } from '@/test/mockApi'
import { renderRoot, stubBrowser } from '@/test/render'

beforeEach(stubBrowser)
afterEach(() => {
  cleanup()
  toast.dismiss()
  vi.unstubAllGlobals()
})

// All data below is fictional.
const COMPANY_ID = '00000000-0000-4000-8000-0000000000c1'
const JOB_ID = '00000000-0000-4000-8000-0000000000a1'
const SOURCE_ID = '00000000-0000-4000-8000-0000000000e1'

const job = {
  id: JOB_ID,
  title: 'Junior Backend Engineer',
  company_id: COMPANY_ID,
  company_name: 'Example Labs',
  location_raw: 'Dublin, Ireland',
  city: 'Dublin',
  country: 'IE',
  workplace: 'hybrid',
  employment_type: null,
  department: null,
  seniority: 'junior',
  canonical_url: 'https://jobs.example.test/1',
  apply_url: 'https://jobs.example.test/1/apply',
  posted_at: '2026-12-01T09:00:00Z',
  first_seen_at: '2026-12-02T09:00:00Z',
  last_seen_at: '2026-12-08T09:00:00Z',
  status: 'open',
  closed_at: null,
  possible_duplicate_of_id: null,
  is_private: false,
  state: 'new',
  has_notes: false,
}

const jobDetail = {
  ...job,
  description_html_safe: null,
  description_text: 'Build things.\n<script>window.__pwned = true</script><img src=x onerror="window.__pwned = true">',
  seniority_evidence: 'title contains "Junior"',
  closed_evidence: null,
  notes: null,
  sources: [],
}

const company = {
  id: COMPANY_ID,
  name: 'Example Labs',
  website: 'https://labs.example.test',
  domain: 'labs.example.test',
  description: 'A fictional developer tools company.',
  sector: 'Developer tools',
  city: 'Dublin',
  country: 'IE',
  careers_url: 'https://labs.example.test/careers',
  linkedin_company_url: null,
  ats_type: 'greenhouse',
  ats_verified: true,
  is_startup: true,
  founded_year: 2023,
  size_hint: '11-50',
  stage: 'Seed',
  tech_tags: ['python'],
  is_private: false,
  open_jobs_count: 1,
  watching: false,
  created_at: '2026-12-01T09:00:00Z',
  updated_at: '2026-12-08T09:00:00Z',
}

const companyDetail = {
  ...company,
  provenance_urls: [],
  notes: null,
  fit_reason: 'Python backend roles close to your profile.',
  contacts: [
    {
      id: '00000000-0000-4000-8000-0000000000d1',
      company_id: COMPANY_ID,
      kind: 'generic_email',
      name: null,
      role: null,
      email: 'jobs@labs.example.test',
      profile_url: null,
      verification: 'inferred',
      confidence: 'low',
      source_url: null,
      verified_at: null,
      notes: null,
      created_at: '2026-12-08T09:00:00Z',
      updated_at: '2026-12-08T09:00:00Z',
    },
  ],
}

const source = {
  id: SOURCE_ID,
  source_type: 'greenhouse',
  board_token: 'examplelabs',
  name: 'Example Labs',
  company_id: COMPANY_ID,
  health: 'ok',
  syncable: true,
  last_attempt_at: null,
  last_success_at: null,
  consecutive_failures: 0,
  last_error: null,
  subscription: { status: 'active', interval_hours: 24, created_at: '2026-12-01T09:00:00Z', updated_at: '2026-12-01T09:00:00Z' },
  last_run: null,
}

function routes(extra: Record<string, never | object | ((r: Request) => Response | Promise<Response>)> = {}) {
  return {
    'GET /api/health': { status: 'ok', version: '0.1.0' },
    'GET /api/v1/auth/status': { setup_required: false, registration_open: false },
    'GET /api/v1/me': user,
    'GET /api/v1/jobs': { items: [job], next_cursor: null },
    'GET /api/v1/companies': { items: [company], next_cursor: null },
    'GET /api/v1/sources': { items: [source] },
    ...extra,
  }
}

const queryOf = (api: ReturnType<typeof mockApi>, key: string) => {
  const urls = api.fn.mock.calls
    .map(([input]) => (input instanceof Request ? input : new Request(new URL(input as string, 'http://localhost'))))
    .filter((request) => `${request.method} ${new URL(request.url).pathname}` === key)
  return new URL(urls.at(-1)!.url).searchParams
}

test('jobs list renders rows and a filter change re-queries the API', async () => {
  const api = mockApi(routes())
  const typing = userEvent.setup()
  renderRoot('/jobs')

  const table = await screen.findByRole('table', { name: 'Jobs' })
  expect(await within(table).findByText('Junior Backend Engineer')).toBeVisible()
  expect(within(table).getByText('Example Labs')).toBeVisible()

  await typing.selectOptions(screen.getByLabelText('Any workplace'), 'remote')
  await waitFor(() => expect(queryOf(api, 'GET /api/v1/jobs').get('workplace')).toBe('remote'))

  await typing.type(screen.getByLabelText('Search jobs'), 'python')
  await waitFor(() => expect(queryOf(api, 'GET /api/v1/jobs').get('q')).toBe('python'))
})

test('jobs empty state explains how to add sources', async () => {
  mockApi(routes({ 'GET /api/v1/jobs': { items: [], next_cursor: null } }))
  renderRoot('/jobs?fit=all')
  expect(await screen.findByText('No jobs yet')).toBeVisible()
  expect(screen.getByRole('link', { name: 'Go to Sources' })).toHaveAttribute('href', '/sources')
})

test('Load more requests the next cursor page', async () => {
  const api = mockApi(
    routes({
      'GET /api/v1/jobs': (request) =>
        new URL(request.url).searchParams.get('cursor')
          ? Response.json({ items: [{ ...job, id: 'b', title: 'Second page job' }], next_cursor: null })
          : Response.json({ items: [job], next_cursor: 'abc' }),
    }),
  )
  const typing = userEvent.setup()
  renderRoot('/jobs')
  await typing.click(await screen.findByRole('button', { name: 'Load more' }))
  expect(await screen.findByText('Second page job')).toBeVisible()
  expect(queryOf(api, 'GET /api/v1/jobs').get('cursor')).toBe('abc')
})

test('job detail renders the description as text and never injects HTML', async () => {
  mockApi(routes({ [`GET /api/v1/jobs/${JOB_ID}`]: jobDetail }))
  const typing = userEvent.setup()
  renderRoot('/jobs')
  await typing.click(await screen.findByText('Junior Backend Engineer'))

  const dialog = await screen.findByRole('dialog', { name: 'Junior Backend Engineer' })
  const description = await within(dialog).findByTestId('job-description')
  expect(description).toHaveTextContent('<script>window.__pwned = true</script>')
  expect(description.querySelector('script, img')).toBeNull()
  expect((window as unknown as { __pwned?: boolean }).__pwned).toBeUndefined()

  const original = within(dialog).getByRole('link', { name: 'Open original posting' })
  expect(original).toHaveAttribute('target', '_blank')
  expect(original).toHaveAttribute('rel', 'noopener noreferrer')
})

test('company detail shows an inferred contact with a review-required label', async () => {
  mockApi(routes({ [`GET /api/v1/companies/${COMPANY_ID}`]: companyDetail }))
  const typing = userEvent.setup()
  renderRoot('/companies')
  await typing.click(await screen.findByText('Example Labs'))

  const dialog = await screen.findByRole('dialog', { name: 'Example Labs' })
  expect(await within(dialog).findByText('Inferred')).toBeVisible()
  expect(within(dialog).getByText('Review required')).toBeVisible()
  expect(within(dialog).getByText('Low confidence')).toBeVisible()
  expect(within(dialog).getByRole('link', { name: 'jobs@labs.example.test' })).toHaveAttribute('href', 'mailto:jobs@labs.example.test')
  expect(within(dialog).getByText('Python backend roles close to your profile.')).toBeVisible()
})

test('startups page queries with is_startup=true', async () => {
  const api = mockApi(routes())
  renderRoot('/startups')
  expect(await screen.findByRole('heading', { name: 'Startups' })).toBeVisible()
  await screen.findByText('Example Labs')
  expect(queryOf(api, 'GET /api/v1/companies').get('is_startup')).toBe('true')

  cleanup()
  const plain = mockApi(routes())
  renderRoot('/companies')
  await screen.findByText('Example Labs')
  expect(queryOf(plain, 'GET /api/v1/companies').has('is_startup')).toBe(false)
})

test('sidebar lists Startups right after Companies', async () => {
  mockApi(routes())
  renderRoot('/')
  const nav = await screen.findByRole('navigation', { name: 'Main navigation' })
  expect(within(nav).getAllByRole('link').map((link) => link.textContent)).toEqual([
    'Overview', 'Jobs', 'Companies', 'Startups', 'Applications', 'Sources', 'My Profile', 'Settings',
  ])
})

test('sync now on a source that is already running shows a friendly toast, not an error', async () => {
  const api = mockApi(
    routes({ [`POST /api/v1/sources/${SOURCE_ID}/sync`]: () => problem(409, 'Sync already running') }),
  )
  const typing = userEvent.setup()
  renderRoot('/sources')
  await typing.click(await screen.findByRole('button', { name: 'Sync Example Labs now' }))

  expect(await screen.findByText('Sync already running')).toBeVisible()
  expect(screen.getByText(/already running for this source/)).toBeVisible()
  expect(api.callsTo(`POST /api/v1/sources/${SOURCE_ID}/sync`)).toHaveLength(1)
  expect(screen.queryByText('Could not sync Example Labs')).not.toBeInTheDocument()
})

test('Sync all posts to the sync-all endpoint', async () => {
  const api = mockApi(
    routes({ 'POST /api/v1/sources/sync': Response.json({ queued_source_ids: [SOURCE_ID], skipped_source_ids: [] }, { status: 202 }) }),
  )
  const typing = userEvent.setup()
  renderRoot('/sources')
  await typing.click(await screen.findByRole('button', { name: 'Sync all' }))
  expect(await screen.findByText('Syncing 1 source')).toBeVisible()
  expect(api.callsTo('POST /api/v1/sources/sync')).toHaveLength(1)
})

test('command palette "Sync now" calls sync-all', async () => {
  const api = mockApi(
    routes({ 'POST /api/v1/sources/sync': Response.json({ queued_source_ids: [SOURCE_ID], skipped_source_ids: [] }, { status: 202 }) }),
  )
  const typing = userEvent.setup()
  renderRoot('/')
  await screen.findByRole('navigation', { name: 'Main navigation' })
  await typing.keyboard('{Control>}k{/Control}')
  await typing.click(await screen.findByRole('option', { name: /Sync now/ }))
  await waitFor(() => expect(api.callsTo('POST /api/v1/sources/sync')).toHaveLength(1))
  expect(screen.queryByText('Coming soon')).not.toBeInTheDocument()
})
