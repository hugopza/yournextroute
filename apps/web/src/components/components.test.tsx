import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import type { ColumnDef } from '@tanstack/react-table'
import { afterEach, expect, test, vi } from 'vitest'
import { ConfidenceBadge, VerificationBadge } from '@/components/Badges'
import { DataTable } from '@/components/DataTable'
import { EmptyState } from '@/components/EmptyState'
import { StatusPill } from '@/components/StatusPill'
import { applicationStatuses, type ApplicationStatus } from '@/lib/statuses'

afterEach(cleanup)

type Row = { name: string; size: number }
const columns: ColumnDef<Row>[] = [
  { accessorKey: 'name', header: 'Name' },
  { accessorKey: 'size', header: 'Size' },
]
const rows: Row[] = [
  { name: 'Beta', size: 2 },
  { name: 'Alpha', size: 9 },
]

test('StatusPill renders its text label for every status', () => {
  for (const status of Object.keys(applicationStatuses) as ApplicationStatus[]) {
    render(<StatusPill status={status} />)
    expect(screen.getByText(status)).toBeVisible()
  }
})

test('verification and confidence badges carry text', () => {
  render(
    <>
      <VerificationBadge value="Inferred" />
      <ConfidenceBadge level="Low" />
    </>,
  )
  expect(screen.getByText('Inferred')).toBeVisible()
  expect(screen.getByText('Low confidence')).toBeVisible()
})

test('DataTable shows the provided empty state when there is no data', () => {
  render(
    <DataTable
      label="Things"
      columns={columns}
      data={[]}
      empty={<EmptyState title="No things yet" description="Things will appear here." />}
    />,
  )
  expect(screen.getByRole('heading', { name: 'No things yet' })).toBeVisible()
  expect(screen.queryByRole('table')).not.toBeInTheDocument()
})

test('DataTable loading state renders skeleton rows', () => {
  render(<DataTable label="Things" columns={columns} data={[]} isLoading skeletonRows={3} />)
  expect(screen.getAllByTestId('skeleton-row')).toHaveLength(3)
  expect(screen.getByRole('table', { name: 'Things' })).toHaveAttribute('aria-busy', 'true')
})

test('DataTable error state offers retry', () => {
  const onRetry = vi.fn()
  render(<DataTable label="Things" columns={columns} data={[]} error="Couldn't load things" onRetry={onRetry} />)
  expect(screen.getByRole('alert')).toHaveTextContent("Couldn't load things")
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  expect(onRetry).toHaveBeenCalledOnce()
})

test('DataTable sorts, hides columns and reports row clicks', () => {
  const onRowClick = vi.fn()
  render(<DataTable label="Things" columns={columns} data={rows} onRowClick={onRowClick} />)

  const names = () => within(screen.getByRole('table')).getAllByRole('row').slice(1).map((r) => r.firstChild?.textContent)
  expect(names()).toEqual(['Beta', 'Alpha'])

  fireEvent.click(screen.getByRole('button', { name: /Name/ }))
  expect(names()).toEqual(['Alpha', 'Beta'])
  expect(screen.getByRole('columnheader', { name: /Name/ })).toHaveAttribute('aria-sort', 'ascending')

  fireEvent.click(screen.getByLabelText('Size'))
  expect(screen.queryByRole('columnheader', { name: /Size/ })).not.toBeInTheDocument()

  fireEvent.click(screen.getByText('Alpha'))
  expect(onRowClick).toHaveBeenCalledWith(rows[1])
})

describe('ThemeSelect', () => {
  it('toggles between light and dark with one click and swaps the label', async () => {
    const { ThemeSelect } = await import('@/components/ThemeSelect')
    const { render, screen, fireEvent } = await import('@testing-library/react')
    const { setTheme } = await import('@/lib/theme')
    setTheme('light')
    render(<ThemeSelect />)
    fireEvent.click(screen.getByRole('button', { name: 'Switch to dark theme' }))
    expect(screen.getByRole('button', { name: 'Switch to light theme' })).toBeTruthy()
  })
})
