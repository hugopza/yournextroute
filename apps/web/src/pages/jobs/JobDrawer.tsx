import { Bookmark, ClipboardPen, EyeOff, Send, Undo2 } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { useCreateApplication, useJob, useUpdateJobState } from '@/api/hooks'
import type { Schemas } from '@/api/client'
import { Drawer, ExternalLink } from '@/components/Drawer'
import { SourceBadge } from '@/components/Badges'
import { Button, Field, TextArea } from '@/components/ui/controls'
import { descriptionText, formatDate, formatDateTime, safeHref } from '@/lib/format'
import { toastError, toastSuccess } from '@/lib/toast'
import { useLogSentDialog } from '@/pages/applications/LogSentContext'
import { SeniorityHint, StateBadge } from '@/pages/jobs/badges'
import { MatchPanel } from '@/pages/jobs/match'

type Job = Schemas['JobDetail']

function Meta({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-meta text-muted-foreground">{label}</dt>
      <dd className="text-sm">{children}</dd>
    </div>
  )
}

function JobBody({ job }: { job: Job }) {
  const update = useUpdateJobState(job.id)
  const createApplication = useCreateApplication()
  const logSent = useLogSentDialog()
  const navigate = useNavigate()
  const [notes, setNotes] = useState(job.notes ?? '')
  const text = descriptionText(job)
  const applyHref = safeHref(job.apply_url) ?? safeHref(job.canonical_url)

  const setState = (state: Job['state'], message: string) =>
    update.mutate({ state }, { onSuccess: () => toastSuccess(message), onError: (error) => toastError('Could not update job', error.message) })

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        {job.state !== 'saved' && (
          <Button onClick={() => setState('saved', 'Job saved')} disabled={update.isPending}>
            <Bookmark className="size-4" aria-hidden="true" /> Save
          </Button>
        )}
        {job.state !== 'dismissed' ? (
          <Button variant="secondary" onClick={() => setState('dismissed', 'Job dismissed')} disabled={update.isPending}>
            <EyeOff className="size-4" aria-hidden="true" /> Dismiss
          </Button>
        ) : (
          <Button variant="secondary" onClick={() => setState('new', 'Job restored')} disabled={update.isPending}>
            <Undo2 className="size-4" aria-hidden="true" /> Restore
          </Button>
        )}
        {job.state === 'saved' && (
          <Button variant="ghost" onClick={() => setState('new', 'Job unsaved')} disabled={update.isPending}>Unsave</Button>
        )}
        <StateBadge state={job.state} />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Button
          variant="secondary"
          disabled={createApplication.isPending}
          onClick={() =>
            createApplication.mutate(
              { job_id: job.id, status: 'saved', idempotency_key: crypto.randomUUID() },
              {
                onSuccess: (result) =>
                  toastSuccess(result.created_application ? 'Saved to applications' : 'Already in your applications', job.company_name ?? undefined),
                onError: (error) => toastError('Could not save to applications', error.message),
              },
            )
          }
        >
          <Bookmark className="size-4" aria-hidden="true" /> Save to applications
        </Button>
        <Button
          onClick={() =>
            logSent({
              jobId: job.id,
              jobTitle: job.title,
              companyId: job.company_id ?? undefined,
              companyName: job.company_name ?? undefined,
            })
          }
        >
          <Send className="size-4" aria-hidden="true" /> Log sent
        </Button>
        <Button variant="secondary" onClick={() => navigate(`/prepare?job=${job.id}`)}>
          <ClipboardPen className="size-4" aria-hidden="true" /> Prepare application
        </Button>
      </div>

      <MatchPanel match={job.match} />

      <dl className="grid grid-cols-2 gap-3">
        <Meta label="Company">
          {job.company_id ? (
            <Link to={`/companies?company=${job.company_id}`} className="text-primary hover:underline">{job.company_name ?? 'Company'}</Link>
          ) : (
            job.company_name ?? '—'
          )}
        </Meta>
        <Meta label="Location">{job.location_raw ?? '—'}</Meta>
        <Meta label="Workplace"><span className="capitalize">{job.workplace}</span></Meta>
        <Meta label="Seniority"><SeniorityHint value={job.seniority} />{job.seniority_evidence && <span className="text-meta text-muted-foreground"> ({job.seniority_evidence})</span>}</Meta>
        <Meta label="Employment type">{job.employment_type ?? '—'}</Meta>
        <Meta label="Department">{job.department ?? '—'}</Meta>
        <Meta label="Posted">{formatDate(job.posted_at)}</Meta>
        <Meta label="First / last seen">{formatDate(job.first_seen_at)} / {formatDate(job.last_seen_at)}</Meta>
        <Meta label="Status"><span className="capitalize">{job.status.replace('_', ' ')}</span>{job.closed_at && ` (${formatDate(job.closed_at)})`}</Meta>
      </dl>

      {applyHref && (
        <p className="text-sm">
          <ExternalLink href={applyHref}>Open original posting</ExternalLink>
        </p>
      )}

      {job.sources.length > 0 && (
        <section aria-label="Sources">
          <h3 className="mb-1 text-sm font-semibold">Seen on</h3>
          <ul className="space-y-1">
            {job.sources.map((source) => (
              <li key={`${source.source_id}-${source.external_id}`} className="flex flex-wrap items-center gap-2 text-sm">
                <SourceBadge source={source.source_name} />
                <span className="text-meta text-muted-foreground">{source.source_type}, last seen {formatDateTime(source.last_seen_at)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section aria-label="Description">
        <h3 className="mb-1 text-sm font-semibold">Description</h3>
        {text ? (
          <p data-testid="job-description" className="max-h-96 overflow-y-auto whitespace-pre-wrap text-sm text-muted-foreground">{text}</p>
        ) : (
          <p className="text-sm text-muted-foreground">The source did not provide a description.</p>
        )}
      </section>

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
        <Button type="submit" variant="secondary" disabled={update.isPending || notes === (job.notes ?? '')}>Save notes</Button>
      </form>
    </>
  )
}

export function JobDrawer({ jobId, onClose }: { jobId: string; onClose: () => void }) {
  const job = useJob(jobId)
  return (
    <Drawer title={job.data?.title ?? 'Job details'} onClose={onClose}>
      {job.isPending && <p className="text-sm text-muted-foreground">Loading…</p>}
      {job.isError && <p role="alert" className="text-sm text-destructive">Could not load this job.</p>}
      {job.data && <JobBody key={`${job.data.id}-${job.data.notes ?? ''}`} job={job.data} />}
    </Drawer>
  )
}
