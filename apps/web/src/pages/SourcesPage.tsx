import type { ColumnDef } from '@tanstack/react-table'
import { History, Pause, Play, RefreshCw, Rss } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { ApiError, type Schemas } from '@/api/client'
import { usePauseResumeSource, useSourceRuns, useSources, useSyncSource } from '@/api/hooks'
import { DataTable } from '@/components/DataTable'
import { Drawer } from '@/components/Drawer'
import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'
import { Pill, type Tone } from '@/components/StatusPill'
import { Button } from '@/components/ui/controls'
import { formatDateTime } from '@/lib/format'
import { ALREADY_RUNNING, useSyncAllWithToast } from '@/lib/sync'
import { toastError, toastSuccess } from '@/lib/toast'

type Source = Schemas['SourceOut']
type Run = Schemas['SyncRunOut']

const runTone: Record<Run['status'], Tone> = { running: 'info', succeeded: 'positive', partial: 'warning', failed: 'negative' }
const runLabel: Record<Run['status'], string> = { running: 'Running', succeeded: 'Succeeded', partial: 'Partial', failed: 'Failed' }

function RunCounts({ run }: { run: Run }) {
  return (
    <span className="text-meta text-muted-foreground">
      {run.fetched_count} fetched · {run.created_count} new · {run.updated_count} updated · {run.closed_count} closed
      {run.item_error_count > 0 && ` · ${run.item_error_count} item errors`}
    </span>
  )
}

function RunHistory({ source, onClose }: { source: Source; onClose: () => void }) {
  const runs = useSourceRuns(source.id)
  return (
    <Drawer title={`Run history: ${source.name}`} onClose={onClose}>
      {runs.isPending && <p className="text-sm text-muted-foreground">Loading…</p>}
      {runs.isError && <p role="alert" className="text-sm text-destructive">Could not load run history.</p>}
      {runs.data && runs.data.items.length === 0 && <p className="text-sm text-muted-foreground">This source has not run yet.</p>}
      <ul className="space-y-2">
        {runs.data?.items.map((run) => (
          <li key={run.id} className="space-y-1 rounded-md border border-border p-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <Pill tone={runTone[run.status]}>{runLabel[run.status]}</Pill>
              <span className="text-sm">{formatDateTime(run.started_at)}</span>
              <span className="text-meta text-muted-foreground">{run.trigger}</span>
            </div>
            <RunCounts run={run} />
            {run.error_message && <p className="text-meta text-destructive">{run.error_message}</p>}
          </li>
        ))}
      </ul>
    </Drawer>
  )
}

export default function SourcesPage() {
  const sources = useSources()
  const pauseResume = usePauseResumeSource()
  const sync = useSyncSource()
  const syncAll = useSyncAllWithToast()
  const [historyFor, setHistoryFor] = useState<string | null>(null)

  const syncOne = (source: Source) =>
    sync.mutate(source.id, {
      onSuccess: (run) =>
        run.status === 'failed'
          ? toastError(`Sync of ${source.name} failed`, run.error_message ?? undefined)
          : toastSuccess(`Synced ${source.name}`, `${run.created_count} new, ${run.updated_count} updated, ${run.closed_count} closed.`),
      onError: (error) =>
        error instanceof ApiError && error.status === 409
          ? toast.info('Sync already running', { description: ALREADY_RUNNING })
          : toastError(`Could not sync ${source.name}`, error.message),
    })

  const toggle = (source: Source) => {
    const action = source.subscription.status === 'active' ? 'pause' : 'resume'
    pauseResume.mutate(
      { id: source.id, action },
      {
        onSuccess: () => toastSuccess(action === 'pause' ? `Paused ${source.name}` : `Resumed ${source.name}`),
        onError: (error) => toastError('Could not update source', error.message),
      },
    )
  }

  const columns: ColumnDef<Source>[] = [
    { accessorKey: 'name', header: 'Company', cell: ({ row }) => <span className="font-medium">{row.original.name}</span> },
    { accessorKey: 'source_type', header: 'Type', cell: ({ row }) => <Pill tone="neutral">{row.original.source_type}</Pill> },
    {
      id: 'status',
      header: 'Status',
      accessorFn: (source) => source.subscription.status,
      cell: ({ row }) => (
        <span className="flex items-center gap-1.5">
          <Pill tone={row.original.subscription.status === 'active' ? 'positive' : 'neutral'}>
            {row.original.subscription.status === 'active' ? 'Active' : 'Paused'}
          </Pill>
          {!row.original.syncable && <Pill tone="warning" title="This source cannot be fetched automatically">Not syncable</Pill>}
        </span>
      ),
    },
    {
      id: 'last_run',
      header: 'Last run',
      accessorFn: (source) => source.last_run?.started_at ?? '',
      cell: ({ row }) => {
        const run = row.original.last_run
        if (!run) return <span className="text-muted-foreground">Never</span>
        return (
          <span className="flex flex-col py-0.5 leading-tight">
            <span className="flex items-center gap-1.5">
              <Pill tone={runTone[run.status]}>{runLabel[run.status]}</Pill>
              {formatDateTime(run.started_at)}
            </span>
            <RunCounts run={run} />
          </span>
        )
      },
    },
    {
      id: 'actions',
      header: 'Actions',
      enableSorting: false,
      enableHiding: false,
      cell: ({ row }) => {
        const source = row.original
        const syncing = sync.isPending && sync.variables === source.id
        return (
          <span className="flex items-center gap-1" onClick={(event) => event.stopPropagation()}>
            <Button variant="ghost" aria-label={`Sync ${source.name} now`} disabled={!source.syncable || syncing} onClick={() => syncOne(source)}>
              <RefreshCw className={syncing ? 'size-4 animate-spin' : 'size-4'} aria-hidden="true" /> Sync now
            </Button>
            <Button variant="ghost" aria-label={`${source.subscription.status === 'active' ? 'Pause' : 'Resume'} ${source.name}`} disabled={pauseResume.isPending} onClick={() => toggle(source)}>
              {source.subscription.status === 'active' ? <Pause className="size-4" aria-hidden="true" /> : <Play className="size-4" aria-hidden="true" />}
              {source.subscription.status === 'active' ? 'Pause' : 'Resume'}
            </Button>
            <Button variant="ghost" aria-label={`Run history for ${source.name}`} onClick={() => setHistoryFor(source.id)}>
              <History className="size-4" aria-hidden="true" /> History
            </Button>
          </span>
        )
      },
    },
  ]

  const historySource = sources.data?.items.find((source) => source.id === historyFor)

  return (
    <>
      <PageHeader
        title="Sources"
        description="Where jobs are discovered and how they sync."
        actions={
          <Button onClick={syncAll.run} disabled={syncAll.isPending}>
            <RefreshCw className={syncAll.isPending ? 'size-4 animate-spin' : 'size-4'} aria-hidden="true" /> Sync all
          </Button>
        }
      />
      <DataTable
        label="Sources"
        columns={columns}
        data={sources.data?.items ?? []}
        getRowId={(source) => source.id}
        isLoading={sources.isPending}
        error={sources.isError ? 'Could not load sources.' : null}
        errorDetail={sources.error?.message}
        onRetry={() => void sources.refetch()}
        empty={
          <EmptyState
            icon={Rss}
            title="No sources yet"
            description="A source is a company job board on Greenhouse, Ashby or Lever. Sources are added through the API or the company import script; none exist yet."
          />
        }
      />
      {historySource && <RunHistory source={historySource} onClose={() => setHistoryFor(null)} />}
    </>
  )
}
