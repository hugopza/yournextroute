import { Mail, Pencil, Plus, Trash2, TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { ApiError, fieldErrors, type Schemas } from '@/api/client'
import { useCreateContact, useDeleteContact, useUpdateContact } from '@/api/hooks'
import { ConfidenceBadge, VerificationBadge, type Confidence, type Verification } from '@/components/Badges'
import { ExternalLink } from '@/components/Drawer'
import { Pill } from '@/components/StatusPill'
import { Button, Field, SelectInput, TextArea, TextInput } from '@/components/ui/controls'
import { safeHref } from '@/lib/format'
import { toastError, toastSuccess } from '@/lib/toast'

type Contact = Schemas['ContactOut']

const verificationLabel: Record<Contact['verification'], Verification> = {
  verified: 'Verified',
  unverified: 'Unverified',
  inferred: 'Inferred',
}
const confidenceLabel: Record<NonNullable<Contact['confidence']>, Confidence> = { high: 'High', medium: 'Medium', low: 'Low' }

function ContactRow({ contact, onEdit }: { contact: Contact; onEdit: () => void }) {
  const remove = useDeleteContact()
  const [confirming, setConfirming] = useState(false)
  const profile = safeHref(contact.profile_url)
  const source = safeHref(contact.source_url)
  const label = contact.name ?? contact.email ?? 'Contact'

  return (
    <li className="space-y-1 rounded-md border border-border p-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="min-w-0 text-sm font-medium">
          {label}
          {contact.role && <span className="font-normal text-muted-foreground">, {contact.role}</span>}
        </p>
        <div className="flex items-center gap-1">
          <Button variant="ghost" aria-label={`Edit ${label}`} onClick={onEdit}><Pencil className="size-4" aria-hidden="true" /></Button>
          {confirming ? (
            <Button
              variant="danger"
              disabled={remove.isPending}
              onClick={() =>
                remove.mutate(contact.id, {
                  onSuccess: () => toastSuccess('Contact deleted'),
                  onError: (error) => toastError('Could not delete contact', error.message),
                })
              }
            >
              Confirm delete
            </Button>
          ) : (
            <Button variant="ghost" aria-label={`Delete ${label}`} onClick={() => setConfirming(true)}><Trash2 className="size-4" aria-hidden="true" /></Button>
          )}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <Pill tone="neutral">{contact.kind === 'person' ? 'Person' : 'Generic email'}</Pill>
        <VerificationBadge value={verificationLabel[contact.verification]} />
        {contact.confidence && <ConfidenceBadge level={confidenceLabel[contact.confidence]} />}
        {contact.verification === 'inferred' && (
          <Pill tone="warning" icon={TriangleAlert}>Review required</Pill>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        {contact.email && (
          <a href={`mailto:${contact.email}`} className="inline-flex items-center gap-1 text-primary hover:underline">
            <Mail className="size-3.5" aria-hidden="true" />{contact.email}
          </a>
        )}
        {profile && <ExternalLink href={profile}>Profile</ExternalLink>}
        {source && <ExternalLink href={source}>Source</ExternalLink>}
      </div>
      {contact.verification === 'inferred' && contact.email && (
        <p className="text-meta text-muted-foreground">This address was guessed from a pattern. Verify it before using it.</p>
      )}
      {contact.notes && <p className="whitespace-pre-wrap text-meta text-muted-foreground">{contact.notes}</p>}
    </li>
  )
}

type FormState = {
  kind: Contact['kind']
  name: string
  role: string
  email: string
  profile_url: string
  verification: Contact['verification']
  confidence: string
  source_url: string
  notes: string
}

function toForm(contact?: Contact): FormState {
  return {
    kind: contact?.kind ?? 'person',
    name: contact?.name ?? '',
    role: contact?.role ?? '',
    email: contact?.email ?? '',
    profile_url: contact?.profile_url ?? '',
    verification: contact?.verification ?? 'unverified',
    confidence: contact?.confidence ?? '',
    source_url: contact?.source_url ?? '',
    notes: contact?.notes ?? '',
  }
}

function ContactForm({ companyId, contact, onDone }: { companyId: string; contact?: Contact; onDone: () => void }) {
  const create = useCreateContact()
  const update = useUpdateContact()
  const [form, setForm] = useState(() => toForm(contact))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const set = <K extends keyof FormState>(key: K, value: FormState[K]) => setForm((current) => ({ ...current, [key]: value }))
  const pending = create.isPending || update.isPending

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    const orNull = (value: string) => value.trim() || null
    const body = {
      kind: form.kind,
      name: orNull(form.name),
      role: orNull(form.role),
      email: orNull(form.email),
      profile_url: orNull(form.profile_url),
      verification: form.verification,
      confidence: (form.confidence || null) as Contact['confidence'],
      source_url: orNull(form.source_url),
      notes: orNull(form.notes),
    }
    const options = {
      onSuccess: () => {
        toastSuccess(contact ? 'Contact updated' : 'Contact added')
        onDone()
      },
      onError: (error: Error) => {
        const fields = fieldErrors(error)
        setErrors(fields)
        if (Object.keys(fields).length === 0) {
          toastError(
            error instanceof ApiError && error.status === 409 ? 'This contact already exists' : 'Could not save contact',
            error.message,
          )
        }
      },
    }
    if (contact) update.mutate({ id: contact.id, body }, options)
    else create.mutate({ ...body, company_id: companyId }, options)
  }

  return (
    <form onSubmit={submit} aria-label={contact ? 'Edit contact' : 'Add contact'} className="space-y-3 rounded-md border border-border-strong p-3">
      <div className="grid grid-cols-2 gap-3">
        <Field label="Type" error={errors.kind}>
          {(a11y) => (
            <SelectInput {...a11y} value={form.kind} onChange={(e) => set('kind', e.target.value as Contact['kind'])}>
              <option value="person">Person</option>
              <option value="generic_email">Generic email</option>
            </SelectInput>
          )}
        </Field>
        <Field label="Name" error={errors.name}>{(a11y) => <TextInput {...a11y} value={form.name} onChange={(e) => set('name', e.target.value)} />}</Field>
        <Field label="Role" error={errors.role}>{(a11y) => <TextInput {...a11y} value={form.role} onChange={(e) => set('role', e.target.value)} />}</Field>
        <Field label="Email" error={errors.email}>{(a11y) => <TextInput {...a11y} type="email" value={form.email} onChange={(e) => set('email', e.target.value)} />}</Field>
        <Field label="Profile URL" error={errors.profile_url}>{(a11y) => <TextInput {...a11y} type="url" value={form.profile_url} onChange={(e) => set('profile_url', e.target.value)} />}</Field>
        <Field label="Source URL" error={errors.source_url} hint="Where you found it.">{(a11y) => <TextInput {...a11y} type="url" value={form.source_url} onChange={(e) => set('source_url', e.target.value)} />}</Field>
        <Field label="Verification" error={errors.verification}>
          {(a11y) => (
            <SelectInput {...a11y} value={form.verification} onChange={(e) => set('verification', e.target.value as Contact['verification'])}>
              <option value="unverified">Unverified</option>
              <option value="verified">Verified</option>
              <option value="inferred">Inferred</option>
            </SelectInput>
          )}
        </Field>
        <Field label="Confidence" error={errors.confidence}>
          {(a11y) => (
            <SelectInput {...a11y} value={form.confidence} onChange={(e) => set('confidence', e.target.value)}>
              <option value="">Not set</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </SelectInput>
          )}
        </Field>
      </div>
      <Field label="Contact notes" error={errors.notes} hint="Private to you.">
        {(a11y) => <TextArea {...a11y} value={form.notes} onChange={(e) => set('notes', e.target.value)} maxLength={10000} />}
      </Field>
      <div className="flex gap-2">
        <Button type="submit" disabled={pending}>{contact ? 'Save contact' : 'Add contact'}</Button>
        <Button variant="ghost" onClick={onDone}>Cancel</Button>
      </div>
    </form>
  )
}

export function ContactsSection({ companyId, contacts }: { companyId: string; contacts: Contact[] }) {
  // 'new' = adding; a contact id = editing that contact.
  const [editing, setEditing] = useState<string | null>(null)

  return (
    <section aria-label="Contacts" className="space-y-2">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold">Contacts <span className="font-normal text-muted-foreground">(private)</span></h3>
        {editing !== 'new' && (
          <Button variant="secondary" onClick={() => setEditing('new')}><Plus className="size-4" aria-hidden="true" /> Add contact</Button>
        )}
      </div>
      {contacts.length === 0 && editing !== 'new' && (
        <p className="text-sm text-muted-foreground">No contacts yet. Add one you found yourself; guessed addresses must be marked Inferred.</p>
      )}
      <ul className="space-y-2">
        {contacts.map((contact) =>
          editing === contact.id ? (
            <li key={contact.id}><ContactForm companyId={companyId} contact={contact} onDone={() => setEditing(null)} /></li>
          ) : (
            <ContactRow key={contact.id} contact={contact} onEdit={() => setEditing(contact.id)} />
          ),
        )}
      </ul>
      {editing === 'new' && <ContactForm companyId={companyId} onDone={() => setEditing(null)} />}
    </section>
  )
}
