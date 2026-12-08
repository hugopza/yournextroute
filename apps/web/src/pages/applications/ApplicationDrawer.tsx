import { Send, Undo2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import {
  useAddEvent,
  useApplication,
  useAttachContact,
  useCompanyContacts,
  useDetachContact,
  useFollowUpAction,
  useUpdateApplication,
  type ApplicationChannel,
} from '@/api/hooks'
import type { Schemas } from '@/api/client'
import { VerificationBadge } from '@/components/Badges'
import { Drawer } from '@/components/Drawer'
import { Pill, StatusPill } from '@/components/StatusPill'
import { Button, CheckGroup, Field, SelectInput, TextArea, TextInput } from '@/components/ui/controls'
import { channels, eventSummary, formatRelative, roleLabel, statusLabel } from '@/lib/applications'
import { formatDate, formatDateTime } from '@/lib/format'
import { toastError, toastSuccess, toastWithUndo } from '@/lib/toast'
import { useLogSentDialog } from '@/pages/applications/LogSentContext'
import { FollowUpBadge, OriginBadge, StatusSelect } from '@/pages/applications/parts'
import { PreparedSection } from '@/pages/applications/PreparedSection'
import { useStatusChangeWithUndo, useUndoWithToast } from '@/pages/applications/useStatusChange'

type Detail = Schemas['ApplicationDetail']
type EventOut = Schemas['EventOut']

const verificationLabel = { verified: 'Verified', unverified: 'Unverified', inferred: 'Inferred' } as const

const eventTypes = [
  { value: 'note', label: 'Note' },
  { value: 'reply_human', label: 'Human reply' },
  { value: 'reply_auto', label: 'Automatic reply' },
  { value: 'interview_scheduled', label: 'Interview scheduled' },
  { value: 'bounce', label: 'Bounce (delivery failure)' },
] as const

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="space-y-2">
      <h3 className="text-sm font-semibold">{title}</h3>
      {children}
    </section>
  )
}

function DetailsForm({ app }: { app: Detail }) {
  const update = useUpdateApplication(app.id)
  const [notes, setNotes] = useState(app.notes ?? '')
  const [cvLabel, setCvLabel] = useState(app.cv_label ?? '')
  const [title, setTitle] = useState(app.title ?? '')
  const [picked, setPicked] = useState<ApplicationChannel[]>(app.channels)
  const dirty =
    notes !== (app.notes ?? '') ||
    cvLabel !== (app.cv_label ?? '') ||
    title !== (app.title ?? '') ||
    picked.join() !== app.channels.join()

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        update.mutate(
          {
            notes: notes.trim() || null,
            cv_label: cvLabel.trim() || null,
            channels: picked,
            ...(app.kind === 'spontaneous' ? { title: title.trim() || null } : {}),
          },
          { onSuccess: () => toastSuccess('Application saved'), onError: (error) => toastError('Could not save', error.message) },
        )
      }}
    >
      {app.kind === 'spontaneous' && (
        <Field label="Target role" hint="Optional. What you are applying for.">
          {(a11y) => <TextInput {...a11y} value={title} onChange={(event) => setTitle(event.target.value)} maxLength={200} />}
        </Field>
      )}
      <Field label="CV label" hint="Free text, e.g. the file name you sent.">
        {(a11y) => <TextInput {...a11y} value={cvLabel} onChange={(event) => setCvLabel(event.target.value)} maxLength={200} />}
      </Field>
      <CheckGroup
        legend="Channels"
        options={channels.map((c) => c.value)}
        values={picked}
        onChange={setPicked}
      />
      <Field label="Notes" hint="Private to you.">
        {(a11y) => <TextArea {...a11y} value={notes} onChange={(event) => setNotes(event.target.value)} maxLength={10000} />}
      </Field>
      <Button type="submit" variant="secondary" disabled={update.isPending || !dirty}>Save details</Button>
    </form>
  )
}

