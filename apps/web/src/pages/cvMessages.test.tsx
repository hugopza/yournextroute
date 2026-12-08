import '@testing-library/jest-dom/vitest'
import { toast } from 'sonner'
import { cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { contact, exampleLabs } from '@/test/fixtures'
import { mockApi, user } from '@/test/mockApi'
import { renderRoot, stubBrowser } from '@/test/render'

beforeEach(stubBrowser)
afterEach(() => {
  cleanup()
  toast.dismiss()
  vi.unstubAllGlobals()
})

// All data below is fictional: Alex Example applying to Example Labs.
const JOB_ID = '00000000-0000-4000-8000-0000000000b1'
const RESUME_ID = '00000000-0000-4000-8000-0000000000e1'
const V1 = '00000000-0000-4000-8000-0000000000e2'
const V2 = '00000000-0000-4000-8000-0000000000e3'
const TAILORING_ID = '00000000-0000-4000-8000-0000000000f1'
const MESSAGE_ID = '00000000-0000-4000-8000-0000000000f2'

const emptyContent = {
  schema_version: 'cv.v1',
  basics: { name: 'Alex Example', label: null, email: null, phone: null, url: null, location: null, summary: null, profiles: [] },
  work: [],
  education: [],
  projects: [],
  skills: [],
  languages: [],
}

const versionSummary = (id: string, no: number, extra: Record<string, unknown> = {}) => ({
  id,
  resume_id: RESUME_ID,
  version_no: no,
  parent_version_id: null,
  kind: 'original_import',
  content_hash: 'h',
  source_file_id: null,
  job_id: null,
  company_id: null,
  change_notes: {},
  locked_at: null,
  created_at: '2026-12-08T10:00:00Z',
  ...extra,
})

const resumeOut = { id: RESUME_ID, name: 'Alex CV', is_base: true, created_at: '2026-12-08T10:00:00Z', updated_at: '2026-12-08T10:00:00Z', latest_version: versionSummary(V1, 1), versions_count: 1 }

const job = {
  id: JOB_ID,
  title: 'Junior Backend Engineer',
  company_id: exampleLabs.id,
  company_name: exampleLabs.name,
  description_text: 'Build things.',
  description_html_safe: null,
  match: null,
  sources: [],
}

const patchOk = {
  id: 'p1', op: 'rewrite', section: 'work', parent_id: 'w1', target_id: 'h1', field: 'text',
  new_text: 'Built Python services used by 3 teams', before_text: 'Built services', reason: 'The posting asks for Python.',
  origin: 'system', matched_keywords: ['python'], status: 'pending', validation: { ok: true, issues: [] },
}
const patchBlocked = {
  ...patchOk, id: 'p2', target_id: 'h2', new_text: 'Led a team of 40 engineers', before_text: 'Helped the team',
  reason: 'The posting mentions leadership.', validation: { ok: false, issues: ['"40" is not in your confirmed facts.'] },
}
const tailoring = (patches: object[], extra: object = {}) => ({
  id: TAILORING_ID, base_version_id: V1, job_id: JOB_ID, company_id: null, status: 'open', engine: 'rules', keywords: [{ skill: 'python', count: 2 }],
  patches, result_version_id: null, ai_used: false, created_at: '2026-12-08T10:00:00Z', updated_at: '2026-12-08T10:00:00Z', ...extra,
})

const message = (extra: object = {}) => ({
  id: MESSAGE_ID, channel: 'email', status: 'draft', subject: 'Junior Backend Engineer application', body: 'Hello,\nI am interested in [specific thing you liked about Example Labs].',
  application_id: null, company_id: exampleLabs.id, job_id: JOB_ID, contact_id: null, attached_cv_version_id: null, origin: 'template',
  template_version: 't1', prompt_version: null, language: 'en', max_chars: null, placeholders: ['[specific thing you liked about Example Labs]'], missing_info: [],
  checks: [], warnings: [], used_at: null, created_at: '2026-12-08T10:00:00Z', updated_at: '2026-12-08T10:00:00Z', ...extra,
})

function routes(extra: Parameters<typeof mockApi>[0] = {}) {
  return {
    'GET /api/health': { status: 'ok', version: '0.1.0' },
    'GET /api/v1/auth/status': { setup_required: false, registration_open: false },
    'GET /api/v1/me': user,
    'GET /api/v1/ai/status': { provider: 'none', enabled: false, available_providers: [], note: '' },
    'GET /api/v1/resumes': [resumeOut],
    'GET /api/v1/tailorings': [],
    'GET /api/v1/messages': { items: [], next_cursor: null },
    'GET /api/v1/contacts': { items: [], next_cursor: null },
    'GET /api/v1/companies': { items: [exampleLabs], next_cursor: null },
    'GET /api/v1/jobs': { items: [], next_cursor: null },
    'GET /api/v1/sources': { items: [] },
    [`GET /api/v1/jobs/${JOB_ID}`]: job,
    [`GET /api/v1/companies/${exampleLabs.id}`]: { ...exampleLabs, contacts: [], fit_reason: null, open_jobs_count: 0 },
    ...extra,
  }
}

test('import review lets Alex edit the draft, then confirm sends the edited content and the profile choice', async () => {
  const sourceFile = { id: 'file-1', kind: 'resume_source', original_name: 'alex-example.pdf', mime: 'application/pdf', size_bytes: 1200, sha256: 'x', created_at: '2026-12-08T10:00:00Z', download_url: '/api/v1/files/file-1' }
  const draft = {
    source_file: sourceFile,
    draft: { ...emptyContent, work: [{ id: 'w1', name: 'Example Corp', position: 'Develper', location: null, start_date: '2025-01', end_date: null, current: true, summary: null, highlights: [{ id: 'h1', text: 'Built services', hidden: false }], keywords: [], hidden: false }] },
    suggested_profile: { headline: null, summary: null, experience: [{ title: 'Developer', company: 'Example Corp', confirmed: false }], education: [], projects: [], languages: [], skills: [] },
    sections_detected: ['work'], unparsed_sections: ['Hobbies'], warnings: [], stats: { lines: 10, pages: 1, work: 1, education: 0, projects: 0, skills: 0, languages: 0 },
    notice: 'Check every line before saving.',
  }
  const api = mockApi(routes({
    'POST /api/v1/resumes/import': Response.json(draft, { status: 201 }),
    'POST /api/v1/resumes/import/confirm': Response.json({ resume: resumeOut, version: versionSummary(V1, 1), profile_version_id: 'pv-1', profile_warnings: [] }, { status: 201 }),
  }))
  const typing = userEvent.setup()
  renderRoot('/profile?tab=cv')

  expect(await screen.findByText(/PDF or DOCX, up to 5 MB/)).toBeVisible()
  await typing.upload(screen.getByLabelText('CV file'), new File(['%PDF-1.4 fictional'], 'alex-example.pdf', { type: 'application/pdf' }))

  const review = await screen.findByRole('region', { name: 'Review imported CV' })
  expect(within(review).getByText('Check every line before saving.')).toBeVisible()
  expect(within(review).getByText(/Hobbies/)).toBeVisible()
  expect(within(review).getByLabelText('CV name')).toHaveValue('alex-example')
  const position = within(review).getByLabelText('Position')
  await typing.clear(position)
  await typing.type(position, 'Developer')
  await typing.click(within(review).getByLabelText(/Also update my profile with these facts/))
  await typing.click(within(review).getByRole('button', { name: 'Confirm and save as original' }))

  await waitFor(() => expect(api.callsTo('POST /api/v1/resumes/import/confirm')).toHaveLength(1))
  const body = api.callsTo('POST /api/v1/resumes/import/confirm')[0].body as { content: { work: Record<string, unknown>[] }; profile_facts: { experience: Record<string, unknown>[] } } & Record<string, unknown>
  expect(body).toMatchObject({ source_file_id: 'file-1', name: 'alex-example', apply_to_profile: true })
  expect(body.content.work[0]).toMatchObject({ position: 'Developer', name: 'Example Corp' })
  expect(body.profile_facts.experience[0]).toMatchObject({ title: 'Developer' })
  expect(await screen.findByText('CV saved')).toBeVisible()
})

test('rejects a file that is not PDF or DOCX before uploading', async () => {
  const api = mockApi(routes())
  const typing = userEvent.setup({ applyAccept: false })
  renderRoot('/profile?tab=cv')
  await typing.upload(await screen.findByLabelText('CV file'), new File(['x'], 'notes.txt', { type: 'text/plain' }))
  expect(await screen.findByText('Only PDF or DOCX files are accepted.')).toBeVisible()
  expect(api.callsTo('POST /api/v1/resumes/import')).toHaveLength(0)
})

test('a sent (locked) version shows who it went to and cannot be edited', async () => {
  const locked = versionSummary(V1, 1, { locked_at: '2026-12-05T09:00:00Z' })
  mockApi(routes({
    [`GET /api/v1/resumes/${RESUME_ID}`]: { ...resumeOut, latest_version: locked, versions: [locked] },
    [`GET /api/v1/resume-versions/${V1}`]: { ...locked, content: emptyContent },
  }))
  const typing = userEvent.setup()
  renderRoot('/profile?tab=cv')

  const list = await screen.findByRole('list', { name: 'Versions of Alex CV' })
  expect(within(list).getByText(/Sent on/)).toBeVisible()
  await typing.click(within(list).getByRole('button', { name: 'View Alex CV v1' }))
  const dialog = await screen.findByRole('dialog', { name: 'Alex CV v1' })
  expect(await within(dialog).findByRole('button', { name: /Edit/ })).toBeDisabled()
  expect(within(dialog).getByLabelText('Name')).toHaveAttribute('readonly')
  expect(within(dialog).getByText(/cannot be edited/)).toBeVisible()
})

test('accepting and rejecting patches posts the decision, and a blocked patch explains why it cannot be accepted', async () => {
  const api = mockApi(routes({
    'POST /api/v1/tailorings': Response.json(tailoring([patchOk, patchBlocked]), { status: 201 }),
    [`GET /api/v1/tailorings/${TAILORING_ID}`]: tailoring([patchOk, patchBlocked]),
    [`POST /api/v1/tailorings/${TAILORING_ID}/patches/p1/decision`]: tailoring([{ ...patchOk, status: 'accepted' }, patchBlocked]),
    [`POST /api/v1/tailorings/${TAILORING_ID}/patches/p2/decision`]: tailoring([{ ...patchOk, status: 'accepted' }, { ...patchBlocked, status: 'rejected' }]),
  }))
  const typing = userEvent.setup()
  renderRoot(`/prepare?job=${JOB_ID}&step=cv`)

  expect(await screen.findByText('AI suggestions off — deterministic suggestions only.')).toBeVisible()
  await typing.click(await screen.findByRole('button', { name: 'Suggest tailoring' }))
  const patches = await screen.findAllByTestId('patch')
  expect(patches).toHaveLength(2)

  const blocked = patches[1]
  expect(within(blocked).getByText(/Blocked: this change cannot be accepted/)).toBeVisible()
  expect(within(blocked).getByText('"40" is not in your confirmed facts.')).toBeVisible()
  expect(within(blocked).getByRole('button', { name: /Accept change/ })).toBeDisabled()

  await typing.click(within(patches[0]).getByRole('button', { name: /Accept change/ }))
  await waitFor(() => expect(api.callsTo(`POST /api/v1/tailorings/${TAILORING_ID}/patches/p1/decision`)).toHaveLength(1))
  expect(api.callsTo(`POST /api/v1/tailorings/${TAILORING_ID}/patches/p1/decision`)[0].body).toEqual({ decision: 'accepted' })

  await typing.click(within(blocked).getByRole('button', { name: /Reject change/ }))
  await waitFor(() => expect(api.callsTo(`POST /api/v1/tailorings/${TAILORING_ID}/patches/p2/decision`)).toHaveLength(1))
  expect(api.callsTo(`POST /api/v1/tailorings/${TAILORING_ID}/patches/p2/decision`)[0].body).toEqual({ decision: 'rejected' })
  await waitFor(() => expect(screen.getByRole('button', { name: 'Create tailored version' })).toBeEnabled())
})

test('the LinkedIn invite counter enforces the 200 character limit', async () => {
  mockApi(routes({
    'POST /api/v1/messages/generate': Response.json(message({ channel: 'linkedin_invite', subject: null, body: 'Hi, I would like to connect.', max_chars: 200, placeholders: [] }), { status: 201 }),
  }))
  const typing = userEvent.setup()
  renderRoot(`/prepare?job=${JOB_ID}&step=messages`)

  await typing.click(await screen.findByRole('tab', { name: 'LinkedIn invite' }))
  await typing.click(await screen.findByRole('button', { name: 'Generate draft' }))
  const box = await screen.findByLabelText('Message')
  expect(screen.getByTestId('char-counter')).toHaveTextContent('28/200 characters')

  await typing.clear(box)
  await typing.click(box)
  await typing.paste('x'.repeat(201))
  expect(screen.getByTestId('char-counter')).toHaveTextContent('201/200 characters. 1 over the LinkedIn limit.')
  expect(screen.getByRole('alert')).toHaveTextContent('1 over')
  expect(screen.getByRole('button', { name: 'Save draft' })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Copy' })).toBeDisabled()

  await typing.clear(box)
  await typing.click(box)
  await typing.paste('x'.repeat(200))
  expect(screen.getByRole('button', { name: 'Save draft' })).toBeEnabled()
  expect(screen.getByText(/cannot carry an attachment/)).toBeVisible()
})

test('contacts are never preselected, inferred ones are labelled, placeholders are highlighted and email gets a mailto link', async () => {
  const inferred = contact({ id: 'c-inf', name: 'Pat Guess', email: 'pat@example.test', verification: 'inferred', confidence: 'low' })
  mockApi(routes({
    'GET /api/v1/contacts': { items: [inferred], next_cursor: null },
    'POST /api/v1/messages/generate': Response.json(message(), { status: 201 }),
  }))
  const typing = userEvent.setup()
  renderRoot(`/prepare?job=${JOB_ID}&step=messages`)

  expect(await screen.findByLabelText(/Pat Guess/)).not.toBeChecked()
  expect(screen.getByLabelText('No specific person')).toBeChecked()
  expect(screen.getByText('Inferred')).toBeVisible()
  expect(screen.getByText('Not confirmed: check before using.')).toBeVisible()

  await typing.click(screen.getByLabelText(/Pat Guess/))
  await typing.click(screen.getByRole('button', { name: 'Generate draft' }))
  const note = (await screen.findByText(/Fill in 1 placeholder/)).closest('[role="note"]')!
  expect(within(note as HTMLElement).getByText('[specific thing you liked about Example Labs]').tagName).toBe('MARK')
  const mail = screen.getByRole('link', { name: /Open in email app/ })
  expect(mail.getAttribute('href')).toMatch(/^mailto:pat@example\.test\?subject=Junior%20Backend%20Engineer%20application&body=/)
})

test('the "I\'m attaching my CV" checkbox sets and clears attached_cv_version_id', async () => {
  const api = mockApi(routes({
    'POST /api/v1/messages/generate': (request) =>
      request.clone().json().then((body: { attached_cv_version_id?: string }) =>
        Response.json(message({ attached_cv_version_id: body.attached_cv_version_id ?? null, body: 'Hello. My CV is attached.' }), { status: 201 })),
    [`PATCH /api/v1/messages/${MESSAGE_ID}`]: (request) =>
      request.clone().json().then((body: { attached_cv_version_id: string | null }) =>
        Response.json(message({ attached_cv_version_id: body.attached_cv_version_id }))),
  }))
  const typing = userEvent.setup()
  renderRoot(`/prepare?job=${JOB_ID}&step=cv`)

  // Without a chosen CV the box is disabled.
  await typing.click(await screen.findByLabelText('Use Alex CV v1 as it is'))
  expect(screen.getByTestId('chosen-cv')).toHaveTextContent('CV: Alex CV v1')
  await typing.click(screen.getByRole('button', { name: 'Continue to messages' }))

  const checkbox = await screen.findByLabelText(/I'm attaching my CV/)
  expect(checkbox).not.toBeChecked()
  await typing.click(checkbox)
  await typing.click(screen.getByRole('button', { name: 'Generate draft' }))
  await screen.findByLabelText('Message')
  expect(api.callsTo('POST /api/v1/messages/generate')[0].body).toMatchObject({ channel: 'email', job_id: JOB_ID, attached_cv_version_id: V1 })
  await waitFor(() => expect(screen.getByLabelText(/I'm attaching my CV/)).toBeChecked())

  await typing.click(screen.getByLabelText(/I'm attaching my CV/))
  await waitFor(() => expect(api.callsTo(`PATCH /api/v1/messages/${MESSAGE_ID}`)).toHaveLength(1))
  expect(api.callsTo(`PATCH /api/v1/messages/${MESSAGE_ID}`)[0].body).toEqual({ attached_cv_version_id: null })
  await waitFor(() => expect(screen.getByLabelText(/I'm attaching my CV/)).not.toBeChecked())
})

test('Log sent from the workspace sends the chosen resume_version_id and the version name as CV label', async () => {
  const tailored = versionSummary(V2, 2, { kind: 'tailored', job_id: JOB_ID })
  const api = mockApi(routes({
    'POST /api/v1/tailorings': Response.json(tailoring([{ ...patchOk, status: 'accepted' }]), { status: 201 }),
    [`GET /api/v1/tailorings/${TAILORING_ID}`]: tailoring([{ ...patchOk, status: 'accepted' }]),
    [`POST /api/v1/tailorings/${TAILORING_ID}/materialise`]: Response.json({ ...tailored, content: emptyContent }, { status: 201 }),
    'POST /api/v1/applications/log-sent': { application: { id: 'app-1' }, event_id: null, replayed: false, created_application: true },
  }))
  const typing = userEvent.setup()
  renderRoot(`/prepare?job=${JOB_ID}&step=cv`)

  await typing.click(await screen.findByRole('button', { name: 'Suggest tailoring' }))
  await typing.click(await screen.findByRole('button', { name: 'Create tailored version' }))
  await waitFor(() => expect(screen.getByTestId('chosen-cv')).toHaveTextContent('CV: Alex CV v2'))

  await typing.click(screen.getByRole('button', { name: 'Log sent' }))
  const dialog = await screen.findByRole('dialog', { name: 'Log application sent' })
  expect(within(dialog).getByLabelText('Company')).toHaveValue('Example Labs')
  expect(within(dialog).getByLabelText('CV label')).toHaveValue('Alex CV v2')
  await typing.click(within(dialog).getByRole('button', { name: 'Log as sent' }))

  await waitFor(() => expect(api.callsTo('POST /api/v1/applications/log-sent')).toHaveLength(1))
  expect(api.callsTo('POST /api/v1/applications/log-sent')[0].body).toMatchObject({
    company_id: exampleLabs.id,
    job_id: JOB_ID,
    resume_version_id: V2,
    cv_label: 'Alex CV v2',
    contact_ids: [],
  })
})

test('the application drawer shows the CV version used with its locked badge, a download and the linked drafts', async () => {
  const APP_ID = '00000000-0000-4000-8000-0000000000a1'
  const locked = versionSummary(V2, 2, { kind: 'tailored', locked_at: '2026-12-08T09:00:00Z' })
  const summary = { id: APP_ID, resume_version_id: V2, company: exampleLabs, job: { id: JOB_ID, title: 'Junior Backend Engineer', status: 'open', canonical_url: null }, kind: 'posted', title: 'Junior Backend Engineer', status: 'sent', status_origin: 'manual', channels: ['email'], cv_label: 'Alex CV v2', applied_at: '2026-12-08T09:00:00Z', last_human_reply_at: null, last_activity_at: '2026-12-08T09:00:00Z', contacts_count: 0, open_follow_up: null, follow_up_due: false, created_at: '2026-12-08T09:00:00Z', updated_at: '2026-12-08T09:00:00Z' }
  const api = mockApi(routes({
    [`GET /api/v1/applications/${APP_ID}`]: { ...summary, notes: null, contacts: [], events: [], follow_ups: [], other_active_at_company: 0 },
    'GET /api/v1/applications': { items: [summary], next_cursor: null },
    'GET /api/v1/applications/board': { columns: [] },
    [`GET /api/v1/resume-versions/${V2}`]: { ...locked, content: emptyContent },
    [`GET /api/v1/resumes/${RESUME_ID}`]: { ...resumeOut, latest_version: locked, versions: [locked] },
    'GET /api/v1/messages': { items: [message({ status: 'used', application_id: APP_ID })], next_cursor: null },
    [`POST /api/v1/resume-versions/${V2}/exports`]: Response.json({ id: 'x1', resume_version_id: V2, format: 'pdf', template: 't', created_at: '2026-12-08T10:00:00Z', file: { id: 'f1', kind: 'resume_export', original_name: 'alex-cv.pdf', mime: 'application/pdf', size_bytes: 10, sha256: 'x', created_at: '2026-12-08T10:00:00Z', download_url: '/api/v1/files/f1' } }, { status: 201 }),
  }))
  const typing = userEvent.setup()
  renderRoot(`/applications?application=${APP_ID}`)

  const section = await screen.findByRole('region', { name: 'CV and drafts' })
  expect(await within(section).findByText('Alex CV v2')).toBeVisible()
  expect(within(section).getByText(/Sent on/)).toBeVisible()
  expect(within(section).getByText('Sent')).toBeVisible()
  await typing.click(within(section).getByRole('button', { name: /Download PDF/ }))
  await waitFor(() => expect(api.callsTo(`POST /api/v1/resume-versions/${V2}/exports`)).toHaveLength(1))
  expect(api.callsTo(`POST /api/v1/resume-versions/${V2}/exports`)[0].body).toEqual({ format: 'pdf' })
})
