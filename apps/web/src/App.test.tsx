import '@testing-library/jest-dom/vitest'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import App from './App'
import { emptyOverview } from '@/test/fixtures'

beforeEach(() => {
  window.localStorage.clear()
  vi.stubGlobal('matchMedia', () => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }))
  // cmdk measures its list with ResizeObserver / scrollIntoView.
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  Element.prototype.scrollIntoView = vi.fn()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string) => {
      const url = new URL(input instanceof Request ? input.url : input, 'http://localhost')
      if (url.pathname === '/api/v1/jobs' || url.pathname === '/api/v1/companies') return Response.json({ items: [], next_cursor: null })
      if (url.pathname === '/api/v1/sources') return Response.json({ items: [] })
      if (url.pathname === '/api/v1/overview') return Response.json(emptyOverview)
      return Response.json({ status: 'ok', version: '0.1.0' })
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderApp(path = '/') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

test('renders the shell with nav, local mode indicator and API status', async () => {
  renderApp()

  expect(screen.getByRole('heading', { level: 1, name: 'Overview' })).toBeVisible()
  const nav = within(screen.getByRole('navigation', { name: 'Main navigation' }))
  expect(nav.getAllByRole('link').map((link) => link.textContent)).toEqual([
    'Overview', 'Jobs', 'Companies', 'Startups', 'Applications', 'Sources', 'My Profile', 'Settings',
  ])
  expect(nav.getByRole('link', { name: 'Overview' })).toHaveAttribute('aria-current', 'page')
  expect(screen.getByText('Local mode: sync runs only while the app is open')).toBeVisible()
  expect(screen.getByRole('link', { name: 'Skip to content' })).toHaveAttribute('href', '#main-content')
  expect(await screen.findByText('API online')).toBeVisible()
  expect(fetch).toHaveBeenCalledWith('/api/health', expect.objectContaining({ cache: 'no-store' }))
})

test('nav links change the page and show an empty state without fake rows', async () => {
  renderApp()
  const nav = within(screen.getByRole('navigation', { name: 'Main navigation' }))

  const jobs = nav.getByRole('link', { name: 'Jobs' })
  fireEvent.click(jobs)
  expect(screen.getByRole('heading', { level: 1, name: 'Jobs' })).toBeVisible()
  expect(jobs).toHaveAttribute('aria-current', 'page')
  expect(await screen.findByRole('heading', { level: 2, name: 'No recommended jobs right now' })).toBeVisible()
  expect(screen.queryByRole('table')).not.toBeInTheDocument()
})

test('sidebar collapses to an icon rail and persists', () => {
  renderApp()
  fireEvent.click(screen.getByRole('button', { name: 'Collapse sidebar' }))
  expect(window.localStorage.getItem('yournextroute-sidebar-collapsed')).toBe('1')
  const nav = within(screen.getByRole('navigation', { name: 'Main navigation' }))
  expect(nav.getByRole('link', { name: 'Jobs' })).toHaveTextContent('')
  expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBeVisible()
})

test('Ctrl+K opens the command palette and navigates', () => {
  renderApp()
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()

  fireEvent.keyDown(document, { key: 'k', ctrlKey: true })
  const dialog = screen.getByRole('dialog')
  expect(within(dialog).getByRole('option', { name: /Add job/ })).toBeVisible()

  fireEvent.click(within(dialog).getByRole('option', { name: /Go to Companies/ }))
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(screen.getByRole('heading', { level: 1, name: 'Companies' })).toBeVisible()
})

test('quick actions not built yet show a Coming soon toast', async () => {
  renderApp()
  fireEvent.keyDown(document, { key: 'k', ctrlKey: true })
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('option', { name: /Add job/ }))
  expect(await screen.findByText('Coming soon')).toBeVisible()
})

test('g then j navigates, but not while typing in an input', () => {
  renderApp()
  fireEvent.keyDown(document.body, { key: 'g' })
  fireEvent.keyDown(document.body, { key: 'j' })
  expect(screen.getByRole('heading', { level: 1, name: 'Jobs' })).toBeVisible()

  const input = document.createElement('input')
  document.body.append(input)
  act(() => input.focus())
  fireEvent.keyDown(input, { key: 'g' })
  fireEvent.keyDown(input, { key: 'o' })
  expect(screen.getByRole('heading', { level: 1, name: 'Jobs' })).toBeVisible()
  input.remove()
})

test('g then t navigates to Startups', () => {
  renderApp()
  fireEvent.keyDown(document.body, { key: 'g' })
  fireEvent.keyDown(document.body, { key: 't' })
  expect(screen.getByRole('heading', { level: 1, name: 'Startups' })).toBeVisible()
})

test('the Log application quick action opens the Log sent dialog', async () => {
  renderApp()
  fireEvent.keyDown(document, { key: 'k', ctrlKey: true })
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('option', { name: /Log application/ }))
  expect(await screen.findByRole('dialog', { name: 'Log application sent' })).toBeVisible()
})
