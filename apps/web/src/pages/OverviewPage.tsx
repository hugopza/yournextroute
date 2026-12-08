import { BriefcaseBusiness, Building2, ClipboardPen, Info, RefreshCw, TriangleAlert } from 'lucide-react'
import { Link } from 'react-router'
import { useFollowUpAction, useOverview, type OverviewPeriod } from '@/api/hooks'
import type { Schemas } from '@/api/client'
import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'
import { Pill } from '@/components/StatusPill'
import { Button } from '@/components/ui/controls'
import { useUrlState } from '@/hooks/useUrlState'
import { formatRelative, statusLabel, statusOrder } from '@/lib/applications'
import { formatDate, formatDateTime } from '@/lib/format'
import { useSyncAllWithToast } from '@/lib/sync'
import { toastError, toastSuccess } from '@/lib/toast'
import { cn } from '@/lib/utils'
import { useLogSentDialog } from '@/pages/applications/LogSentContext'

type Overview = Schemas['Overview']
type Metric = Schemas['Metric']
type Pending = Schemas['PendingAction']

const periods: OverviewPeriod[] = ['7d', '30d', '90d']

const tiles = [
  {
    key: 'new_opportunities',
    label: 'New opportunities',
    definition: 'Jobs first seen in the period that you have not dismissed and that are not possible duplicates.',
  },
  {
    key: 'applications_sent',
    label: 'Applications sent',
    definition: 'Applications whose first Sent event falls in the period, once per application. Drafts and extra messages do not count.',
  },
  {
    key: 'human_replies',
    label: 'Human replies',
    definition: "Applications with a first human reply in the period. Automatic acknowledgements don't count.",
  },
  {
    key: 'interviews',
    label: 'Interviews',
    definition: 'Applications that reached Interview in the period. Mentions without a scheduled interview do not count.',
  },
] as const

/** Text delta, never colour-only. The API supplies the numbers; nothing is recomputed here. */
function deltaText(metric: Metric, period: string): string {
  if (metric.previous === null) return 'No previous period to compare'
  const diff = metric.current - metric.previous
  if (diff === 0) return `Same as previous ${period}`
  return `${diff > 0 ? '+' : '−'}${Math.abs(diff)} vs previous ${period}`
}

function Tile({ label, definition, metric, period }: { label: string; definition: string; metric: Metric; period: string }) {
  const tipId = `tip-${label.replace(/\s+/g, '-').toLowerCase()}`
  return (
    <div className="rounded-lg border border-border p-4" data-testid="kpi-tile">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm text-muted-foreground">{label}</h3>
        <span className="group relative">
          <button
            type="button"
            aria-label={`What counts as ${label}`}
            aria-describedby={tipId}
            className="grid size-6 place-items-center rounded-sm text-subtle-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <Info className="size-3.5" aria-hidden="true" />
          </button>
          <span
            id={tipId}
            role="tooltip"
            className="invisible absolute right-0 top-7 z-10 w-60 rounded-md border border-border bg-popover p-2 text-meta text-popover-foreground shadow-overlay group-focus-within:visible group-hover:visible"
          >
            {definition}
          </span>
        </span>
      </div>
      <p className="mt-1 text-[1.75rem] font-semibold leading-9 tabular-nums" aria-label={`${label}: ${metric.current}`}>{metric.current}</p>
      <p className="text-meta text-muted-foreground">{deltaText(metric, period)}</p>
    </div>
  )
}

const pendingLabel: Record<Pending['type'], string> = {
  follow_up_overdue: 'Follow-up overdue',
  follow_up_due: 'Follow-up due',
  preparing: 'Finish and send',
}

