import '@testing-library/jest-dom/vitest'
import { toast } from 'sonner'
import { cleanup, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { emptyProfile, mockApi, problem, user } from '@/test/mockApi'
import { renderRoot, stubBrowser } from '@/test/render'

beforeEach(stubBrowser)
afterEach(() => {
  cleanup()
  toast.dismiss()
  vi.unstubAllGlobals()
})

const savedVersion = {
  id: '00000000-0000-4000-8000-0000000000aa',
  version_no: 1,
  content_hash: 'abcdef0123456789',
  origin: 'manual',
  created_at: '2026-12-08T11:00:00Z',
}

function routes(extra: Record<string, never | object | ((r: Request) => Response | Promise<Response>)> = {}) {
  return {
    'GET /api/health': { status: 'ok', version: '0.1.0' },
    'GET /api/v1/auth/status': { setup_required: false, registration_open: false },
    'GET /api/v1/me': user,
    'GET /api/v1/profile': emptyProfile,
    'GET /api/v1/profile/versions': { items: [], next_cursor: null },
    ...extra,
  }
}

test('profile loads empty, saves a headline and lists the new version', async () => {
  const saved = { ...emptyProfile, facts: { ...emptyProfile.facts, headline: 'Backend engineer' }, current_version: savedVersion, updated_at: '2026-12-08T11:00:00Z' }
  let versions: object[] = []
  const api = mockApi(routes({
    'PUT /api/v1/profile': () => {
      versions = [savedVersion]
      return Response.json(saved)
    },
    'GET /api/v1/profile/versions': () => Response.json({ items: versions, next_cursor: null }),
  }))
  const typing = userEvent.setup()
  renderRoot('/profile')

  const headline = await screen.findByLabelText('Headline')
  expect(headline).toHaveValue('')
  expect(screen.getByLabelText('Summary')).toHaveValue('')
  expect(await screen.findByText('No versions yet. Every save creates one.')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Save profile' })).toBeDisabled()

  await typing.type(headline, 'Backend engineer')
  expect(screen.getByText('Unsaved changes')).toBeVisible()
  await typing.click(screen.getByRole('button', { name: 'Save profile' }))

  expect(await screen.findByText('Profile saved')).toBeVisible()
  expect(await screen.findByText('abcdef01')).toBeVisible()
  expect(screen.getByLabelText('Headline')).toHaveValue('Backend engineer')
  expect(screen.queryByText('Unsaved changes')).not.toBeInTheDocument()
  expect(api.callsTo('PUT /api/v1/profile')[0].body).toMatchObject({ facts: { headline: 'Backend engineer', summary: null } })
})

test('adds and removes an experience item, and sends it in the PUT body', async () => {
  const api = mockApi(routes({ 'PUT /api/v1/profile': { ...emptyProfile, updated_at: '2026-12-08T12:00:00Z' } }))
  const typing = userEvent.setup()
  renderRoot('/profile')

  await typing.click(await screen.findByRole('button', { name: 'Add experience' }))
  await typing.click(screen.getByRole('button', { name: 'Add experience' }))
  expect(screen.getAllByRole('group', { name: /^experience \d$/ })).toHaveLength(2)

  const second = screen.getByRole('group', { name: 'experience 2' })
  await typing.type(within(second).getByLabelText('Job title'), 'Platform engineer')
  await typing.type(within(second).getByLabelText('Company'), 'Example Corp')
  await typing.click(screen.getByRole('button', { name: 'Remove experience 1' }))

  const remaining = screen.getAllByRole('group', { name: /^experience \d$/ })
  expect(remaining).toHaveLength(1)
  expect(within(remaining[0]).getByLabelText('Job title')).toHaveValue('Platform engineer')

  await typing.click(screen.getByRole('button', { name: 'Save profile' }))
  await screen.findByText('Profile saved')
  const body = api.callsTo('PUT /api/v1/profile')[0].body as { facts: { experience: { title: string; company: string; location: unknown }[] } }
  expect(body.facts.experience).toHaveLength(1)
  expect(body.facts.experience[0]).toMatchObject({ title: 'Platform engineer', company: 'Example Corp' })
})

test('shows API validation errors on the matching field', async () => {
  mockApi(routes({
    'PUT /api/v1/profile': () =>
      problem(422, 'Request validation failed.', [
        { type: 'string_too_short', loc: ['body', 'facts', 'experience', 0, 'title'], msg: 'String should have at least 1 character' },
      ]),
  }))
  const typing = userEvent.setup()
  renderRoot('/profile')

  await typing.click(await screen.findByRole('button', { name: 'Add experience' }))
  await typing.type(screen.getByLabelText('Company'), 'Example Corp')
  await typing.click(screen.getByRole('button', { name: 'Save profile' }))

  const title = await screen.findByLabelText('Job title')
  expect(title).toHaveAttribute('aria-invalid', 'true')
  expect(screen.getByText('String should have at least 1 character')).toBeVisible()
  expect(screen.queryByText('Profile saved')).not.toBeInTheDocument()
})

test('chip inputs add and remove list values', async () => {
  mockApi(routes())
  const typing = userEvent.setup()
  renderRoot('/profile')

  await typing.type(await screen.findByLabelText('Target roles'), 'Data engineer{Enter}')
  const list = screen.getByRole('list', { name: 'Target roles list' })
  expect(within(list).getByText('Data engineer')).toBeVisible()
  await typing.click(screen.getByRole('button', { name: 'Remove Data engineer' }))
  expect(screen.queryByRole('list', { name: 'Target roles list' })).not.toBeInTheDocument()
})

test('warns before leaving the profile with unsaved changes', async () => {
  mockApi(routes())
  const typing = userEvent.setup()
  renderRoot('/profile')

  await typing.type(await screen.findByLabelText('Headline'), 'Draft')
  const jobs = () => within(screen.getByRole('navigation', { name: 'Main navigation' })).getByRole('link', { name: 'Jobs' })
  await typing.click(jobs())
  const dialog = await screen.findByRole('alertdialog')
  expect(dialog).toHaveTextContent('Leave without saving?')

  await typing.click(within(dialog).getByRole('button', { name: 'Keep editing' }))
  expect(screen.getByLabelText('Headline')).toHaveValue('Draft')
  await typing.click(jobs())
  await typing.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Leave' }))
  expect(await screen.findByRole('heading', { level: 1, name: 'Jobs' })).toBeVisible()
})

test('settings load from the API and save a partial update', async () => {
  const settings = { theme: 'light', followup_days: 7, sync_interval_hours: 6, ai_enabled: false, ai_monthly_budget_microusd: 5_000_000, updated_at: '2026-12-08T10:00:00Z' }
  const api = mockApi(routes({
    'GET /api/v1/settings': settings,
    'PATCH /api/v1/settings': { ...settings, followup_days: 10, updated_at: '2026-12-08T11:00:00Z' },
  }))
  const typing = userEvent.setup()
  renderRoot('/settings')

  const days = await screen.findByLabelText('Follow-up after (days)')
  expect(days).toHaveValue(7)
  expect(screen.getByLabelText('Monthly AI budget (USD)')).toHaveValue(5)
  await typing.clear(days)
  await typing.type(days, '10')
  await typing.click(screen.getByRole('button', { name: 'Save settings' }))

  expect(await screen.findByText('Settings saved')).toBeVisible()
  expect(api.callsTo('PATCH /api/v1/settings')[0].body).toMatchObject({ followup_days: 10, ai_monthly_budget_microusd: 5_000_000, theme: 'light' })
})

test('password change: wrong current password shows an error, success clears the form', async () => {
  const settings = { theme: 'light', followup_days: 7, sync_interval_hours: 6, ai_enabled: false, ai_monthly_budget_microusd: 0, updated_at: '2026-12-08T10:00:00Z' }
  let calls = 0
  const api = mockApi(routes({
    'GET /api/v1/settings': settings,
    'POST /api/v1/auth/password': () => (++calls === 1 ? problem(400, 'Current password is incorrect.') : new Response(null, { status: 204 })),
  }))
  const typing = userEvent.setup()
  renderRoot('/settings')
  const form = await screen.findByRole('form', { name: 'Change password' })
  await typing.type(within(form).getByLabelText('Current password'), 'wrong-password')
  await typing.type(within(form).getByLabelText('New password'), 'fictional new pass')
  await typing.type(within(form).getByLabelText('Confirm new password'), 'fictional new pass')
  await typing.click(within(form).getByRole('button', { name: 'Change password' }))
  expect(await within(form).findByText('Current password is incorrect.')).toBeVisible()
  await typing.click(within(form).getByRole('button', { name: 'Change password' }))
  expect(await screen.findByText('Password changed')).toBeVisible()
  expect(within(form).getByLabelText('Current password')).toHaveValue('')
  expect(api.callsTo('POST /api/v1/auth/password')[1].body).toMatchObject({ current_password: 'wrong-password', new_password: 'fictional new pass' })
})
