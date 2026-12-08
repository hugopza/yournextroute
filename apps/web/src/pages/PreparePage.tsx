import { Send } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useAiStatus, useCompany, useJob } from '@/api/hooks'
import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/controls'
import { useLogSentDialog } from '@/pages/applications/LogSentContext'
import { MatchPanel } from '@/pages/jobs/match'
import { CvStep, type ChosenCv } from '@/pages/prepare/CvStep'
import { MessagesStep } from '@/pages/prepare/MessagesStep'

const steps = [
  { id: 'match', label: 'Match' },
  { id: 'cv', label: 'CV' },
  { id: 'messages', label: 'Messages' },
] as const
type StepId = (typeof steps)[number]['id']

function Stepper({ step, onChange }: { step: StepId; onChange: (step: StepId) => void }) {
  return (
    <nav aria-label="Preparation steps">
      <ol className="flex flex-wrap gap-2">
        {steps.map((s, index) => (
          <li key={s.id}>
            <button
              type="button"
              aria-current={step === s.id ? 'step' : undefined}
              onClick={() => onChange(s.id)}
              className={`inline-flex items-center gap-2 rounded-md border px-3 py-1.5 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${step === s.id ? 'border-primary bg-surface-hover font-medium' : 'border-border text-muted-foreground hover:text-foreground'}`}
            >
              <span className="grid size-5 place-items-center rounded-full border border-current text-meta">{index + 1}</span>
              {s.label}
            </button>
          </li>
        ))}
      </ol>
    </nav>
  )
}

/** Match, CV, Messages workspace for one job (or a spontaneous application to a company). */
export default function PreparePage() {
  const [params, setParams] = useSearchParams()
  const jobId = params.get('job')
  const job = useJob(jobId)
  const companyId = job.data?.company_id ?? params.get('company')
  const company = useCompany(companyId)
  const ai = useAiStatus()
  const logSent = useLogSentDialog()
  const [cv, setCv] = useState<ChosenCv | null>(null)
  const requested = params.get('step')
  const step: StepId = steps.some((s) => s.id === requested) ? (requested as StepId) : jobId ? 'match' : 'cv'
  const goTo = (next: StepId) =>
    setParams(
      (current) => {
        const copy = new URLSearchParams(current)
        copy.set('step', next)
        return copy
      },
      { replace: true },
    )

  if (!jobId && !companyId) {
    return (
      <>
        <PageHeader title="Prepare application" />
        <EmptyState title="Nothing to prepare yet" description="Open a job or a company and choose Prepare application." />
      </>
    )
  }

  const companyName = company.data?.name ?? job.data?.company_name ?? 'this company'
  const title = jobId ? `Prepare: ${job.data?.title ?? 'job'} at ${companyName}` : `Spontaneous application to ${companyName}`

  return (
    <div className="mx-auto flex min-h-full max-w-4xl flex-col gap-4">
      <PageHeader title={title} description="Review everything. Nothing is sent from here and no fact is added to your CV without you." />

      {ai.data && !ai.data.enabled && (
        <p role="status" className="rounded-md bg-tone-info px-3 py-2 text-sm text-tone-info-foreground">
          AI suggestions off — deterministic suggestions only.
        </p>
      )}
      {ai.data?.enabled && (
        <p role="status" className="rounded-md bg-tone-ai px-3 py-2 text-sm text-tone-ai-foreground">
          AI assistance is on ({ai.data.provider}). Every change still needs your approval.
        </p>
      )}

      <Stepper step={step} onChange={goTo} />

      <div className="flex-1 space-y-4">
        {step === 'match' && (
          <section aria-label="Match" className="space-y-3">
            {jobId ? (
              <>
                {job.isPending && <p className="text-sm text-muted-foreground">Loading…</p>}
                {job.isError && <p role="alert" className="text-sm text-destructive">Could not load this job.</p>}
                {job.data && !job.data.match && <p className="text-sm text-muted-foreground">This job has not been scored yet.</p>}
                {job.data && <MatchPanel match={job.data.match} />}
              </>
            ) : (
              <p className="text-sm text-muted-foreground">
                A spontaneous application has no job to match. {company.data?.fit_reason ?? 'Use the next step to choose your CV.'}
              </p>
            )}
            <div className="flex justify-end"><Button onClick={() => goTo('cv')}>Continue to CV</Button></div>
          </section>
        )}
        {step === 'cv' && (
          <section aria-label="CV" className="space-y-3">
            <CvStep jobId={jobId} companyId={companyId} chosen={cv} onChoose={setCv} onNext={() => goTo('messages')} />
          </section>
        )}
        {step === 'messages' && (
          <section aria-label="Messages" className="space-y-3">
            <MessagesStep jobId={jobId} companyId={companyId} cv={cv} />
          </section>
        )}
      </div>

      <footer className="sticky bottom-0 -mx-4 flex flex-wrap items-center gap-3 border-t border-border bg-background px-4 py-3 sm:-mx-6 sm:px-6">
        <span className="text-sm text-muted-foreground" data-testid="chosen-cv">
          {cv ? `CV: ${cv.label}` : 'No CV chosen yet'}
        </span>
        <Link to={jobId ? `/jobs?job=${jobId}` : `/companies?company=${companyId}`} className="text-sm text-primary hover:underline">Back to details</Link>
        <Button
          className="ml-auto"
          onClick={() =>
            logSent({
              ...(jobId ? { jobId, ...(job.data ? { jobTitle: job.data.title } : {}) } : {}),
              ...(companyId ? { companyId, companyName } : {}),
              contactIds: [],
              ...(cv ? { cvLabel: cv.label, resumeVersionId: cv.versionId } : {}),
            })
          }
        >
          <Send className="size-4" aria-hidden="true" /> Log sent
        </Button>
      </footer>
    </div>
  )
}