function ContactsSection({ app }: { app: Detail }) {
  const company = useCompanyContacts(app.company.id)
  const attach = useAttachContact(app.id)
  const detach = useDetachContact(app.id)
  const [choice, setChoice] = useState('')
  const attachedIds = new Set(app.contacts.map((c) => c.contact_id))
  const available = (company.data?.items ?? []).filter((c) => !attachedIds.has(c.id))

  return (
    <Section title="Contacts">
      {app.contacts.length === 0 ? (
        <p className="text-sm text-muted-foreground">No contacts attached.</p>
      ) : (
        <ul className="space-y-1">
          {app.contacts.map((contact) => {
            const name = contact.name ?? contact.email ?? 'Contact'
            return (
              <li key={contact.contact_id} className="flex flex-wrap items-center gap-2 text-sm">
                <span>{name}</span>
                {contact.contact_role && <span className="text-muted-foreground">· {contact.contact_role}</span>}
                <VerificationBadge value={verificationLabel[contact.verification as keyof typeof verificationLabel] ?? 'Unverified'} />
                <Button
                  variant="ghost"
                  className="ml-auto h-7"
                  aria-label={`Detach ${name}`}
                  disabled={detach.isPending}
                  onClick={() =>
                    detach.mutate(contact.contact_id, {
                      onSuccess: () => toastSuccess('Contact detached'),
                      onError: (error) => toastError('Could not detach contact', error.message),
                    })
                  }
                >
                  Detach
                </Button>
              </li>
            )
          })}
        </ul>
      )}
      {available.length > 0 && (
        <form
          className="flex items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            if (!choice) return
            attach.mutate(
              { contact_id: choice },
              {
                onSuccess: () => {
                  setChoice('')
                  toastSuccess('Contact attached')
                },
                onError: (error) => toastError('Could not attach contact', error.message),
              },
            )
          }}
        >
          <Field label="Attach a company contact" className="flex-1">
            {(a11y) => (
              <SelectInput {...a11y} value={choice} onChange={(event) => setChoice(event.target.value)}>
                <option value="">Choose a contact</option>
                {available.map((contact) => (
                  <option key={contact.id} value={contact.id}>
                    {(contact.name ?? contact.email ?? 'Contact') + ` (${verificationLabel[contact.verification]})`}
                  </option>
                ))}
              </SelectInput>
            )}
          </Field>
          <Button type="submit" variant="secondary" disabled={!choice || attach.isPending}>Attach</Button>
        </form>
      )}
    </Section>
  )
}