function PendingRow({ item }: { item: Pending }) {
  const action = useFollowUpAction()
  const run = (input: Parameters<typeof action.mutate>[0], done: string) =>
    action.mutate(input, { onSuccess: () => toastSuccess(done), onError: (error) => toastError('Could not update follow-up', error.message) })
  const followUpId = item.follow_up_id
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm">
      <Pill tone={item.type === 'follow_up_overdue' ? 'negative' : item.type === 'follow_up_due' ? 'warning' : 'info'}>
        {pendingLabel[item.type]}
      </Pill>
      <Link to={`/applications?application=${item.application_id}`} className="min-w-0 flex-1 truncate text-primary hover:underline">
        {item.company_name}
        {item.title ? `: ${item.title}` : ''}
      </Link>
      {item.due_at && <span className="text-meta text-muted-foreground" title={formatDateTime(item.due_at)}>due {formatDate(item.due_at)}</span>}
      {followUpId && (
        <span className="flex gap-1">
          <Button variant="secondary" className="h-7" disabled={action.isPending} aria-label={`Complete follow-up for ${item.company_name}`} onClick={() => run({ id: followUpId, type: 'complete' }, 'Follow-up completed')}>
            Complete
          </Button>
          <Button variant="ghost" className="h-7" disabled={action.isPending} aria-label={`Snooze follow-up for ${item.company_name} 3 days`} onClick={() => run({ id: followUpId, type: 'snooze', days: 3 }, 'Snoozed 3 days')}>
            Snooze 3d
          </Button>
          <Button variant="ghost" className="h-7" disabled={action.isPending} aria-label={`Snooze follow-up for ${item.company_name} 7 days`} onClick={() => run({ id: followUpId, type: 'snooze', days: 7 }, 'Snoozed 7 days')}>
            Snooze 7d
          </Button>
        </span>
      )}
    </li>
  )
}

