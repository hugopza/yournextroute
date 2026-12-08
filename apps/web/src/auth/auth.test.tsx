import '@testing-library/jest-dom/vitest'
import { cleanup, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { mockApi, problem, user } from '@/test/mockApi'
import { renderRoot, stubBrowser } from '@/test/render'

beforeEach(stubBrowser)
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const health = { 'GET /api/health': { status: 'ok', version: '0.1.0' } }

test('shows the first-run setup screen when setup is required, and signs in after creating the owner', async () => {
  const api = mockApi({
    ...health,
    'GET /api/v1/auth/status': { setup_required: true, registration_open: false },
    'POST /api/v1/auth/setup': () => Response.json(user, { status: 201 }),
    'GET /api/v1/settings': { theme: 'system', followup_days: 7, sync_interval_hours: 6, ai_enabled: false, ai_monthly_budget_microusd: 0, updated_at: '2026-12-08T10:00:00Z' },
  })
  const typing = userEvent.setup()
  renderRoot()

  expect(await screen.findByRole('heading', { name: 'Welcome to yourNextRoute' })).toBeVisible()
  await typing.type(screen.getByLabelText('Setup token'), 'fictional-setup-token')
  await typing.type(screen.getByLabelText('Display name'), 'Alex Example')
  await typing.type(screen.getByLabelText('Email'), 'alex@example.test')
  await typing.type(screen.getByLabelText('Password'), 'correct horse battery')
  await typing.type(screen.getByLabelText('Confirm password'), 'correct horse')
  await typing.click(screen.getByRole('button', { name: 'Create account' }))
  expect(await screen.findByText('Passwords do not match.')).toBeVisible()
  expect(api.callsTo('POST /api/v1/auth/setup')).toHaveLength(0)

  await typing.type(screen.getByLabelText('Confirm password'), ' battery')
  await typing.clear(screen.getByLabelText('Confirm password'))
  await typing.type(screen.getByLabelText('Confirm password'), 'correct horse battery')
  await typing.click(screen.getByRole('button', { name: 'Create account' }))

  expect(await screen.findByRole('heading', { level: 1, name: 'Overview' })).toBeVisible()
  expect(api.callsTo('POST /api/v1/auth/setup')[0].body).toMatchObject({
    email: 'alex@example.test', display_name: 'Alex Example', setup_token: 'fictional-setup-token',
  })
  expect(screen.getByTestId('user-menu')).toHaveTextContent('Alex Example')
})

test('shows login when there is no session; a failed login gives one generic message', async () => {
  mockApi({
    ...health,
    'GET /api/v1/auth/status': { setup_required: false, registration_open: false },
    'GET /api/v1/me': () => problem(401, 'Not authenticated.'),
    'POST /api/v1/auth/login': () => problem(401, 'Invalid email or password.'),
  })
  const typing = userEvent.setup()
  renderRoot('/profile')

  expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeVisible()
  await typing.type(screen.getByLabelText('Email'), 'nobody@example.test')
  await typing.type(screen.getByLabelText('Password'), 'wrong password')
  await typing.click(screen.getByRole('button', { name: 'Sign in' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Incorrect email or password.')
  expect(screen.queryByText(/exist|unknown|no account/i)).not.toBeInTheDocument()
})

test('signing out from the sidebar returns to the login screen', async () => {
  let signedIn = true
  mockApi({
    ...health,
    'GET /api/v1/auth/status': { setup_required: false, registration_open: false },
    'GET /api/v1/me': () => (signedIn ? Response.json(user) : problem(401, 'Not authenticated.')),
    'POST /api/v1/auth/logout': () => {
      signedIn = false
      return new Response(null, { status: 204 })
    },
  })
  const typing = userEvent.setup()
  renderRoot()

  await typing.click(await screen.findByRole('button', { name: 'Sign out' }))
  await waitFor(() => expect(screen.getByRole('heading', { name: 'Sign in' })).toBeVisible())
})