function FollowUpsSection({ app }: { app: Detail }) {
  const action = useFollowUpAction()
  const open = app.follow_ups.filter((f) => f.status === 'open')
  const run = (input: Parameters<typeof action.mutate>[0], done: string) =>
    action.mutate(input, { onSuccess: () => toastSuccess(done), onError: (error) => toastError('Could not update follow-up', error.message) })

  return (
    <Section title="Follow-ups">
      {open.length === 0 ? (
        <p className="text-sm text-muted-foreground">No open follow-up. One is scheduled when you log an application as sent.</p>
      ) : (
        <ul className="space-y-2">
          {open.map((followUp) => (
            <li key={followUp.id} className="flex flex-wrap items-center gap-2 text-sm">
              <span>
                Due {formatDate(followUp.due_at)}
                {followUp.due_at !== followUp.original_due_at && (
                  <span className="text-muted-foreground"> (snoozed from {formatDate(followUp.original_due_at)})</span>
                )}
              </span>
              <FollowUpBadge due={app.follow_up_due} />
              <span className="ml-auto flex flex-wrap gap-1">
                <Button variant="secondary" className="h-7" disabled={action.isPending} onClick={() => run({ id: followUp.id, type: 'complete' }, 'Follow-up completed')}>Complete</Button>
                <Button variant="ghost" className="h-7" disabled={action.isPending} onClick={() => run({ id: followUp.id, type: 'snooze', days: 3 }, 'Snoozed 3 days')}>Snooze 3 days</Button>
                <Button variant="ghost" className="h-7" disabled={action.isPending} onClick={() => run({ id: followUp.id, type: 'snooze', days: 7 }, 'Snoozed 7 days')}>Snooze 7 days</Button>
                <Button variant="danger" className="h-7" disabled={action.isPending} onClick={() => run({ id: followUp.id, type: 'cancel' }, 'Follow-up cancelled')}>Cancel</Button>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  )
}

function AddEventForm({ app }: { app: Detail }) {
  const add = useAddEvent(app.id)
  const undo = useUndoWithToast()
  const [type, setType] = useState<(typeof eventTypes)[number]['value']>('note')
  const [text, setText] = useState('')
  const [scheduledAt, setScheduledAt] = useState('')
  const [key, setKey] = useState(() => crypto.randomUUID())

  return (
    <form
      className="space-y-2 rounded-md border border-border p-3"
      aria-label="Add event"
      onSubmit={(event) => {
        event.preventDefault()
        add.mutate(
          {
            type,
            idempotency_key: key,
            ...(text.trim() ? { text: text.trim() } : {}),
            ...(type === 'interview_scheduled' && scheduledAt ? { scheduled_at: new Date(scheduledAt).toISOString() } : {}),
          },
          {
            onSuccess: (result) => {
              setText('')
              setScheduledAt('')
              setKey(crypto.randomUUID())
              const label = eventTypes.find((t) => t.value === type)?.label ?? 'Event'
              if (result.event_id) toastWithUndo(`${label} added`, () => undo(app.id, result.event_id!, label))
              else toastSuccess(`${label} added`)
            },
            onError: (error) => toastError('Could not add event', error.message),
          },
        )
      }}
    >
      <div className="grid gap-2 sm:grid-cols-2">
        <Field label="Event type">
          {(a11y) => (
            <SelectInput {...a11y} value={type} onChange={(event) => setType(event.target.value as typeof type)}>
              {eventTypes.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            </SelectInput>
          )}
        </Field>
        {type === 'interview_scheduled' && (
          <Field label="Interview date and time">
            {(a11y) => <TextInput {...a11y} type="datetime-local" value={scheduledAt} onChange={(event) => setScheduledAt(event.target.value)} />}
          </Field>
        )}
      </div>
      <Field label="Details (optional)">
        {(a11y) => <TextArea {...a11y} className="min-h-14" value={text} onChange={(event) => setText(event.target.value)} maxLength={10000} />}
      </Field>
      <Button type="submit" variant="secondary" disabled={add.isPending}>Add event</Button>
    </form>
  )
}

function Timeline({ app }: { app: Detail }) {
  const undo = useUndoWithToast()
  const events = [...app.events].sort(
    (a, b) => b.occurred_at.localeCompare(a.occurred_at) || b.recorded_at.localeCompare(a.recorded_at),
  )
  return (
    <ol aria-label="Timeline" className="space-y-2">
      {events.map((event: EventOut) => {
        const undone = event.reverted_by_event_id !== null
        const summary = eventSummary(event)
        return (
          <li key={event.id} className="flex flex-wrap items-start gap-x-2 gap-y-1 text-sm" data-testid="timeline-event">
            <span className="w-24 shrink-0 text-meta text-muted-foreground" title={formatDateTime(event.occurred_at)}>
              {formatRelative(event.occurred_at)}
            </span>
            <span className={undone ? 'min-w-0 flex-1 text-muted-foreground line-through' : 'min-w-0 flex-1'}>{summary}</span>
            <OriginBadge origin={event.origin} />
            {undone && <Pill tone="neutral" icon={Undo2}>Undone</Pill>}
            {event.reversible && !undone && (
              <Button
                variant="ghost"
                className="h-6 px-2 text-meta"
                aria-label={`Undo: ${summary}`}
                onClick={() => undo(app.id, event.id, 'Change')}
              >
                Undo
              </Button>
            )}
          </li>
        )
      })}
    </ol>
  )
}

function ApplicationBody({ app }: { app: Detail }) {
  const change = useStatusChangeWithUndo()
  const logSent = useLogSentDialog()
  const name = app.company.name

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill status={statusLabel(app.status)} />
        <StatusSelect value={app.status} name={name} onChange={(status) => change.run(app, status)} disabled={change.isPending} className="h-8 w-auto" />
        <OriginBadge origin={app.status_origin} />
        <FollowUpBadge due={app.follow_up_due} />
        {(app.status === 'saved' || app.status === 'preparing') && (
          <Button
            className="ml-auto"
            onClick={() =>
              logSent({
                applicationId: app.id,
                companyId: app.company.id,
                companyName: name,
                jobId: app.job?.id,
                jobTitle: app.job?.title,
              })
            }
          >
            <Send className="size-4" aria-hidden="true" /> Log sent
          </Button>
        )}
      </div>

      <p className="text-sm text-muted-foreground">
        <Link to={`/companies?company=${app.company.id}`} className="text-primary hover:underline">{name}</Link>
        {' · '}
        {app.job ? (
          <Link to={`/jobs?job=${app.job.id}`} className="text-primary hover:underline">{app.job.title}</Link>
        ) : (
          'Spontaneous application (no job)'
        )}
        {app.applied_at && ` · sent ${formatDate(app.applied_at)}`}
      </p>

      {app.other_active_at_company > 0 && (
        <p className="rounded-md bg-tone-info p-2 text-meta text-tone-info-foreground">
          You have {app.other_active_at_company} other active application{app.other_active_at_company === 1 ? '' : 's'} at {name}.
        </p>
      )}

      <DetailsForm app={app} />
      <PreparedSection app={app} />
      <ContactsSection app={app} />
      <FollowUpsSection app={app} />

      <Section title="Timeline">
        <AddEventForm app={app} />
        <Timeline app={app} />
      </Section>
    </>
  )
}

export function ApplicationDrawer({ applicationId, onClose }: { applicationId: string; onClose: () => void }) {
  const app = useApplication(applicationId)
  return (
    <Drawer title={app.data ? `${app.data.company.name}: ${roleLabel(app.data)}` : 'Application details'} onClose={onClose}>
      {app.isPending && <p className="text-sm text-muted-foreground">Loading…</p>}
      {app.isError && <p role="alert" className="text-sm text-destructive">Could not load this application.</p>}
      {app.data && <ApplicationBody key={app.data.id} app={app.data} />}
    </Drawer>
  )
}
