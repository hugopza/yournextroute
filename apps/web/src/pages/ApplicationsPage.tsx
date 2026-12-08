import type { ColumnDef } from '@tanstack/react-table'
import { ClipboardList, Download, KanbanSquare, Plus, Table2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import {
  applicationsExportUrl,
  useApplications,
  useBoard,
  type ApplicationChannel,
  type ApplicationFilters,
  type ApplicationStatusValue,
} from '@/api/hooks'
import { DataTable } from '@/components/DataTable'
import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'
import { SearchInput } from '@/components/SearchInput'
import { StatusPill } from '@/components/StatusPill'
import { Button, SelectInput } from '@/components/ui/controls'
import { useUrlState } from '@/hooks/useUrlState'
import { channels, formatRelative, originLabel, roleLabel, statusLabel, statusOrder, type ApplicationSummary } from '@/lib/applications'
import { formatDate, formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'
import { ApplicationDrawer } from '@/pages/applications/ApplicationDrawer'
import { BoardView } from '@/pages/applications/Board'
import { useLogSentDialog } from '@/pages/applications/LogSentContext'
import { ChannelIcons, FollowUpBadge, StatusSelect } from '@/pages/applications/parts'
import { useStatusChangeWithUndo } from '@/pages/applications/useStatusChange'

type View = 'board' | 'table'
const viewKey = 'yournextroute-applications-view'

function readView(): View {
  try {
    return window.localStorage.getItem(viewKey) === 'table' ? 'table' : 'board'
  } catch {
    return 'board'
  }
}

function useStoredView() {
  const [view, setView] = useState<View>(readView)
  const choose = (next: View) => {
    setView(next)
    try {
      window.localStorage.setItem(viewKey, next)
    } catch {
      // The choice still applies for this session.
    }
  }
  return [view, choose] as const
}

export default function ApplicationsPage() {
  const url = useUrlState()
  const [storedView, setStoredView] = useStoredView()
  const logSent = useLogSentDialog()
  const status = useStatusChangeWithUndo()

  const statusParam = url.get('status')
  // A status filter (e.g. from the Overview pipeline) only makes sense in the table.
  const view: View = statusParam ? 'table' : storedView

  const filters: ApplicationFilters = useMemo(
    () => ({
      status: statusOrder.includes(statusParam as ApplicationStatusValue) ? [statusParam as ApplicationStatusValue] : undefined,
      kind: (url.get('kind') || undefined) as ApplicationFilters['kind'],
      channel: (url.get('channel') || undefined) as ApplicationChannel | undefined,
      has_open_follow_up: url.get('follow_up') === '1' ? true : undefined,
      company_id: url.get('company_id') || undefined,
      q: url.get('q') || undefined,
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [url.params],
  )
  const filtered = Object.values(filters).some((value) => value !== undefined)

  const list = useApplications(filters, view === 'table')
  const board = useBoard({ ...filters, status: undefined }, view === 'board')
  const items = useMemo(() => list.data?.pages.flatMap((page) => page.items) ?? [], [list.data])
  const openId = url.get('application') || null
  const open = (app: ApplicationSummary) => url.set({ application: app.id })

  const columns = useMemo<ColumnDef<ApplicationSummary>[]>(
    () => [
      {
        id: 'company',
        header: 'Company',
        accessorFn: (app) => app.company.name,
        cell: ({ row }) => <span className="font-medium">{row.original.company.name}</span>,
      },
      {
        id: 'role',
        header: 'Role / type',
        accessorFn: (app) => roleLabel(app),
        cell: ({ row }) => (
          <span className="block max-w-56 truncate" title={row.original.kind === 'spontaneous' ? 'Spontaneous application' : undefined}>
            {roleLabel(row.original)}
          </span>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => (
          <span className="flex items-center gap-2">
            <StatusPill status={statusLabel(row.original.status)} />
            <StatusSelect
              value={row.original.status}
              name={row.original.company.name}
              onChange={(next) => status.run(row.original, next)}
              className="h-6 w-auto px-1 text-meta"
            />
          </span>
        ),
      },
      { id: 'channels', header: 'Channels', enableSorting: false, accessorFn: (app) => app.channels.join(), cell: ({ row }) => <ChannelIcons values={row.original.channels} /> },
      { accessorKey: 'contacts_count', header: 'Contacts' },
      { accessorKey: 'cv_label', header: 'CV', cell: ({ getValue }) => getValue<string | null>() ?? '—' },
      { accessorKey: 'applied_at', header: 'Sent', cell: ({ getValue }) => formatDate(getValue<string | null>()) },
      {
        accessorKey: 'last_activity_at',
        header: 'Last activity',
        cell: ({ row }) => <span title={formatDateTime(row.original.last_activity_at)}>{formatRelative(row.original.last_activity_at)}</span>,
      },
      {
        id: 'follow_up',
        header: 'Follow-up',
        accessorFn: (app) => app.open_follow_up?.due_at ?? '',
        cell: ({ row }) =>
          row.original.follow_up_due ? <FollowUpBadge due /> : row.original.open_follow_up ? formatDate(row.original.open_follow_up.due_at) : '—',
      },
      { accessorKey: 'status_origin', header: 'Origin', cell: ({ row }) => originLabel[row.original.status_origin] },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [status.run],
  )

  const select = (key: string, label: string, options: [string, string][]) => (
    <SelectInput aria-label={label} value={url.get(key)} onChange={(event) => url.set({ [key]: event.target.value || null })} className="w-auto">
      <option value="">{label}</option>
      {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
    </SelectInput>
  )

  const noApplications = (
    <EmptyState
      icon={ClipboardList}
      title={filtered ? 'No applications match these filters' : 'No applications yet'}
      description={
        filtered
          ? 'Try removing a filter or searching for something broader.'
          : 'Save a job, or log an application you already sent, and it will appear here.'
      }
      actions={
        filtered ? undefined : (
          <>
            <Link to="/jobs" className="inline-flex h-8 items-center rounded-md border border-border-strong px-3 text-sm font-medium hover:bg-surface-hover">Browse jobs</Link>
            <Button onClick={() => logSent()}>Log application</Button>
          </>
        )
      }
    />
  )

  const boardIsEmpty = board.data !== undefined && board.data.columns.every((column) => column.count === 0)
  const exportHref = applicationsExportUrl(filters)

  return (
    <>
      <PageHeader
        title="Applications"
        description="Your application pipeline from Saved to Offer."
        actions={
          <>
            <div role="group" aria-label="View" className="flex rounded-md border border-border-strong p-0.5">
              {([['board', 'Board', KanbanSquare], ['table', 'Table', Table2]] as const).map(([value, label, Icon]) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={view === value}
                  onClick={() => {
                    setStoredView(value)
                    url.set({ status: null })
                  }}
                  className={cn(
                    'inline-flex h-7 items-center gap-1.5 rounded-sm px-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                    view === value ? 'bg-surface-hover font-medium' : 'text-muted-foreground hover:text-foreground',
                  )}
                >
                  <Icon className="size-4" aria-hidden="true" /> {label}
                </button>
              ))}
            </div>
            <a
              href={exportHref}
              download
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border-strong px-3 text-sm font-medium hover:bg-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <Download className="size-4" aria-hidden="true" /> Export CSV
            </a>
            <Button onClick={() => logSent()}>
              <Plus className="size-4" aria-hidden="true" /> Log application
            </Button>
          </>
        }
      />

      <form role="search" aria-label="Application filters" className="mb-3 flex flex-wrap items-center gap-2" onSubmit={(event) => event.preventDefault()}>
        <SearchInput label="Search applications" value={url.get('q')} onCommit={(value) => url.set({ q: value || null })} className="w-56" />
        {view === 'table' && select('status', 'Any status', statusOrder.map((value) => [value, statusLabel(value)]))}
        {select('kind', 'Any type', [['posted', 'Published job'], ['spontaneous', 'Spontaneous']])}
        {select('channel', 'Any channel', channels.map((c) => [c.value, c.label]))}
        <label className="inline-flex h-8 items-center gap-1.5 text-sm">
          <input
            type="checkbox"
            className="size-4 accent-primary"
            checked={url.get('follow_up') === '1'}
            onChange={(event) => url.set({ follow_up: event.target.checked ? '1' : null })}
          />
          Has follow-up
        </label>
        {filtered && (
          <Button variant="ghost" onClick={() => url.set({ q: null, status: null, kind: null, channel: null, follow_up: null, company_id: null })}>
            Clear filters
          </Button>
        )}
      </form>

      {view === 'table' ? (
        <>
          <DataTable
            label="Applications"
            columns={columns}
            data={items}
            getRowId={(app) => app.id}
            isLoading={list.isPending}
            error={list.isError ? 'Could not load applications.' : null}
            errorDetail={list.error?.message}
            onRetry={() => void list.refetch()}
            onRowClick={open}
            empty={noApplications}
          />
          {list.hasNextPage && (
            <div className="mt-3 flex justify-center">
              <Button variant="secondary" disabled={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>
                {list.isFetchingNextPage ? 'Loading…' : 'Load more'}
              </Button>
            </div>
          )}
        </>
      ) : board.isError ? (
        <div role="alert" className="rounded-lg border border-border p-4 text-sm">
          Could not load the board.{' '}
          <Button variant="secondary" onClick={() => void board.refetch()}>Retry</Button>
        </div>
      ) : board.isPending ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : boardIsEmpty ? (
        <div className="rounded-lg border border-border">{noApplications}</div>
      ) : (
        <BoardView board={board.data} onOpen={open} onMove={status.run} />
      )}

      {openId && <ApplicationDrawer applicationId={openId} onClose={() => url.set({ application: null })} />}
    </>
  )
}
