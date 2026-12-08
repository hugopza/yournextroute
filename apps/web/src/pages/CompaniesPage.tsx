import type { ColumnDef } from '@tanstack/react-table'
import { Building2, Rocket } from 'lucide-react'
import { useMemo } from 'react'
import { useCompanies, type CompanyFilters } from '@/api/hooks'
import type { Schemas } from '@/api/client'
import { DataTable } from '@/components/DataTable'
import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'
import { SearchInput } from '@/components/SearchInput'
import { Pill } from '@/components/StatusPill'
import { Button, SelectInput } from '@/components/ui/controls'
import { useUrlState } from '@/hooks/useUrlState'
import { CompanyDrawer } from '@/pages/companies/CompanyDrawer'

type Company = Schemas['CompanyOut']

const columns: ColumnDef<Company>[] = [
  {
    accessorKey: 'name',
    header: 'Name',
    cell: ({ row }) => <span className="font-medium">{row.original.name}</span>,
  },
  { accessorKey: 'sector', header: 'Sector', cell: ({ getValue }) => getValue<string | null>() ?? '—' },
  { accessorKey: 'city', header: 'City', cell: ({ getValue }) => getValue<string | null>() ?? '—' },
  { accessorKey: 'open_jobs_count', header: 'Open roles' },
  {
    accessorKey: 'ats_type',
    header: 'ATS / source',
    cell: ({ row }) => (row.original.ats_type ? <Pill tone="neutral">{row.original.ats_type}</Pill> : <span className="text-muted-foreground">—</span>),
  },
  {
    accessorKey: 'watching',
    header: 'Watching',
    cell: ({ row }) => (row.original.watching ? <Pill tone="info">Watching</Pill> : <span className="text-muted-foreground">—</span>),
  },
]

type CompaniesPageProps = { startups?: boolean }

/** Companies list; the Startups page is the same view pinned to is_startup=true. */
export default function CompaniesPage({ startups = false }: CompaniesPageProps) {
  const url = useUrlState()
  const title = startups ? 'Startups' : 'Companies'

  const filters: CompanyFilters = useMemo(
    () => ({
      q: url.get('q') || undefined,
      city: url.get('city') || undefined,
      sector: url.get('sector') || undefined,
      has_open_roles: url.get('open') === '1' ? true : undefined,
      watching: url.get('watching') === '1' ? true : undefined,
      is_startup: startups ? true : undefined,
      sort: (url.get('sort') || undefined) as CompanyFilters['sort'],
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [url.params, startups],
  )
  const companies = useCompanies(filters)
  const items = useMemo(() => companies.data?.pages.flatMap((page) => page.items) ?? [], [companies.data])
  const userFiltered = Object.entries(filters).some(([key, value]) => key !== 'is_startup' && value !== undefined)
  const openId = url.get('company') || null
  const Icon = startups ? Rocket : Building2

  return (
    <>
      <PageHeader
        title={title}
        description={
          startups
            ? 'Irish startups with a short profile and contacts. Hiring or not, reaching out early can pay off.'
            : 'Companies you track or want to contact.'
        }
      />

      <form role="search" aria-label={`${title} filters`} className="mb-3 flex flex-wrap items-center gap-2" onSubmit={(event) => event.preventDefault()}>
        <SearchInput label={`Search ${title.toLowerCase()}`} value={url.get('q')} onCommit={(value) => url.set({ q: value || null })} className="w-56" />
        <SearchInput label="City" value={url.get('city')} onCommit={(value) => url.set({ city: value || null })} className="w-32" />
        <SearchInput label="Sector" value={url.get('sector')} onCommit={(value) => url.set({ sector: value || null })} className="w-36" />
        <label className="inline-flex items-center gap-1.5 text-sm">
          <input type="checkbox" className="size-4 accent-primary" checked={url.get('open') === '1'} onChange={(event) => url.set({ open: event.target.checked ? '1' : null })} />
          Has open roles
        </label>
        <label className="inline-flex items-center gap-1.5 text-sm">
          <input type="checkbox" className="size-4 accent-primary" checked={url.get('watching') === '1'} onChange={(event) => url.set({ watching: event.target.checked ? '1' : null })} />
          Watching
        </label>
        <SelectInput aria-label="Sort" value={url.get('sort') || 'name'} onChange={(event) => url.set({ sort: event.target.value === 'name' ? null : event.target.value })} className="w-auto">
          <option value="name">Sort: name</option>
          <option value="open_jobs">Sort: open roles</option>
          <option value="recent">Sort: recently updated</option>
        </SelectInput>
        {userFiltered && (
          <Button variant="ghost" onClick={() => url.set({ q: null, city: null, sector: null, open: null, watching: null, sort: null })}>Clear filters</Button>
        )}
      </form>

      <DataTable
        label={title}
        columns={columns}
        data={items}
        getRowId={(company) => company.id}
        isLoading={companies.isPending}
        error={companies.isError ? `Could not load ${title.toLowerCase()}.` : null}
        errorDetail={companies.error?.message}
        onRetry={() => void companies.refetch()}
        onRowClick={(company) => url.set({ company: company.id })}
        empty={
          userFiltered ? (
            <EmptyState icon={Icon} title={`No ${title.toLowerCase()} match these filters`} description="Try removing a filter or searching for something broader." />
          ) : (
            <EmptyState
              icon={Icon}
              title={`No ${title.toLowerCase()} yet`}
              description={
                startups
                  ? 'Startups appear once companies flagged as startups are added or imported. Their contacts stay private to you.'
                  : 'Companies appear when you add a source or import a company list. Their contacts stay private to you.'
              }
            />
          )
        }
      />

      {companies.hasNextPage && (
        <div className="mt-3 flex justify-center">
          <Button variant="secondary" disabled={companies.isFetchingNextPage} onClick={() => void companies.fetchNextPage()}>
            {companies.isFetchingNextPage ? 'Loading…' : 'Load more'}
          </Button>
        </div>
      )}

      {openId && <CompanyDrawer companyId={openId} onClose={() => url.set({ company: null })} />}
    </>
  )
}
