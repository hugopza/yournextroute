import '@testing-library/jest-dom/vitest'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import App from './App'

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
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ status: 'ok', version: '0.1.0' })))
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderApp(path = '/') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

test('renders the shell with nav, local mode indicator and API status', async () => {
  renderApp()

  expect(screen.getByRole('heading', { level: 1, name: 'Overview' })).toBeVisible()
  const nav = within(screen.getByRole('navigation', { name: 'Main navigation' }))
  expect(nav.getAllByRole('link').map((link) => link.textContent)).toEqual([
    'Overview', 'Jobs', 'Companies', 'Applications', 'Sources', 'My Profile', 'Settings',
  ])
  expect(nav.getByRole('link', { name: 'Overview' })).toHaveAttribute('aria-current', 'page')
  expect(screen.getByText('Local mode: sync runs only while the app is open')).toBeVisible()
  expect(screen.getByRole('link', { name: 'Skip to content' })).toHaveAttribute('href', '#main-content')
  expect(await screen.findByText('API online')).toBeVisible()
  expect(fetch).toHaveBeenCalledWith('/api/health', expect.objectContaining({ cache: 'no-store' }))
})

test('nav links change the page and show an empty state without fake rows', () => {
  renderApp()
  const nav = within(screen.getByRole('navigation', { name: 'Main navigation' }))

  const jobs = nav.getByRole('link', { name: 'Jobs' })
  fireEvent.click(jobs)
  expect(screen.getByRole('heading', { level: 1, name: 'Jobs' })).toBeVisible()
  expect(jobs).toHaveAttribute('aria-current', 'page')
  expect(screen.getByRole('heading', { level: 2, name: 'No jobs yet' })).toBeVisible()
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

test('quick actions show a Coming soon toast', async () => {
  renderApp()
  fireEvent.keyDown(document, { key: 'k', ctrlKey: true })
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('option', { name: /Sync now/ }))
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
