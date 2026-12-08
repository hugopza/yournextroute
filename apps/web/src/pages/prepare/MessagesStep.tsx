import { Copy, Mail, Save, Send, Wand2 } from 'lucide-react'
import { useState } from 'react'
import {
  useCompanyContacts,
  useGenerateMessage,
  useMarkMessageUsed,
  useMessages,
  useUpdateMessage,
  type MessageChannel,
} from '@/api/hooks'
import type { Schemas } from '@/api/client'
import { ConfidenceBadge, VerificationBadge } from '@/components/Badges'
import { Pill } from '@/components/StatusPill'
import { Button, Field, SelectInput, TextArea, TextInput } from '@/components/ui/controls'
import {
  findPlaceholders,
  hasSubject,
  INVITE_DEFAULT_MAX,
  INVITE_HARD_MAX,
  loggedChannel,
  mailtoHref,
  messageChannels,
  splitPlaceholders,
} from '@/lib/messages'
import { toastError, toastSuccess } from '@/lib/toast'
import { useLogSentDialog } from '@/pages/applications/LogSentContext'
import type { ChosenCv } from '@/pages/prepare/CvStep'

type Message = Schemas['MessageOut']
type Contact = Schemas['ContactOut']

const verificationLabel = { verified: 'Verified', unverified: 'Unverified', inferred: 'Inferred' } as const
const confidenceLabel = { high: 'High', medium: 'Medium', low: 'Low' } as const

/** Live counter. Over the limit it turns into an error and blocks saving and copying. */
export function CharCounter({ count, max }: { count: number; max: number }) {
  const over = count > max
  return (
    <p role={over ? 'alert' : 'status'} data-testid="char-counter" className={`text-meta ${over ? 'font-medium text-destructive' : 'text-muted-foreground'}`}>
      {count}/{max} characters{over ? `. ${count - max} over the LinkedIn limit.` : ''}
    </p>
  )
}

function Highlighted({ text }: { text: string }) {
  return (
    <p aria-label="Preview with placeholders" className="whitespace-pre-wrap rounded-md bg-surface-hover p-2 text-sm">
      {splitPlaceholders(text).map((part, index) =>
        part.placeholder ? <mark key={index} className="rounded-sm bg-tone-warning px-0.5 text-tone-warning-foreground">{part.text}</mark> : <span key={index}>{part.text}</span>,
      )}
    </p>
  )
}

function ContactPicker({ contacts, value, onChange }: { contacts: Contact[]; value: string | null; onChange: (id: string | null) => void }) {
  return (
    <fieldset className="space-y-1">
      <legend className="text-sm font-medium">Recipient</legend>
      <label className="flex items-center gap-2 text-sm">
        <input type="radio" name="recipient" className="size-4 accent-primary" checked={value === null} onChange={() => onChange(null)} />
        No specific person
      </label>
      {contacts.map((contact) => {
        const weak = contact.verification === 'inferred' || contact.confidence === 'low'
        return (
          <div key={contact.id} className="flex flex-wrap items-center gap-2 text-sm">
            <label className="inline-flex items-center gap-2">
              <input type="radio" name="recipient" className="size-4 accent-primary" checked={value === contact.id} onChange={() => onChange(contact.id)} />
              {contact.name ?? contact.email ?? 'Contact'}
              {contact.role && <span className="text-muted-foreground"> · {contact.role}</span>}
            </label>
            <VerificationBadge value={verificationLabel[contact.verification]} />
            {contact.confidence && <ConfidenceBadge level={confidenceLabel[contact.confidence]} />}
            {weak && <span className="text-meta text-muted-foreground">Not confirmed: check before using.</span>}
          </div>
        )
      })}
    </fieldset>
  )
}

