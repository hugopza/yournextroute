import type { ColumnDef } from '@tanstack/react-table'
import { BriefcaseBusiness } from 'lucide-react'
import { useMemo } from 'react'
import { Link } from 'react-router'
import { useCompany, useJobs, useSources, type JobFilters } from '@/api/hooks'
import type { Schemas } from '@/api/client'
import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'
import { SearchInput } from '@/components/SearchInput'
import { Pill, type Tone } from '@/components/StatusPill'
import { Button, SelectInput } from '@/components/ui/controls'
import { DataTable } from '@/components/DataTable'
import { useUrlState } from '@/hooks/useUrlState'
import { formatDate } from '@/lib/format'
import { JobDrawer } from '@/pages/jobs/JobDrawer'
import { SeniorityHint, StateBadge } from '@/pages/jobs/badges'
import { MatchPill } from '@/pages/jobs/match'

type Job = Schemas['JobSummary']

const workplaceTone: Record<Job['workplace'], Tone> = { remote: 'positive', hybrid: 'info', onsite: 'neutral', unknown: 'neutral' }
const statusLabel: Record<Job['status'], string> = { open: 'Open', closed_evidence: 'Closed (evidence)', unknown: 'Unknown' }
const statusTone: Record<Job['status'], Tone> = { open: 'positive', closed_evidence: 'warning', unknown: 'neutral' }

const seniorityOptions: Schemas['SeniorityLevel'][] = ['intern', 'graduate', 'junior', 'entry', 'senior', 'staff', 'principal', 'lead']

type Fit = NonNullable<JobFilters['fit']>
const fitOptions: [Fit, string][] = [['recommended', 'Recommended'], ['all', 'All'], ['low', 'Low match']]

const columns: ColumnDef<Job>[] = [
  { id: 'match', header: 'Match', cell: ({ row }) => <MatchPill match={row.original.match} /> },
  {
    accessorKey: 'title',
    header: 'Title',
    cell: ({ row }) => (
      <span className="flex items-center gap-2">
        <span className="max-w-96 truncate font-medium">{row.original.title}</span>
        <StateBadge state={row.original.state} />
      </span>
    ),
  },
  { accessorKey: 'company_name', header: 'Company', cell: ({ getValue }) => getValue<string | null>() ?? '—' },
  { accessorKey: 'location_raw', header: 'Location', cell: ({ getValue }) => <span className="max-w-48 truncate">{getValue<string | null>() ?? '—'}</span> },
  {
    accessorKey: 'workplace',
    header: 'Workplace',
    cell: ({ row }) => <Pill tone={workplaceTone[row.original.workplace]}>{row.original.workplace}</Pill>,
  },
  { accessorKey: 'seniority', header: 'Seniority', cell: ({ row }) => <SeniorityHint value={row.original.seniority} /> },
  {
    accessorKey: 'posted_at',
    header: 'Posted / first seen',
    cell: ({ row }) =>
      row.original.posted_at ? formatDate(row.original.posted_at) : <span title="Posting date not given by the source">seen {formatDate(row.original.first_seen_at)}</span>,
  },
  {
    accessorKey: 'status',
    header: 'Status',
    cell: ({ row }) => <Pill tone={statusTone[row.original.status]}>{statusLabel[row.original.status]}</Pill>,
  },
]

