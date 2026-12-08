import { Download, FileUp, History, Pencil, RotateCcw } from 'lucide-react'
import { useId, useRef, useState } from 'react'
import {
  useConfirmImport,
  useEditVersion,
  useImportResume,
  useResume,
  useResumes,
  useResumeVersion,
  useRestoreVersion,
} from '@/api/hooks'
import type { Schemas } from '@/api/client'
import { Modal } from '@/components/Modal'
import { Button, Field, TextArea, TextInput } from '@/components/ui/controls'
import { formatDate, formatDateTime } from '@/lib/format'
import { toastError, toastSuccess } from '@/lib/toast'
import { cleanContent, type CvContent } from '@/pages/cv/content'
import { ContentEditor } from '@/pages/cv/ContentEditor'
import { KindBadge, LockedBadge } from '@/pages/cv/versions'
import { useDownloadVersion, versionName } from '@/pages/cv/versionUtils'

const MAX_CV_BYTES = 5 * 1024 * 1024
const ACCEPT = '.pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document'

function validateFile(file: File): string | null {
  if (!/\.(pdf|docx)$/i.test(file.name)) return 'Only PDF or DOCX files are accepted.'
  if (file.size > MAX_CV_BYTES) return 'This file is larger than 5 MB.'
  if (file.size === 0) return 'This file is empty.'
  return null
}

function UploadBox({ onFile, pending }: { onFile: (file: File) => void; pending: boolean }) {
  const input = useRef<HTMLInputElement>(null)
  const hintId = useId()
  const [over, setOver] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const take = (file: File | undefined) => {
    if (!file) return
    const problem = validateFile(file)
    setError(problem)
    if (!problem) onFile(file)
  }

  return (
    <div
      data-testid="cv-dropzone"
      onDragOver={(event) => {
        event.preventDefault()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => {
        event.preventDefault()
        setOver(false)
        take(event.dataTransfer.files[0])
      }}
      className={`space-y-2 rounded-lg border-2 border-dashed p-6 text-center ${over ? 'border-primary bg-surface-hover' : 'border-border-strong'}`}
    >
      <FileUp className="mx-auto size-6 text-muted-foreground" aria-hidden="true" />
      <p className="text-sm">Drag and drop your CV here, or</p>
      <input
        ref={input}
        type="file"
        accept={ACCEPT}
        aria-label="CV file"
        aria-describedby={hintId}
        className="sr-only"
        onChange={(event) => {
          take(event.target.files?.[0])
          event.target.value = ''
        }}
      />
      <Button variant="secondary" disabled={pending} onClick={() => input.current?.click()}>
        {pending ? 'Reading your CV…' : 'Choose a file'}
      </Button>
      <p id={hintId} className="text-meta text-muted-foreground">PDF or DOCX, up to 5 MB. Your original file is stored untouched.</p>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    </div>
  )
}

function ImportReview({ draft, onDone }: { draft: Schemas['ImportDraft']; onDone: () => void }) {
  const confirm = useConfirmImport()
  const [name, setName] = useState(() => draft.source_file.original_name.replace(/\.(pdf|docx)$/i, '') || 'My CV')
  const [content, setContent] = useState<CvContent>(draft.draft)
  const [applyToProfile, setApplyToProfile] = useState(false)

  const submit = () =>
    confirm.mutate(
      {
        source_file_id: draft.source_file.id,
        name: name.trim(),
        content: cleanContent(content),
        apply_to_profile: applyToProfile,
        ...(applyToProfile ? { profile_facts: draft.suggested_profile } : {}),
      },
      {
        onSuccess: (result) => {
          toastSuccess('CV saved', applyToProfile && result.profile_version_id ? 'Your profile was updated too.' : undefined)
          result.profile_warnings.forEach((warning) => toastError('Profile note', String(warning)))
          onDone()
        },
        onError: (error) => toastError('Could not save your CV', error.message),
      },
    )

  return (
    <section aria-label="Review imported CV" className="space-y-4 rounded-lg border border-border p-4">
      <div>
        <h3 className="text-base font-semibold">Review what we found</h3>
        <p className="text-sm text-muted-foreground">{draft.notice}</p>
      </div>

      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-meta text-muted-foreground" aria-label="Import summary">
        <li>{draft.stats.work} work</li>
        <li>{draft.stats.education} education</li>
        <li>{draft.stats.projects} projects</li>
        <li>{draft.stats.skills} skills</li>
        <li>{draft.stats.languages} languages</li>
      </ul>

      {(draft.warnings.length > 0 || draft.unparsed_sections.length > 0) && (
        <div role="note" className="rounded-md bg-tone-warning px-3 py-2 text-sm text-tone-warning-foreground">
          {draft.warnings.map((warning) => <p key={String(warning)}>{String(warning)}</p>)}
          {draft.unparsed_sections.length > 0 && (
            <p>Not understood, please add by hand if needed: {draft.unparsed_sections.map((s) => String(s)).join(', ')}.</p>
          )}
        </div>
      )}

      <Field label="CV name">
        {(a11y) => <TextInput {...a11y} value={name} maxLength={200} onChange={(event) => setName(event.target.value)} />}
      </Field>

      <ContentEditor content={content} onChange={setContent} />

      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={applyToProfile} onChange={(event) => setApplyToProfile(event.target.checked)} />
        <span>
          Also update my profile with these facts
          <span className="block text-meta text-muted-foreground">Off by default. Imported facts stay unconfirmed until you confirm them in My Profile.</span>
        </span>
      </label>

      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onDone} disabled={confirm.isPending}>Cancel</Button>
        <Button onClick={submit} disabled={confirm.isPending || name.trim() === ''}>
          {confirm.isPending ? 'Saving…' : 'Confirm and save as original'}
        </Button>
      </div>
    </section>
  )
}