function Composer({
  channel,
  jobId,
  companyId,
  cv,
}: {
  channel: MessageChannel
  jobId: string | null
  companyId: string | null
  cv: ChosenCv | null
}) {
  const contacts = useCompanyContacts(companyId)
  const drafts = useMessages({ ...(companyId ? { company_id: companyId } : {}), channel, status: 'draft' }, companyId !== null)
  const generate = useGenerateMessage()
  const update = useUpdateMessage()
  const markUsed = useMarkMessageUsed()
  const logSent = useLogSentDialog()

  const [contactId, setContactId] = useState<string | null>(null)
  const [attach, setAttach] = useState(false)
  const [detail, setDetail] = useState('')
  const [limit, setLimit] = useState(INVITE_DEFAULT_MAX)
  const [created, setCreated] = useState<Message | null>(null)
  const [edit, setEdit] = useState<{ id: string; subject: string; body: string } | null>(null)

  // The latest saved draft for this job/company and channel is picked up again when the page is reopened.
  const saved = drafts.data?.items.find((m) => (jobId ? m.job_id === jobId : !m.job_id))
  const message = created ?? saved ?? null
  const text = edit && message && edit.id === message.id ? edit : message ? { id: message.id, subject: message.subject ?? '', body: message.body } : null

  const isInvite = channel === 'linkedin_invite'
  const max = isInvite ? (message?.max_chars ?? limit) : null
  const contactList = (contacts.data?.items ?? []).filter((c) => c.kind === 'person' || c.email)
  const contact = contactList.find((c) => c.id === (contactId ?? message?.contact_id ?? null)) ?? null
  const canAttach = cv !== null && !isInvite
  const attached = message ? message.attached_cv_version_id !== null : attach && canAttach
  const over = max !== null && text !== null && text.body.length > max
  const placeholders = text ? findPlaceholders(`${text.subject}\n${text.body}`) : []
  const dirty = text !== null && message !== null && (text.body !== message.body || text.subject !== (message.subject ?? '') || (contactId ?? message.contact_id ?? null) !== (message.contact_id ?? null))

  const onGenerate = () =>
    generate.mutate(
      {
        channel,
        ...(jobId ? { job_id: jobId } : {}),
        ...(companyId ? { company_id: companyId } : {}),
        ...(contactId ? { contact_id: contactId } : {}),
        ...(attach && canAttach ? { attached_cv_version_id: cv.versionId } : {}),
        ...(detail.trim() ? { verified_detail: detail.trim() } : {}),
        ...(isInvite ? { max_chars: limit } : {}),
      },
      {
        onSuccess: (out) => {
          setCreated(out)
          setEdit(null)
        },
        onError: (error) => toastError('Could not write the draft', error.message),
      },
    )

  const toggleAttach = (next: boolean) => {
    setAttach(next)
    if (!message) return
    update.mutate(
      { id: message.id, body: { attached_cv_version_id: next && cv ? cv.versionId : null } },
      { onSuccess: setCreated, onError: (error) => toastError('Could not update the attachment', error.message) },
    )
  }

  const save = () => {
    if (!message || !text) return
    update.mutate(
      {
        id: message.id,
        body: {
          body: text.body,
          ...(hasSubject(channel) && text.subject.trim() ? { subject: text.subject.trim() } : {}),
          contact_id: contactId ?? message.contact_id ?? null,
        },
      },
      {
        onSuccess: (out) => {
          setCreated(out)
          setEdit(null)
          toastSuccess('Draft saved')
        },
        onError: (error) => toastError('Could not save the draft', error.message),
      },
    )
  }

  const copy = async () => {
    if (!text) return
    const full = hasSubject(channel) && text.subject ? `Subject: ${text.subject}\n\n${text.body}` : text.body
    try {
      await navigator.clipboard.writeText(full)
      toastSuccess('Copied to clipboard')
    } catch {
      toastError('Could not copy', 'Select the text and copy it by hand.')
    }
  }

  const logIt = () =>
    logSent({
      ...(jobId ? { jobId } : {}),
      ...(companyId ? { companyId } : {}),
      channel: loggedChannel(channel),
      contactIds: contact ? [contact.id] : [],
      ...(text ? { message: text.body } : {}),
      ...(attached && (message?.attached_cv_version_id ?? cv?.versionId)
        ? {
            resumeVersionId: (message?.attached_cv_version_id ?? cv?.versionId)!,
            ...(cv && cv.versionId === (message?.attached_cv_version_id ?? cv.versionId) ? { cvLabel: cv.label } : {}),
          }
        : {}),
      onLogged: () => {
        if (message) markUsed.mutate(message.id)
      },
    })

  return (
    <div className="space-y-4">
      {companyId ? (
        <ContactPicker contacts={contactList} value={contactId ?? message?.contact_id ?? null} onChange={setContactId} />
      ) : (
        <p className="text-sm text-muted-foreground">This job has no company record, so no contacts are available.</p>
      )}
      {contactList.length === 0 && companyId && contacts.isSuccess && (
        <p className="text-sm text-muted-foreground">No contacts are saved for this company. Add one from the company page; nothing is guessed for you.</p>
      )}

      {!message && (
        <>
          <Field label="One specific thing you checked yourself (optional)" hint="Used as written. Without it the draft leaves a [placeholder] for you to fill in.">
            {(a11y) => <TextInput {...a11y} maxLength={300} value={detail} onChange={(event) => setDetail(event.target.value)} />}
          </Field>
          {isInvite && (
            <Field label="LinkedIn invite limit" hint="200 characters on standard accounts; 300 if your account allows it.">
              {(a11y) => (
                <SelectInput {...a11y} value={limit} onChange={(event) => setLimit(Number(event.target.value))}>
                  <option value={INVITE_DEFAULT_MAX}>200 characters</option>
                  <option value={INVITE_HARD_MAX}>300 characters</option>
                </SelectInput>
              )}
            </Field>
          )}
        </>
      )}

      {!isInvite && (
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-0.5 size-4 accent-primary"
            checked={attached}
            disabled={!canAttach || update.isPending}
            onChange={(event) => toggleAttach(event.target.checked)}
          />
          <span>
            I'm attaching my CV
            <span className="block text-meta text-muted-foreground">
              {cv ? `Attaches ${cv.label}. The text only mentions an attachment when this is ticked.` : 'Choose a CV in the previous step first.'}
            </span>
          </span>
        </label>
      )}
      {isInvite && <p className="text-meta text-muted-foreground">LinkedIn invitations cannot carry an attachment.</p>}

      {!message ? (
        <Button onClick={onGenerate} disabled={generate.isPending}>
          <Wand2 className="size-4" aria-hidden="true" /> {generate.isPending ? 'Writing…' : 'Generate draft'}
        </Button>
      ) : (
        text && (
          <div className="space-y-3">
            {hasSubject(channel) && (
              <Field label="Subject">
                {(a11y) => <TextInput {...a11y} value={text.subject} maxLength={300} onChange={(event) => setEdit({ ...text, subject: event.target.value })} />}
              </Field>
            )}
            <Field label="Message">
              {(a11y) => (
                <TextArea {...a11y} className="min-h-40" aria-invalid={over} value={text.body} onChange={(event) => setEdit({ ...text, body: event.target.value })} />
              )}
            </Field>
            {max !== null && <CharCounter count={text.body.length} max={max} />}

            {placeholders.length > 0 && (
              <div role="note" className="space-y-1 rounded-md bg-tone-warning p-2 text-sm text-tone-warning-foreground">
                <p className="font-medium">Fill in {placeholders.length} placeholder{placeholders.length === 1 ? '' : 's'} before you send:</p>
                <Highlighted text={text.body} />
              </div>
            )}

            {message.checks.filter((c) => !c.ok).map((check) => (
              <p key={check.rule} role="alert" className="text-sm text-destructive">{check.detail}</p>
            ))}
            {message.warnings.map((warning) => <p key={warning} className="text-meta text-muted-foreground">{warning}</p>)}
            {message.attached_cv_version_id === null && cv && !isInvite && (
              <p className="text-meta text-muted-foreground">No CV is attached to this draft.</p>
            )}

            <div className="flex flex-wrap items-center gap-2">
              <Button variant="secondary" onClick={save} disabled={update.isPending || over || !dirty}>
                <Save className="size-4" aria-hidden="true" /> Save draft
              </Button>
              <Button variant="secondary" onClick={() => void copy()} disabled={over}>
                <Copy className="size-4" aria-hidden="true" /> Copy
              </Button>
              {hasSubject(channel) && (
                <a
                  href={mailtoHref(contact?.email, text.subject, text.body)}
                  className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border-strong px-3 text-sm font-medium hover:bg-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <Mail className="size-4" aria-hidden="true" /> Open in email app
                </a>
              )}
              <Button onClick={logIt} disabled={over}>
                <Send className="size-4" aria-hidden="true" /> Log sent
              </Button>
              <Button variant="ghost" onClick={() => { setCreated(null); setEdit(null) }}>New draft</Button>
            </div>
            <p className="text-meta text-muted-foreground">The app never sends anything. Send it yourself, then log it.</p>
            {message.status === 'used' && <Pill tone="neutral">Marked as sent</Pill>}
          </div>
        )
      )}
    </div>
  )
}

export function MessagesStep({
  jobId,
  companyId,
  cv,
}: {
  jobId: string | null
  companyId: string | null
  cv: ChosenCv | null
}) {
  const [channel, setChannel] = useState<MessageChannel>('email')
  return (
    <div className="space-y-4">
      <div role="tablist" aria-label="Message type" className="flex flex-wrap gap-1">
        {messageChannels.map((option) => (
          <button
            key={option.value}
            role="tab"
            type="button"
            aria-selected={channel === option.value}
            onClick={() => setChannel(option.value)}
            className={`rounded-md border px-3 py-1 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${channel === option.value ? 'border-primary bg-surface-hover font-medium' : 'border-border text-muted-foreground hover:text-foreground'}`}
          >
            {option.label}
          </button>
        ))}
      </div>
      <Composer key={channel} channel={channel} jobId={jobId} companyId={companyId} cv={cv} />
    </div>
  )
}
