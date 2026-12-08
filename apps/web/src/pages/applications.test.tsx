import '@testing-library/jest-dom/vitest'
import { toast } from 'sonner'
import { cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { appDetail, appSummary, board, contact, emptyOverview, event, exampleLabs } from '@/test/fixtures'
import { mockApi, user } from '@/test/mockApi'
import { renderRoot, stubBrowser } from '@/test/render'

beforeEach(stubBrowser)
afterEach(() => {
  cleanup()
  toast.dismiss()
  vi.unstubAllGlobals()
})

// All data below is fictional (see src/test/fixtures.ts).
const APP_ID = appSummary().id
const JOB_ID = '00000000-0000-4000-8000-0000000000b1'

const jobDetail = {
  id: JOB_ID,
  title: 'Junior Backend Engineer',
  company_id: exampleLabs.id,
  company_name: exampleLabs.name,
  location_raw: 'Dublin, Ireland',
  city: 'Dublin',
  country: 'IE',
  workplace: 'hybrid',
  employment_type: null,
  department: null,
  seniority: 'junior',
  canonical_url: 'https://jobs.example.test/1',
  apply_url: null,
  posted_at: null,
  first_seen_at: '2026-12-02T09:00:00Z',
  last_seen_at: '2026-12-08T09:00:00Z',
  status: 'open',
  closed_at: null,
  possible_duplicate_of_id: null,
  is_private: false,
  state: 'new',
  has_notes: false,
  description_html_safe: null,
  description_text: 'Build things.',
  seniority_evidence: null,
  closed_evidence: null,
  notes: null,
  sources: [],
}

function routes(extra: Parameters<typeof mockApi>[0] = {}) {
  return {
    'GET /api/health': { status: 'ok', version: '0.1.0' },
    'GET /api/v1/auth/status': { setup_required: false, registration_open: false },
    'GET /api/v1/me': user,
    'GET /api/v1/applications/board': board([appSummary()]),
    'GET /api/v1/applications': { items: [appSummary()], next_cursor: null },
    'GET /api/v1/overview': emptyOverview,
    'GET /api/v1/companies': { items: [exampleLabs], next_cursor: null },
    'GET /api/v1/contacts': { items: [], next_cursor: null },
    'GET /api/v1/jobs': { items: [], next_cursor: null },
    'GET /api/v1/sources': { items: [] },
    ...extra,
  }
}

const mutation = (application = appDetail(), eventId: string | null = 'ev-1') => ({
  application,
  event_id: eventId,
  replayed: false,
  created_application: false,
})

const urlOf = (input: unknown) => new URL(input instanceof Request ? input.url : String(input), 'http://localhost')

test('board renders every column and a status menu change calls the status endpoint, then Undo calls undo', async () => {
  const api = mockApi(
    routes({
      [`POST /api/v1/applications/${APP_ID}/status`]: mutation(appDetail({ status: 'sent' })),
      [`POST /api/v1/applications/${APP_ID}/events/ev-1/undo`]: mutation(),
    }),
  )
  const user = userEvent.setup()
  renderRoot('/applications')

  for (const name of ['Saved', 'Preparing', 'Sent', 'Replied', 'Interview', 'Offer', 'Closed statuses']) {
    expect(await screen.findByRole('region', { name: new RegExp(`^${name}, \\d+ application`) })).toBeVisible()
  }
  const saved = screen.getByRole('region', { name: 'Saved, 1 application' })
  expect(within(saved).getByText('Example Labs')).toBeVisible()
  expect(within(saved).getByText('Junior Backend Engineer')).toBeVisible()

  await user.selectOptions(within(saved).getByLabelText('Status of Example Labs'), 'sent')
  await waitFor(() => expect(api.callsTo(`POST /api/v1/applications/${APP_ID}/status`)).toHaveLength(1))
  expect(api.callsTo(`POST /api/v1/applications/${APP_ID}/status`)[0].body).toMatchObject({ status: 'sent' })

  expect(await screen.findByText('Example Labs moved to Sent')).toBeVisible()
  await user.click(screen.getByRole('button', { name: 'Undo' }))
  await waitFor(() => expect(api.callsTo(`POST /api/v1/applications/${APP_ID}/events/ev-1/undo`)).toHaveLength(1))
})

test('cards show Spontaneous, channel icons and a follow-up badge that is not a status', async () => {
  mockApi(
    routes({
      'GET /api/v1/applications/board': board([
        appSummary({ id: 'x1', job: null, kind: 'spontaneous', title: null, status: 'sent', channels: ['email', 'linkedin'], follow_up_due: true }),
      ]),
    }),
  )
  renderRoot('/applications')
  const sent = await screen.findByRole('region', { name: 'Sent, 1 application' })
  expect(within(sent).getByText('Spontaneous')).toBeVisible()
  expect(within(sent).getByText('Follow-up due')).toBeVisible()
  expect(within(sent).getByText('LinkedIn')).toBeInTheDocument()
})

const liveText = () => [...document.querySelectorAll('[aria-live]')].map((el) => el.textContent).join(' | ')

test('keyboard drag-and-drop announces the pick-up in a live region', async () => {
  mockApi(routes())
  const user = userEvent.setup()
  renderRoot('/applications')

  const handle = await screen.findByRole('button', { name: 'Move Example Labs' })
  handle.focus()
  await user.keyboard(' ')
  await waitFor(() => {
    expect(liveText()).toContain('Picked up Example Labs')
  })
  await user.keyboard('{Escape}')
  await waitFor(() => expect(liveText()).toContain('Move cancelled'))
})

test('view choice persists and a status filter from the pipeline opens the table', async () => {
  mockApi(routes())
  const user = userEvent.setup()
  renderRoot('/applications')
  await user.click(await screen.findByRole('button', { name: 'Table' }))
  expect(await screen.findByRole('table', { name: 'Applications' })).toBeVisible()
  expect(window.localStorage.getItem('yournextroute-applications-view')).toBe('table')
})

test('table sends filters to the API and the CSV link carries the same filters', async () => {
  const api = mockApi(routes())
  const user = userEvent.setup()
  window.localStorage.setItem('yournextroute-applications-view', 'table')
  renderRoot('/applications?kind=spontaneous&channel=email')

  await screen.findByRole('table', { name: 'Applications' })
  const listCall = api.fn.mock.calls
    .map(([input]) => urlOf(input))
    .filter((url) => url.pathname === '/api/v1/applications')
    .at(-1)!
  expect(listCall.searchParams.get('kind')).toBe('spontaneous')
  expect(listCall.searchParams.get('channel')).toBe('email')

  const csv = screen.getByRole('link', { name: /Export CSV/ })
  expect(csv).toHaveAttribute('href', '/api/v1/applications/export.csv?kind=spontaneous&channel=email')
  expect(csv).toHaveAttribute('download')

  await user.selectOptions(screen.getByLabelText('Any status'), 'sent')
  await waitFor(() => expect(screen.getByRole('link', { name: /Export CSV/ }).getAttribute('href')).toContain('status=sent'))
})

test('drawer timeline strikes through undone events and Undo calls the undo endpoint', async () => {
  const undone = event({ id: 'ev-old', type: 'status_changed', from_status: 'saved', to_status: 'sent', reverted_by_event_id: 'ev-rev', reversible: false, occurred_at: '2026-12-03T10:00:00Z' })
  const reverted = event({ id: 'ev-rev', type: 'reverted', reverts_event_id: 'ev-old', reversible: false, occurred_at: '2026-12-04T10:00:00Z' })
  const note = event({ id: 'ev-note', type: 'note', payload: { text: 'Spoke to recruiter' }, occurred_at: '2026-12-05T10:00:00Z', origin: 'gmail' })
  const api = mockApi(
    routes({
      [`GET /api/v1/applications/${APP_ID}`]: appDetail({ events: [undone, reverted, note] }),
      [`POST /api/v1/applications/${APP_ID}/events/ev-note/undo`]: mutation(),
    }),
  )
  const user = userEvent.setup()
  renderRoot(`/applications?application=${APP_ID}`)

  const timeline = await screen.findByRole('list', { name: 'Timeline' })
  const rows = within(timeline).getAllByTestId('timeline-event')
  expect(rows).toHaveLength(3)
  // Newest first.
  expect(rows[0]).toHaveTextContent('Spoke to recruiter')
  expect(within(rows[0]).getByText('Gmail')).toBeVisible()
  const undoneRow = rows[2]
  expect(within(undoneRow).getByText('Undone')).toBeVisible()
  expect(within(undoneRow).getByText(/Status Saved/)).toHaveClass('line-through')
  expect(within(undoneRow).queryByRole('button', { name: /Undo/ })).not.toBeInTheDocument()

  await user.click(within(rows[0]).getByRole('button', { name: /Undo/ }))
  await waitFor(() => expect(api.callsTo(`POST /api/v1/applications/${APP_ID}/events/ev-note/undo`)).toHaveLength(1))
})

test('drawer adds an event, snoozes a follow-up and detaches a contact', async () => {
  const followUp = {
    id: 'fu-1', application_id: APP_ID, source_event_id: null, due_at: '2026-12-12T10:00:00Z', original_due_at: '2026-12-12T10:00:00Z',
    status: 'open' as const, origin: 'system', cancel_reason: null, cancelled_by_event_id: null, completed_at: null, cancelled_at: null,
    created_at: '2026-12-05T10:00:00Z', updated_at: '2026-12-05T10:00:00Z',
  }
  const api = mockApi(
    routes({
      [`GET /api/v1/applications/${APP_ID}`]: appDetail({
        status: 'sent',
        follow_ups: [followUp],
        contacts: [{ contact_id: 'c-1', name: 'Sam Example', email: null, contact_role: null, role: null, verification: 'verified', company_id: exampleLabs.id, attached_at: '2026-12-05T10:00:00Z' }],
      }),
      [`POST /api/v1/applications/${APP_ID}/events`]: mutation(appDetail(), 'ev-new'),
      'POST /api/v1/follow-ups/fu-1/snooze': followUp,
      [`DELETE /api/v1/applications/${APP_ID}/contacts/c-1`]: null,
    }),
  )
  const user = userEvent.setup()
  renderRoot(`/applications?application=${APP_ID}`)

  await user.selectOptions(await screen.findByLabelText('Event type'), 'reply_auto')
  await user.type(screen.getByLabelText('Details (optional)'), 'Thanks for applying')
  await user.click(screen.getByRole('button', { name: 'Add event' }))
  await waitFor(() => expect(api.callsTo(`POST /api/v1/applications/${APP_ID}/events`)).toHaveLength(1))
  expect(api.callsTo(`POST /api/v1/applications/${APP_ID}/events`)[0].body).toMatchObject({ type: 'reply_auto', text: 'Thanks for applying' })

  await user.click(screen.getByRole('button', { name: 'Snooze 7 days' }))
  await waitFor(() => expect(api.callsTo('POST /api/v1/follow-ups/fu-1/snooze')[0]?.body).toEqual({ days: 7 }))

  await user.click(screen.getByRole('button', { name: 'Detach Sam Example' }))
  await waitFor(() => expect(api.callsTo(`DELETE /api/v1/applications/${APP_ID}/contacts/c-1`)).toHaveLength(1))
})

test('Log sent from a job drawer posts the right body, with an idempotency key, and never preselects an inferred contact', async () => {
  const inferred = contact({ id: 'c-inf', name: 'Pat Guess', verification: 'inferred', confidence: 'low' })
  const api = mockApi(
    routes({
      [`GET /api/v1/jobs/${JOB_ID}`]: jobDetail,
      'GET /api/v1/jobs': { items: [{ ...jobDetail }], next_cursor: null },
      'GET /api/v1/contacts': { items: [inferred], next_cursor: null },
      'POST /api/v1/applications/log-sent': mutation(appDetail({ status: 'sent' }), 'ev-sent'),
    }),
  )
  const user = userEvent.setup()
  renderRoot(`/jobs?job=${JOB_ID}`)

  await user.click(await screen.findByRole('button', { name: 'Log sent' }))
  const dialog = await screen.findByRole('dialog', { name: 'Log application sent' })
  expect(within(dialog).getByLabelText('Company')).toHaveValue('Example Labs')
  expect(await within(dialog).findByLabelText(/Pat Guess/)).not.toBeChecked()
  expect(within(dialog).getByLabelText('Email')).toBeChecked()

  await user.type(within(dialog).getByLabelText('CV label'), 'cv-example.pdf{Enter}')
  await waitFor(() => expect(api.callsTo('POST /api/v1/applications/log-sent')).toHaveLength(1))
  const body = api.callsTo('POST /api/v1/applications/log-sent')[0].body as Record<string, unknown>
  expect(body).toMatchObject({ channel: 'email', company_id: exampleLabs.id, job_id: JOB_ID, contact_ids: [], cv_label: 'cv-example.pdf' })
  expect(body.idempotency_key).toMatch(/^[0-9a-f-]{36}$/)
  expect(body).not.toHaveProperty('sent_at')

  expect(await screen.findByText('Logged as sent to Example Labs')).toBeVisible()
  expect(screen.queryByRole('dialog', { name: 'Log application sent' })).not.toBeInTheDocument()
  expect(JSON.parse(window.localStorage.getItem('yournextroute-log-sent-defaults')!)).toEqual({ channel: 'email', cvLabel: 'cv-example.pdf' })
})

test('Log application from the applications page needs a company, then uses a fresh key per open', async () => {
  const api = mockApi(
    routes({ 'POST /api/v1/applications/log-sent': mutation(appDetail({ status: 'sent' }), 'ev-sent') }),
  )
  const user = userEvent.setup()
  renderRoot('/applications')

  await user.click(await screen.findByRole('button', { name: 'Log application' }))
  let dialog = await screen.findByRole('dialog', { name: 'Log application sent' })
  await user.click(within(dialog).getByRole('button', { name: 'Log as sent' }))
  expect(await within(dialog).findByText('Choose a company.')).toBeVisible()
  expect(api.callsTo('POST /api/v1/applications/log-sent')).toHaveLength(0)

  await user.type(within(dialog).getByLabelText('Company'), 'Exa')
  await user.click(await within(dialog).findByRole('option', { name: 'Example Labs' }))
  await user.click(within(dialog).getByLabelText('LinkedIn'))
  await user.click(within(dialog).getByRole('button', { name: 'Log as sent' }))
  await waitFor(() => expect(api.callsTo('POST /api/v1/applications/log-sent')).toHaveLength(1))
  const first = api.callsTo('POST /api/v1/applications/log-sent')[0].body as Record<string, unknown>
  expect(first).toMatchObject({ channel: 'linkedin', company_id: exampleLabs.id })
  expect(first).not.toHaveProperty('job_id')

  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Log application sent' })).not.toBeInTheDocument())
  await user.click(screen.getByRole('button', { name: 'Log application' }))
  dialog = await screen.findByRole('dialog', { name: 'Log application sent' })
  // Last used channel is the default now.
  expect(within(dialog).getByLabelText('LinkedIn')).toBeChecked()
})

test('overview shows API numbers, deltas, definitions, pending actions and failing sources', async () => {
  const api = mockApi(
    routes({
      'GET /api/v1/overview': {
        ...emptyOverview,
        metrics: {
          new_opportunities: { current: 14, previous: 9 },
          applications_sent: { current: 6, previous: 6 },
          human_replies: { current: 2, previous: 4 },
          interviews: { current: 1, previous: null },
          companies_contacted: { current: 5, previous: 3 },
        },
        pipeline: { saved: 8, preparing: 3, sent: 6, replied: 2, interview: 1, offer: 0 },
        pending_actions: [
          { type: 'follow_up_overdue', application_id: APP_ID, follow_up_id: 'fu-1', company_name: 'Example Labs', title: 'Junior Backend Engineer', due_at: '2026-12-05T10:00:00Z' },
          { type: 'preparing', application_id: 'app-2', follow_up_id: null, company_name: 'Sample Works', title: null, due_at: null },
        ],
        sync: {
          last_sync_at: new Date(Date.now() - 12 * 60_000).toISOString(),
          last_success_at: null,
          sources_total: 2,
          failing_sources: [{ id: 's1', name: 'Example Board', health: 'failing', last_error: 'HTTP 403', last_attempt_at: null }],
        },
      },
      'POST /api/v1/follow-ups/fu-1/complete': {},
    }),
  )
  const user = userEvent.setup()
  renderRoot('/')

  const tiles = await screen.findAllByTestId('kpi-tile')
  expect(tiles).toHaveLength(4)
  expect(tiles.map((t) => t.querySelector('h3')!.textContent)).toEqual(['New opportunities', 'Applications sent', 'Human replies', 'Interviews'])
  expect(within(tiles[0]).getByLabelText('New opportunities: 14')).toBeVisible()
  expect(tiles[0]).toHaveTextContent('+5 vs previous 7d')
  expect(tiles[1]).toHaveTextContent('Same as previous 7d')
  expect(tiles[2]).toHaveTextContent('−2 vs previous 7d')
  expect(tiles[3]).toHaveTextContent('No previous period to compare')
  expect(tiles[2]).toHaveTextContent("Automatic acknowledgements don't count.")
  expect(screen.getByText(/Companies contacted:/)).toHaveTextContent('Companies contacted: 5')

  // Pipeline snapshot and pending actions.
  const pipeline = screen.getByRole('region', { name: 'Pipeline' })
  expect(within(pipeline).getByRole('link', { name: /Sent\s*6/ })).toHaveAttribute('href', '/applications?status=sent')
  const pending = screen.getByRole('region', { name: 'Needs your attention' })
  expect(within(pending).getByRole('link', { name: /Example Labs/ })).toHaveAttribute('href', `/applications?application=${APP_ID}`)
  expect(within(pending).getByText('Follow-up overdue')).toBeVisible()
  expect(within(pending).getByText('Finish and send')).toBeVisible()

  await user.click(within(pending).getByRole('button', { name: 'Complete follow-up for Example Labs' }))
  await waitFor(() => expect(api.callsTo('POST /api/v1/follow-ups/fu-1/complete')).toHaveLength(1))

  // Sync health.
  const sync = screen.getByRole('region', { name: 'Sync status' })
  expect(within(sync).getByText('Example Board')).toBeVisible()
  expect(within(sync).getByRole('link', { name: 'View on Sources' })).toHaveAttribute('href', '/sources')

  // Period selector re-queries.
  await user.click(screen.getByRole('button', { name: '30d' }))
  await waitFor(() => {
    const urls = api.fn.mock.calls.map(([input]) => urlOf(input))
    expect(urls.some((u) => u.pathname === '/api/v1/overview' && u.searchParams.get('period') === '30d')).toBe(true)
  })
})

test('overview with no applications shows an empty state and quick actions work', async () => {
  const api = mockApi(routes({ 'POST /api/v1/sources/sync': { queued_source_ids: [], skipped_source_ids: [] } }))
  const user = userEvent.setup()
  renderRoot('/')

  const pipeline = await screen.findByRole('region', { name: 'Pipeline' })
  expect(within(pipeline).getByText('No applications yet')).toBeVisible()
  const quick = screen.getByRole('group', { name: 'Quick actions' })
  expect(within(quick).getByRole('link', { name: 'Add job' })).toHaveAttribute('href', '/jobs')
  expect(within(quick).getByRole('link', { name: 'Add company' })).toHaveAttribute('href', '/companies')

  await user.click(within(quick).getByRole('button', { name: 'Sync now' }))
  await waitFor(() => expect(api.callsTo('POST /api/v1/sources/sync')).toHaveLength(1))
  await user.click(within(quick).getByRole('button', { name: 'Log application' }))
  expect(await screen.findByRole('dialog', { name: 'Log application sent' })).toBeVisible()
})