export default function JobsPage() {
  const url = useUrlState()
  const sources = useSources()

  const state = url.get('state')
  // "Recommended for you" is the default view; the URL only stores other choices.
  const fit: Fit = url.get('fit') === 'all' || url.get('fit') === 'low' ? (url.get('fit') as Fit) : 'recommended'
  const sortParam = url.get('sort')
  const filters: JobFilters = useMemo(
    () => ({
      q: url.get('q') || undefined,
      location: url.get('location') || undefined,
      workplace: (url.get('workplace') || undefined) as JobFilters['workplace'],
      seniority: (url.get('seniority') || undefined) as JobFilters['seniority'],
      status: (url.get('status') || undefined) as JobFilters['status'],
      state: state === 'new' || state === 'saved' || state === 'dismissed' ? state : undefined,
      include_dismissed: state === 'dismissed' || state === 'all' ? true : undefined,
      source_id: url.get('source_id') || undefined,
      company_id: url.get('company_id') || undefined,
      fit,
      sort: (sortParam || (fit === 'recommended' ? 'match' : undefined)) as JobFilters['sort'],
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [url.params],
  )
  const jobs = useJobs(filters)
  const company = useCompany(filters.company_id ?? null)
  const items = useMemo(() => jobs.data?.pages.flatMap((page) => page.items) ?? [], [jobs.data])
  const filtered = Object.entries(filters).some(([key, value]) => key !== 'fit' && key !== 'sort' && value !== undefined) || sortParam !== ''
  const profileEmpty = items.length > 0 && items.every((job) => job.match?.profile_empty)
  const openId = url.get('job') || null

  const select = (key: string, label: string, options: [string, string][]) => (
    <SelectInput aria-label={label} value={url.get(key)} onChange={(event) => url.set({ [key]: event.target.value || null })} className="w-auto">
      <option value="">{label}</option>
      {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
    </SelectInput>
  )

  return (
    <>
      <PageHeader title="Jobs" description="Discovered and saved job postings." />

      <div role="group" aria-label="Job fit" className="mb-3 inline-flex rounded-md border border-border p-0.5">
        {fitOptions.map(([value, text]) => (
          <button
            key={value}
            type="button"
            aria-pressed={fit === value}
            onClick={() => url.set({ fit: value === 'recommended' ? null : value })}
            className={`h-7 rounded px-3 text-sm font-medium ${fit === value ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'}`}
          >
            {text}
          </button>
        ))}
      </div>

      {profileEmpty && (
        <p role="status" className="mb-3 text-sm text-muted-foreground">
          Your profile is empty, so jobs are not filtered yet.{' '}
          <Link to="/profile" className="text-primary hover:underline">Add skills and preferences in My Profile</Link> to get matches.
        </p>
      )}

      <form role="search" aria-label="Job filters" className="mb-3 flex flex-wrap items-center gap-2" onSubmit={(event) => event.preventDefault()}>
        <SearchInput label="Search jobs" value={url.get('q')} onCommit={(value) => url.set({ q: value || null })} className="w-56" />
        <SearchInput label="Location" value={url.get('location')} onCommit={(value) => url.set({ location: value || null })} className="w-36" />
        {select('workplace', 'Any workplace', [['remote', 'Remote'], ['hybrid', 'Hybrid'], ['onsite', 'On-site'], ['unknown', 'Unknown']])}
        {select('seniority', 'Any seniority', seniorityOptions.map((level) => [level, level]))}
        {select('status', 'Any status', [['open', 'Open'], ['closed_evidence', 'Closed (evidence)'], ['unknown', 'Unknown']])}
        {select('state', 'Hide dismissed', [['new', 'New only'], ['saved', 'Saved'], ['dismissed', 'Dismissed'], ['all', 'Show all']])}
        {select('source_id', 'Any source', (sources.data?.items ?? []).map((source) => [source.id, source.name]))}
        <SelectInput
          aria-label="Sort"
          value={filters.sort ?? 'newest'}
          onChange={(event) => url.set({ sort: event.target.value })}
          className="w-auto"
        >
          <option value="match">Sort: best match</option>
          <option value="newest">Sort: newest</option>
          <option value="oldest">Sort: oldest</option>
          <option value="posted">Sort: posted date</option>
          <option value="last_seen">Sort: last seen</option>
          <option value="title">Sort: title</option>
          <option value="company">Sort: company</option>
        </SelectInput>
        {filtered && (
          <Button variant="ghost" onClick={() => url.set({ q: null, location: null, workplace: null, seniority: null, status: null, state: null, source_id: null, company_id: null, sort: null })}>
            Clear filters
          </Button>
        )}
      </form>

      {filters.company_id && (
        <p className="mb-3 text-sm text-muted-foreground">
          Showing jobs at <strong className="text-foreground">{company.data?.name ?? 'this company'}</strong>.{' '}
          <Link to="/companies" className="text-primary hover:underline">Back to companies</Link>
        </p>
      )}

      <DataTable
        label="Jobs"
        columns={columns}
        data={items}
        getRowId={(job) => job.id}
        isLoading={jobs.isPending}
        error={jobs.isError ? 'Could not load jobs.' : null}
        errorDetail={jobs.error?.message}
        onRetry={() => void jobs.refetch()}
        onRowClick={(job) => url.set({ job: job.id })}
        empty={
          filtered ? (
            <EmptyState icon={BriefcaseBusiness} title="No jobs match these filters" description="Try removing a filter or searching for something broader." />
          ) : fit !== 'all' ? (
            <EmptyState
              icon={BriefcaseBusiness}
              title={fit === 'recommended' ? 'No recommended jobs right now' : 'No low-match jobs'}
              description="Nothing is hidden for good: every job stays available under All."
              actions={<Button variant="secondary" onClick={() => url.set({ fit: 'all' })}>Show all jobs</Button>}
            />
          ) : (
            <EmptyState
              icon={BriefcaseBusiness}
              title="No jobs yet"
              description="Jobs appear after a source is synced. Add a Greenhouse, Ashby or Lever company board on the Sources page, then choose Sync now."
              actions={<Link to="/sources" className="inline-flex h-8 items-center rounded-md bg-primary px-3 text-sm font-medium text-primary-foreground hover:opacity-90">Go to Sources</Link>}
            />
          )
        }
      />

      {jobs.hasNextPage && (
        <div className="mt-3 flex justify-center">
          <Button variant="secondary" disabled={jobs.isFetchingNextPage} onClick={() => void jobs.fetchNextPage()}>
            {jobs.isFetchingNextPage ? 'Loading…' : 'Load more'}
          </Button>
        </div>
      )}

      {openId && <JobDrawer jobId={openId} onClose={() => url.set({ job: null })} />}
    </>
  )
}
