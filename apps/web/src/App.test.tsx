import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('renders the shell and navigates to a section', async () => {
  vi.stubGlobal('matchMedia', () => ({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }))
  const fetch = vi.fn().mockResolvedValue(
    Response.json({ status: 'ok', version: '0.1.0' }),
  )
  vi.stubGlobal('fetch', fetch)

  render(
    <MemoryRouter>
      <App />
    </MemoryRouter>,
  )

  expect(screen.getByRole('heading', { name: 'Overview' })).toBeVisible()
  const nav = within(screen.getByRole('navigation', { name: 'Main navigation' }))
  expect(nav.getAllByRole('link').map((link) => link.textContent)).toEqual([
    'Overview', 'Jobs', 'Companies', 'Applications', 'Sources', 'My Profile', 'Settings',
  ])
  expect(nav.getByRole('link', { name: 'Overview' })).toHaveAttribute('aria-current', 'page')

  const jobs = nav.getByRole('link', { name: 'Jobs' })
  fireEvent.click(jobs)
  expect(screen.getByRole('heading', { name: 'Jobs' })).toBeVisible()
  expect(jobs).toHaveAttribute('aria-current', 'page')
  expect(await screen.findByText('API online')).toBeVisible()
  expect(fetch).toHaveBeenCalledWith('/api/health', expect.objectContaining({ cache: 'no-store' }))
})
