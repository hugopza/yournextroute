import { Check, Download, Sparkles, X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import {
  useAddPatch,
  useCreateTailoring,
  useDecidePatch,
  useDiscardTailoring,
  useExports,
  useMaterialise,
  useResumes,
  useResumeVersion,
  useTailoring,
  useTailorings,
  useVersionDiff,
} from '@/api/hooks'
import type { Schemas } from '@/api/client'
import { Pill } from '@/components/StatusPill'
import { Button, Field, SelectInput, TextArea } from '@/components/ui/controls'
import { toastError, toastSuccess } from '@/lib/toast'
import { KindBadge, LockedBadge } from '@/pages/cv/versions'
import { useDownloadVersion, versionName } from '@/pages/cv/versionUtils'
import { DiffView } from '@/pages/prepare/DiffView'

type Patch = Schemas['Patch']
export type ChosenCv = { versionId: string; label: string }

function patchSummary(patch: Patch): string {
  const target = patch.section === 'highlights' ? 'bullet' : patch.section
  if (patch.op === 'rewrite') return `Rewrite ${target}`
  if (patch.op === 'hide') return `Hide ${target} item`
  if (patch.op === 'show') return `Show ${target} item`
  return `Reorder ${patch.section}`
}

const statusTone = { pending: 'neutral', accepted: 'positive', rejected: 'neutral' } as const

function PatchCard({ tailoringId, patch, disabled }: { tailoringId: string; patch: Patch; disabled: boolean }) {
  const decide = useDecidePatch(tailoringId)
  const addPatch = useAddPatch(tailoringId)
  const [rewriting, setRewriting] = useState(false)
  const [text, setText] = useState(patch.new_text ?? patch.before_text ?? '')
  const [rewriteError, setRewriteError] = useState<string | null>(null)
  const summary = patchSummary(patch)
  const blocked = !patch.validation.ok
  const noteId = `patch-note-${patch.id}`
  const canRewrite = patch.op === 'rewrite' && patch.target_id && patch.field

  const choose = (decision: 'accepted' | 'rejected' | 'pending') =>
    decide.mutate({ patchId: patch.id, decision }, { onError: (error) => toastError('Could not save your choice', error.message) })

  const submitRewrite = () => {
    setRewriteError(null)
    addPatch.mutate(
      {
        op: 'rewrite',
        section: patch.section,
        parent_id: patch.parent_id,
        target_id: patch.target_id,
        field: patch.field,
        new_text: text,
        reason: 'Rewritten by me',
      },
      {
        onSuccess: () => setRewriting(false),
        onError: (error) => setRewriteError(error.message),
      },
    )
  }

  return (
    <li data-testid="patch" className="space-y-2 rounded-md border border-border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="text-sm font-semibold">{summary}</h4>
        <Pill tone={blocked ? 'negative' : statusTone[patch.status ?? 'pending']}>
          {blocked ? 'Blocked' : (patch.status ?? 'pending')}
        </Pill>
        {patch.origin === 'user' && <Pill tone="info">Written by you</Pill>}
      </div>
      <p className="text-sm text-muted-foreground">{patch.reason}</p>

      {patch.op === 'rewrite' && (
        <div className="grid gap-2 sm:grid-cols-2">
          <div>
            <p className="text-meta font-medium text-muted-foreground">Original</p>
            <p className="whitespace-pre-wrap text-sm">{patch.before_text || 'empty'}</p>
          </div>
          <div>
            <p className="text-meta font-medium text-muted-foreground">Tailored</p>
            <p className="whitespace-pre-wrap text-sm">{patch.new_text}</p>
          </div>
        </div>
      )}
      {patch.matched_keywords.length > 0 && (
        <p className="text-meta text-muted-foreground">Matches the posting on: {patch.matched_keywords.join(', ')}</p>
      )}

      {blocked && (
        <div id={noteId} role="note" className="rounded-md bg-tone-negative px-2 py-1 text-sm text-tone-negative-foreground">
          <p className="font-medium">Blocked: this change cannot be accepted.</p>
          <ul className="list-disc pl-5">
            {patch.validation.issues.map((issue) => <li key={issue}>{issue}</li>)}
          </ul>
          <p className="text-meta">Claims must come from facts in your profile. Confirm the fact in My Profile, or reject this change.</p>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <Button
          variant={patch.status === 'accepted' ? 'primary' : 'secondary'}
          aria-label={`Accept change: ${summary}`}
          aria-pressed={patch.status === 'accepted'}
          aria-describedby={blocked ? noteId : undefined}
          disabled={disabled || blocked || decide.isPending}
          onClick={() => choose(patch.status === 'accepted' ? 'pending' : 'accepted')}
        >
          <Check className="size-4" aria-hidden="true" /> Accept
        </Button>
        <Button
          variant={patch.status === 'rejected' ? 'primary' : 'secondary'}
          aria-label={`Reject change: ${summary}`}
          aria-pressed={patch.status === 'rejected'}
          disabled={disabled || decide.isPending}
          onClick={() => choose(patch.status === 'rejected' ? 'pending' : 'rejected')}
        >
          <X className="size-4" aria-hidden="true" /> Reject
        </Button>
        {canRewrite && (
          <Button variant="ghost" disabled={disabled} aria-expanded={rewriting} onClick={() => setRewriting((v) => !v)}>
            Write it myself
          </Button>
        )}
      </div>

      {rewriting && (
        <div className="space-y-2">
          <Field label="Your wording" error={rewriteError ?? undefined} hint="Checked against your confirmed facts before it can be accepted.">
            {(a11y) => <TextArea {...a11y} value={text} maxLength={5000} onChange={(event) => setText(event.target.value)} />}
          </Field>
          <Button disabled={addPatch.isPending || text.trim() === ''} onClick={submitRewrite}>Check and add</Button>
        </div>
      )}
    </li>
  )
}

function ResultPanel({ versionId, baseId, resumeName, chosen, onChoose }: { versionId: string; baseId: string; resumeName: string; chosen: ChosenCv | null; onChoose: (cv: ChosenCv) => void }) {
  const version = useResumeVersion(versionId)
  const diff = useVersionDiff(versionId, baseId)
  const exports = useExports(versionId)
  const downloader = useDownloadVersion()
  const pdf = exports.data?.find((out) => out.format === 'pdf')
  const label = version.data ? versionName(resumeName, version.data) : 'Tailored CV'

  return (
    <section aria-label="Tailored version" className="space-y-3 rounded-md border border-border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="text-sm font-semibold">Tailored version created</h4>
        <span className="text-sm">{label}</span>
        {version.data && <KindBadge kind={version.data.kind} />}
        <LockedBadge lockedAt={version.data?.locked_at ?? null} />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="secondary" disabled={downloader.isPending} onClick={() => downloader.download(versionId, 'pdf')}>
          <Download className="size-4" aria-hidden="true" /> Download PDF
        </Button>
        {pdf && (
          <a href={pdf.file.download_url} target="_blank" rel="noopener noreferrer" className="text-sm text-primary hover:underline">
            Preview PDF
          </a>
        )}
        <label className="ml-auto inline-flex items-center gap-1.5 text-sm">
          <input
            type="radio"
            name="cv-choice"
            className="size-4 accent-primary"
            checked={chosen?.versionId === versionId}
            onChange={() => onChoose({ versionId, label })}
          />
          Use this tailored CV
        </label>
      </div>
      {diff.data && <DiffView diff={diff.data} />}
    </section>
  )
}

export function CvStep({
  jobId,
  companyId,
  chosen,
  onChoose,
  onNext,
}: {
  jobId: string | null
  companyId: string | null
  chosen: ChosenCv | null
  onChoose: (cv: ChosenCv) => void
  onNext: () => void
}) {
  const resumes = useResumes()
  const [resumeId, setResumeId] = useState<string | null>(null)
  const resume = resumes.data?.find((r) => r.id === resumeId) ?? resumes.data?.find((r) => r.is_base) ?? resumes.data?.[0]
  const base = resume?.latest_version ?? null
  const baseLabel = resume && base ? versionName(resume.name, base) : ''

  const tailorings = useTailorings(base?.id ?? null)
  const existing = tailorings.data?.find((t) => t.status === 'open' && (jobId ? t.job_id === jobId : !t.job_id && t.company_id === companyId))
  const [tailoringId, setTailoringId] = useState<string | null>(null)
  const activeId = tailoringId ?? existing?.id ?? null
  const tailoring = useTailoring(activeId)
  const create = useCreateTailoring()
  const materialise = useMaterialise(activeId ?? '')
  const discard = useDiscardTailoring(activeId ?? '')
  const ai = tailoring.data?.ai_used

  if (resumes.isPending) return <p className="text-sm text-muted-foreground">Loading your CVs…</p>
  if (resumes.isError) return <p role="alert" className="text-sm text-destructive">Could not load your CVs.</p>
  if (!resume || !base) {
    return (
      <div className="space-y-2 rounded-md border border-dashed border-border-strong p-4 text-sm">
        <p className="font-medium">You have no CV yet.</p>
        <p className="text-muted-foreground">Import your CV first so changes can be suggested from your own text.</p>
        <Link to="/profile?tab=cv" className="text-primary hover:underline">Import a CV in My Profile</Link>
      </div>
    )
  }

  const t = tailoring.data
  const accepted = t?.patches.filter((p) => p.status === 'accepted').length ?? 0
  const open = t?.status === 'open'

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Base CV" className="min-w-56">
          {(a11y) => (
            <SelectInput {...a11y} value={resume.id} onChange={(event) => { setResumeId(event.target.value); setTailoringId(null) }}>
              {resumes.data.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.latest_version ? versionName(r.name, r.latest_version) : r.name}
                </option>
              ))}
            </SelectInput>
          )}
        </Field>
        <Button
          disabled={create.isPending || (t?.status === 'open')}
          onClick={() =>
            create.mutate(
              { base_version_id: base.id, ...(jobId ? { job_id: jobId } : companyId ? { company_id: companyId } : {}) },
              {
                onSuccess: (created) => setTailoringId(created.id),
                onError: (error) => toastError('Could not suggest changes', error.message),
              },
            )
          }
        >
          <Sparkles className="size-4" aria-hidden="true" /> {create.isPending ? 'Looking…' : 'Suggest tailoring'}
        </Button>
        <label className="inline-flex items-center gap-1.5 pb-1.5 text-sm">
          <input
            type="radio"
            name="cv-choice"
            className="size-4 accent-primary"
            checked={chosen?.versionId === base.id}
            onChange={() => onChoose({ versionId: base.id, label: baseLabel })}
          />
          Use {baseLabel} as it is
        </label>
      </div>

      {t && (
        <section aria-label="Suggested changes" className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold">Suggested changes ({t.patches.length})</h3>
            <Pill tone={ai ? 'ai' : 'neutral'}>{ai ? 'AI-assisted' : 'Deterministic'}</Pill>
            <span className="text-meta text-muted-foreground">{accepted} accepted</span>
          </div>
          {t.keywords.length > 0 && (
            <ul aria-label="Keywords from the posting" className="flex flex-wrap gap-1.5">
              {t.keywords.map((k) => (
                <li key={k.skill}><Pill tone="neutral">{k.skill}{k.count > 1 ? ` ×${k.count}` : ''}</Pill></li>
              ))}
            </ul>
          )}
          {t.patches.length === 0 && <p className="text-sm text-muted-foreground">Nothing to change: your CV already covers what this posting asks for.</p>}
          <ul className="space-y-2">
            {t.patches.map((patch) => <PatchCard key={patch.id} tailoringId={t.id} patch={patch} disabled={!open} />)}
          </ul>
          {open && (
            <div className="flex flex-wrap gap-2">
              <Button
                disabled={materialise.isPending || accepted === 0}
                onClick={() =>
                  materialise.mutate(undefined, {
                    onSuccess: (version) => {
                      toastSuccess('Tailored version created')
                      onChoose({ versionId: version.id, label: versionName(resume.name, version) })
                    },
                    onError: (error) => toastError('Could not create the version', error.message),
                  })
                }
              >
                Create tailored version
              </Button>
              <Button variant="ghost" disabled={discard.isPending} onClick={() => discard.mutate(undefined, { onSuccess: () => setTailoringId(null) })}>
                Discard suggestions
              </Button>
              {accepted === 0 && <span className="self-center text-meta text-muted-foreground">Accept at least one change to continue.</span>}
            </div>
          )}
          {t.status === 'materialised' && t.result_version_id && (
            <ResultPanel versionId={t.result_version_id} baseId={base.id} resumeName={resume.name} chosen={chosen} onChoose={onChoose} />
          )}
        </section>
      )}

      <div className="flex justify-end">
        <Button onClick={onNext}>Continue to messages</Button>
      </div>
    </div>
  )
}