function Body({ data, period }: { data: Overview; period: OverviewPeriod }) {
  const counts = data.pipeline as Record<string, number>
  const total = statusOrder.reduce((sum, status) => sum + (counts[status] ?? 0), 0)
  const max = Math.max(1, ...statusOrder.map((status) => counts[status] ?? 0))
  const logSent = useLogSentDialog()
  const failing = data.sync.failing_sources

  return (
    <>
      <section aria-label="Key numbers" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {tiles.map((tile) => (
          <Tile key={tile.key} label={tile.label} definition={tile.definition} metric={data.metrics[tile.key]} period={period} />
        ))}
      </section>
      <p className="mt-2 text-sm text-muted-foreground">
        Companies contacted: <strong className="font-semibold tabular-nums text-foreground">{data.metrics.companies_contacted.current}</strong>
        {' '}
        <span className="text-meta">({deltaText(data.metrics.companies_contacted, period)}; separate from applications sent)</span>
      </p>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <section aria-label="Needs your attention" className="rounded-lg border border-border p-4">
          <h2 className="text-base font-semibold">Needs your attention ({data.pending_actions.length})</h2>
          {data.pending_actions.length === 0 ? (
            <p className="mt-2 text-sm text-muted-foreground">Nothing is waiting for you.</p>
          ) : (
            <ul className="mt-1 divide-y divide-border">
              {data.pending_actions.map((item) => (
                <PendingRow key={`${item.type}-${item.application_id}-${item.follow_up_id ?? ''}`} item={item} />
              ))}
            </ul>
          )}
        </section>

        <section aria-label="Pipeline" className="rounded-lg border border-border p-4">
          <h2 className="text-base font-semibold">Pipeline <span className="text-meta font-normal text-muted-foreground">(current)</span></h2>
          {total === 0 ? (
            <EmptyState
              className="py-6"
              title="No applications yet"
              description="Save a job or log an application you already sent to start your pipeline."
              actions={
                <>
                  <Link to="/jobs" className="inline-flex h-8 items-center rounded-md border border-border-strong px-3 text-sm font-medium hover:bg-surface-hover">Browse jobs</Link>
                  <Button onClick={() => logSent()}>Log application</Button>
                </>
              }
            />
          ) : (
            <ul className="mt-2 space-y-1.5">
              {statusOrder.map((status) => {
                const count = counts[status] ?? 0
                return (
                  <li key={status}>
                    <Link to={`/applications?status=${status}`} className="flex items-center gap-2 rounded-sm text-sm hover:bg-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                      <span className="w-24 shrink-0">{statusLabel(status)}</span>
                      <span className="h-2 flex-1 rounded-full bg-muted" aria-hidden="true">
                        <span className="block h-2 rounded-full bg-primary" style={{ width: `${(count / max) * 100}%` }} />
                      </span>
                      <span className="w-8 text-right tabular-nums">{count}</span>
                    </Link>
                  </li>
                )
              })}
            </ul>
          )}
        </section>
      </div>

      <section aria-label="Sync status" className="mt-4 rounded-lg border border-border p-4 text-sm">
        <h2 className="text-base font-semibold">Sync</h2>
        <p className="mt-1 text-muted-foreground">
          {data.sync.sources_total === 0 ? (
            <>No sources yet. <Link to="/sources" className="text-primary hover:underline">Add one on Sources</Link>.</>
          ) : data.sync.last_sync_at ? (
            <>Last sync <span title={formatDateTime(data.sync.last_sync_at)}>{formatRelative(data.sync.last_sync_at)}</span> across {data.sync.sources_total} source{data.sync.sources_total === 1 ? '' : 's'}.</>
          ) : (
            'No sync has run yet.'
          )}
        </p>
        {failing.length > 0 && (
          <ul className="mt-2 space-y-1" aria-label="Sources needing attention">
            {failing.map((source) => (
              <li key={source.id} className="flex flex-wrap items-center gap-2">
                <TriangleAlert className="size-4 text-tone-negative-foreground" aria-hidden="true" />
                <span className="font-medium">{source.name}</span>
                <span className="capitalize text-muted-foreground">{source.health}</span>
                {source.last_error && <span className="text-meta text-muted-foreground">{source.last_error}</span>}
                <Link to="/sources" className="text-primary hover:underline">View on Sources</Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  )
}

export default function OverviewPage() {
  const url = useUrlState()
  const requested = url.get('period')
  const period: OverviewPeriod = periods.includes(requested as OverviewPeriod) ? (requested as OverviewPeriod) : '7d'
  const overview = useOverview(period)
  const sync = useSyncAllWithToast()
  const logSent = useLogSentDialog()

  const quick = 'inline-flex h-8 items-center gap-1.5 rounded-md border border-border-strong px-3 text-sm font-medium hover:bg-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring'

  return (
    <>
      <PageHeader
        title="Overview"
        description="What is new, what is pending and who replied."
        actions={
          <div role="group" aria-label="Period" className="flex rounded-md border border-border-strong p-0.5">
            {periods.map((value) => (
              <button
                key={value}
                type="button"
                aria-pressed={period === value}
                onClick={() => url.set({ period: value === '7d' ? null : value })}
                className={cn(
                  'h-7 rounded-sm px-2.5 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                  period === value ? 'bg-surface-hover font-medium' : 'text-muted-foreground hover:text-foreground',
                )}
              >
                {value}
              </button>
            ))}
          </div>
        }
      />

      <div role="group" aria-label="Quick actions" className="mb-4 flex flex-wrap gap-2">
        <Link to="/jobs" className={quick}><BriefcaseBusiness className="size-4" aria-hidden="true" /> Add job</Link>
        <Link to="/companies" className={quick}><Building2 className="size-4" aria-hidden="true" /> Add company</Link>
        <Button variant="secondary" onClick={() => logSent()}><ClipboardPen className="size-4" aria-hidden="true" /> Log application</Button>
        <Button variant="secondary" onClick={sync.run} disabled={sync.isPending}><RefreshCw className="size-4" aria-hidden="true" /> Sync now</Button>
      </div>

      {overview.isPending && <p className="text-sm text-muted-foreground">Loading…</p>}
      {overview.isError && (
        <div role="alert" className="rounded-lg border border-border p-4 text-sm">
          Could not load the overview. <Button variant="secondary" onClick={() => void overview.refetch()}>Retry</Button>
        </div>
      )}
      {overview.data && <Body data={overview.data} period={period} />}
    </>
  )
}