function VersionViewer({ versionId, resumeName, onClose }: { versionId: string; resumeName: string; onClose: () => void }) {
  const version = useResumeVersion(versionId)
  const edit = useEditVersion(versionId)
  const [draft, setDraft] = useState<CvContent | null>(null)
  const [note, setNote] = useState('')
  const data = version.data
  const locked = data?.locked_at != null
  const title = data ? `${versionName(resumeName, data)}` : 'CV version'

  return (
    <Modal title={title} onClose={onClose}>
      <div className="max-h-[70vh] space-y-3 overflow-y-auto pr-1">
        {version.isPending && <p className="text-sm text-muted-foreground">Loading…</p>}
        {version.isError && <p role="alert" className="text-sm text-destructive">Could not load this version.</p>}
        {data && (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <KindBadge kind={data.kind} />
              <LockedBadge lockedAt={data.locked_at} />
              <span className="text-meta text-muted-foreground">{formatDateTime(data.created_at)}</span>
              <Button
                variant="secondary"
                className="ml-auto"
                disabled={locked || draft !== null}
                title={locked ? 'This version was sent and is locked.' : undefined}
                onClick={() => setDraft(data.content)}
              >
                <Pencil className="size-4" aria-hidden="true" /> Edit
              </Button>
            </div>
            {locked && <p className="text-meta text-muted-foreground">This version was sent, so it cannot be edited. Restore it to work on a copy.</p>}
            <ContentEditor content={draft ?? data.content} readOnly={draft === null} onChange={setDraft} />
            {draft && (
              <div className="space-y-2">
                <Field label="Note (optional)">
                  {(a11y) => <TextArea {...a11y} className="min-h-14" value={note} maxLength={500} onChange={(event) => setNote(event.target.value)} />}
                </Field>
                <div className="flex justify-end gap-2">
                  <Button variant="ghost" onClick={() => setDraft(null)}>Cancel</Button>
                  <Button
                    disabled={edit.isPending}
                    onClick={() =>
                      edit.mutate(
                        { content: cleanContent(draft), note: note.trim() || null },
                        {
                          onSuccess: () => {
                            toastSuccess('Saved as a new version')
                            onClose()
                          },
                          onError: (error) => toastError('Could not save', error.message),
                        },
                      )
                    }
                  >
                    Save as new version
                  </Button>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </Modal>
  )
}

function ResumeCard({ id, name }: { id: string; name: string }) {
  const resume = useResume(id)
  const restore = useRestoreVersion()
  const downloader = useDownloadVersion()
  const [viewing, setViewing] = useState<string | null>(null)
  const versions = [...(resume.data?.versions ?? [])].sort((a, b) => b.version_no - a.version_no)

  return (
    <li className="space-y-2 rounded-md border border-border p-3">
      <h3 className="text-sm font-semibold">{name} {resume.data?.is_base && <span className="font-normal text-muted-foreground">(base)</span>}</h3>
      {resume.isPending && <p className="text-sm text-muted-foreground">Loading versions…</p>}
      <ul className="divide-y divide-border text-table" aria-label={`Versions of ${name}`}>
        {versions.map((v) => (
          <li key={v.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-1.5">
            <span className="font-medium">v{v.version_no}</span>
            <KindBadge kind={v.kind} />
            <time dateTime={v.created_at} className="text-muted-foreground">{formatDate(v.created_at)}</time>
            <LockedBadge lockedAt={v.locked_at} />
            <span className="ml-auto flex flex-wrap gap-1">
              <Button variant="ghost" className="h-7 px-2" aria-label={`View ${versionName(name, v)}`} onClick={() => setViewing(v.id)}>View</Button>
              <Button variant="ghost" className="h-7 px-2" aria-label={`Download PDF of ${versionName(name, v)}`} disabled={downloader.isPending} onClick={() => downloader.download(v.id, 'pdf')}>
                <Download className="size-3.5" aria-hidden="true" /> PDF
              </Button>
              <Button
                variant="ghost"
                className="h-7 px-2"
                aria-label={`Restore ${versionName(name, v)}`}
                disabled={restore.isPending}
                onClick={() =>
                  restore.mutate(v.id, {
                    onSuccess: () => toastSuccess('Restored as a new version'),
                    onError: (error) => toastError('Could not restore', error.message),
                  })
                }
              >
                <RotateCcw className="size-3.5" aria-hidden="true" /> Restore
              </Button>
            </span>
          </li>
        ))}
      </ul>
      {viewing && <VersionViewer versionId={viewing} resumeName={name} onClose={() => setViewing(null)} />}
    </li>
  )
}

export function CvSection() {
  const resumes = useResumes()
  const importResume = useImportResume()
  const [draft, setDraft] = useState<Schemas['ImportDraft'] | null>(null)

  return (
    <div className="space-y-4">
      <section aria-label="Import a CV" className="space-y-2">
        <h2 className="text-base font-semibold leading-6">Import your CV</h2>
        <p className="text-sm text-muted-foreground">
          We read your file, show you what we found and save nothing until you confirm. Nothing is invented: only text from your CV is used.
        </p>
        {draft ? (
          <ImportReview draft={draft} onDone={() => setDraft(null)} />
        ) : (
          <UploadBox
            pending={importResume.isPending}
            onFile={(file) =>
              importResume.mutate(file, {
                onSuccess: setDraft,
                onError: (error) => toastError('Could not read this file', error.message),
              })
            }
          />
        )}
      </section>

      <section aria-label="My CVs" className="space-y-2">
        <h2 className="flex items-center gap-2 text-base font-semibold leading-6"><History className="size-4" aria-hidden="true" /> My CVs</h2>
        {resumes.isPending && <p className="text-sm text-muted-foreground">Loading…</p>}
        {resumes.isError && <p role="alert" className="text-sm text-destructive">Could not load your CVs.</p>}
        {resumes.data && resumes.data.length === 0 && <p className="text-sm text-muted-foreground">No CV yet. Import one above.</p>}
        <ul className="space-y-3">
          {resumes.data?.map((resume) => <ResumeCard key={resume.id} id={resume.id} name={resume.name} />)}
        </ul>
      </section>
    </div>
  )
}
