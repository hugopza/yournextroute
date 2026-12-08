import { ClipboardPen, Eye, EyeOff, Send } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { useCompany, useJobs, useUpdateCompanyState } from '@/api/hooks'
import type { Schemas } from '@/api/client'
import { Pill } from '@/components/StatusPill'
import { Drawer, ExternalLink } from '@/components/Drawer'
import { Button, Field, TextArea } from '@/components/ui/controls'
import { safeHref } from '@/lib/format'
import { toastError, toastSuccess } from '@/lib/toast'
import { useLogSentDialog } from '@/pages/applications/LogSentContext'
import { ContactsSection } from '@/pages/companies/ContactsSection'

type Company = Schemas['CompanyDetail']

function OpenJobs({ company }: { company: Company }) {
  const jobs = useJobs({ company_id: company.id, status: 'open', sort: 'newest' })
  const items = jobs.data?.pages[0]?.items.slice(0, 8) ?? []
  return (
    <section aria-label="Open jobs" className="space-y-1">
      <h3 className="text-sm font-semibold">Open jobs ({company.open_jobs_count})</h3>
      {jobs.isPending ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : items.length === 0 ? (
        <p className="text-sm text-muted-foreground">No open jobs are known for this company.</p>
      ) : (
        <ul className="space-y-1">
          {items.map((job) => (
            <li key={job.id} className="text-sm">
              <Link to={`/jobs?company_id=${company.id}&job=${job.id}`} className="text-primary hover:underline">{job.title}</Link>
              {job.location_raw && <span className="text-muted-foreground"> · {job.location_raw}</span>}
            </li>
          ))}
        </ul>
      )}
      {company.open_jobs_count > 0 && (
        <Link to={`/jobs?company_id=${company.id}`} className="inline-block text-sm text-primary hover:underline">
          View all jobs at {company.name}
        </Link>
      )}
    </section>
  )
}

function CompanyBody({ company }: { company: Company }) {
  const update = useUpdateCompanyState(company.id)
  const logSent = useLogSentDialog()
  const navigate = useNavigate()
  const [notes, setNotes] = useState(company.notes ?? '')
  const links = [
    ['Website', safeHref(company.website)],
    ['Careers page', safeHref(company.careers_url)],
    ['LinkedIn', safeHref(company.linkedin_company_url)],
  ] as const

  const toggleWatch = () =>
    update.mutate(
      { watching: !company.watching },
      {
        onSuccess: () => toastSuccess(company.watching ? 'Stopped watching' : 'Watching company'),
        onError: (error) => toastError('Could not update company', error.message),
      },
    )

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant={company.watching ? 'secondary' : 'primary'} onClick={toggleWatch} disabled={update.isPending}>
          {company.watching ? <EyeOff className="size-4" aria-hidden="true" /> : <Eye className="size-4" aria-hidden="true" />}
          {company.watching ? 'Stop watching' : 'Watch'}
        </Button>
        <Button variant="secondary" onClick={() => logSent({ companyId: company.id, companyName: company.name })}>
          <Send className="size-4" aria-hidden="true" /> Log spontaneous application
        </Button>
        <Button variant="secondary" onClick={() => navigate(`/prepare?company=${company.id}`)}>
          <ClipboardPen className="size-4" aria-hidden="true" /> Prepare spontaneous application
        </Button>
        {company.is_startup && <Pill tone="ai">Startup</Pill>}
        {company.stage && <Pill tone="neutral">{company.stage}</Pill>}
        {company.ats_type && <Pill tone="neutral" title={company.ats_verified ? 'ATS verified' : 'ATS not verified'}>{company.ats_type}{company.ats_verified ? '' : ' (unverified)'}</Pill>}
      </div>

      <p className="text-sm text-muted-foreground">
        {[company.sector, [company.city, company.country].filter(Boolean).join(', '), company.size_hint, company.founded_year && `founded ${company.founded_year}`]
          .filter(Boolean)
          .join(' · ') || 'No details recorded yet.'}
      </p>

      {company.description && <p className="whitespace-pre-wrap text-sm">{company.description}</p>}

      {company.fit_reason && (
        <section aria-label="Why relevant" className="rounded-md bg-tone-info p-3 text-sm text-tone-info-foreground">
          <h3 className="mb-0.5 text-sm font-semibold">Why relevant</h3>
          <p className="whitespace-pre-wrap">{company.fit_reason}</p>
        </section>
      )}

      {company.tech_tags.length > 0 && (
        <ul aria-label="Tech" className="flex flex-wrap gap-1.5">
          {company.tech_tags.map((tag) => <li key={tag}><Pill tone="neutral">{tag}</Pill></li>)}
        </ul>
      )}

      <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        {links.map(([label, href]) => href && <ExternalLink key={label} href={href}>{label}</ExternalLink>)}
        {links.every(([, href]) => !href) && <span className="text-muted-foreground">No links recorded.</span>}
      </p>

      <OpenJobs company={company} />

      <ContactsSection companyId={company.id} contacts={company.contacts} />

      <form
        className="space-y-2"
        onSubmit={(event) => {
          event.preventDefault()
          update.mutate(
            { notes: notes.trim() || null },
            { onSuccess: () => toastSuccess('Notes saved'), onError: (error) => toastError('Could not save notes', error.message) },
          )
        }}
      >
        <Field label="Notes" hint="Private to you.">
          {(a11y) => <TextArea {...a11y} value={notes} onChange={(event) => setNotes(event.target.value)} maxLength={10000} />}
        </Field>
        <Button type="submit" variant="secondary" disabled={update.isPending || notes === (company.notes ?? '')}>Save notes</Button>
      </form>
    </>
  )
}

export function CompanyDrawer({ companyId, onClose }: { companyId: string; onClose: () => void }) {
  const company = useCompany(companyId)
  return (
    <Drawer title={company.data?.name ?? 'Company details'} onClose={onClose}>
      {company.isPending && <p className="text-sm text-muted-foreground">Loading…</p>}
      {company.isError && <p role="alert" className="text-sm text-destructive">Could not load this company.</p>}
      {company.data && <CompanyBody key={company.data.id} company={company.data} />}
    </Drawer>
  )
}
