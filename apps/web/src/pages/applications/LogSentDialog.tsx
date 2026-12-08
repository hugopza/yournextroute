import { useId, useState } from 'react'
import { useCompanies, useCompanyContacts, useJobs, useLogSent, type ApplicationChannel } from '@/api/hooks'
import type { Schemas } from '@/api/client'
import { VerificationBadge } from '@/components/Badges'
import { Modal } from '@/components/Modal'
import { Button, Field, SelectInput, TextArea, TextInput } from '@/components/ui/controls'
import { useDebouncedValue } from '@/hooks/useDebouncedValue'
import { channels, defaultContactIds, readLastUsed, saveLastUsed } from '@/lib/applications'
import { toastError, toastSuccess, toastWithUndo } from '@/lib/toast'
import { useUndoWithToast } from '@/pages/applications/useStatusChange'

export type LogSentOptions = {
  companyId?: string
  companyName?: string
  jobId?: string
  jobTitle?: string
  /** Log a message for an application that already exists (card menu, drawer). */
  applicationId?: string
  /** Prefill from the preparation workspace. */
  channel?: ApplicationChannel
  contactIds?: string[]
  message?: string
  cvLabel?: string
  /** The exact CV version sent; the API locks it. */
  resumeVersionId?: string
  /** Called after the application was logged (e.g. to mark a draft as used). */
  onLogged?: () => void
}

const verificationLabel = { verified: 'Verified', unverified: 'Unverified', inferred: 'Inferred' } as const

function toLocalInput(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

type PickedCompany = { id: string; name: string }

/** Searchable company select: type to filter, arrows and Enter to choose. */
function CompanyPicker({ value, onChange }: { value: PickedCompany | null; onChange: (company: PickedCompany | null) => void }) {
  const [text, setText] = useState(value?.name ?? '')
  const [open, setOpen] = useState(false)
  const [highlight, setHighlight] = useState(0)
  const listId = useId()
  const query = useDebouncedValue(text.trim(), 200)
  const companies = useCompanies({ q: value ? undefined : query || undefined, sort: 'name' })
  const options = (companies.data?.pages[0]?.items ?? []).slice(0, 8)

  const choose = (company: PickedCompany) => {
    onChange(company)
    setText(company.name)
    setOpen(false)
  }

  return (
    <Field label="Company" hint={value ? undefined : 'Required. Type to search your companies.'}>
      {(a11y) => (
        <div className="relative">
          <TextInput
            {...a11y}
            role="combobox"
            aria-expanded={open && !value}
            aria-controls={listId}
            aria-autocomplete="list"
            autoComplete="off"
            value={text}
            onChange={(event) => {
              setText(event.target.value)
              onChange(null)
              setOpen(true)
              setHighlight(0)
            }}
            onFocus={() => !value && setOpen(true)}
            onKeyDown={(event) => {
              if (!open || value) return
              if (event.key === 'ArrowDown') {
                event.preventDefault()
                setHighlight((h) => Math.min(options.length - 1, h + 1))
              } else if (event.key === 'ArrowUp') {
                event.preventDefault()
                setHighlight((h) => Math.max(0, h - 1))
              } else if (event.key === 'Enter' && options[highlight]) {
                event.preventDefault()
                choose(options[highlight])
              }
            }}
          />
          {open && !value && (
            <ul
              id={listId}
              role="listbox"
              aria-label="Companies"
              className="absolute z-10 mt-1 max-h-48 w-full overflow-y-auto rounded-md border border-border bg-popover p-1 shadow-overlay"
            >
              {options.length === 0 ? (
                <li className="px-2 py-1.5 text-sm text-muted-foreground">{companies.isPending ? 'Searching…' : 'No matching company.'}</li>
              ) : (
                options.map((company, index) => (
                  <li
                    key={company.id}
                    role="option"
                    aria-selected={index === highlight}
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => choose(company)}
                    className={`cursor-pointer rounded-sm px-2 py-1.5 text-sm ${index === highlight ? 'bg-surface-hover' : ''}`}
                  >
                    {company.name}
                  </li>
                ))
              )}
            </ul>
          )}
        </div>
      )}
    </Field>
  )
}

export function LogSentDialog({ options, onClose }: { options: LogSentOptions; onClose: () => void }) {
  const [lastUsed] = useState(readLastUsed)
  // One key per dialog open: a double submit or retry can never log the application twice.
  const [idempotencyKey] = useState(() => crypto.randomUUID())
  const [company, setCompany] = useState<PickedCompany | null>(
    options.companyId ? { id: options.companyId, name: options.companyName ?? 'Company' } : null,
  )
  const [jobId, setJobId] = useState(options.jobId ?? '')
  const [channel, setChannel] = useState<ApplicationChannel>(options.channel ?? lastUsed.channel ?? 'email')
  const [pickedContacts, setPickedContacts] = useState<string[] | null>(options.contactIds ?? null)
  const [cvLabel, setCvLabel] = useState(options.cvLabel ?? lastUsed.cvLabel ?? '')
  const [sentAt, setSentAt] = useState(() => toLocalInput(new Date()))
  const [sentAtTouched, setSentAtTouched] = useState(false)
  const [message, setMessage] = useState(options.message ?? '')
  const [submitted, setSubmitted] = useState(false)

  const logSent = useLogSent()
  const undo = useUndoWithToast()
  const jobs = useJobs({ company_id: company?.id ?? '', sort: 'newest' }, company !== null)
  const contacts = useCompanyContacts(company?.id ?? null)
  const contactList = contacts.data?.items ?? []
  const selectedContacts = pickedContacts ?? defaultContactIds(contactList)

  const jobOptions = company ? (jobs.data?.pages[0]?.items ?? []) : []
  const knownJob = jobOptions.some((job) => job.id === jobId)

  const submit = () => {
    setSubmitted(true)
    if (!company || logSent.isPending) return
    const body: Schemas['LogSent'] = {
      channel,
      company_id: company.id,
      contact_ids: selectedContacts,
      idempotency_key: idempotencyKey,
      ...(options.applicationId ? { application_id: options.applicationId } : {}),
      ...(jobId ? { job_id: jobId } : {}),
      ...(options.resumeVersionId ? { resume_version_id: options.resumeVersionId } : {}),
      ...(cvLabel.trim() ? { cv_label: cvLabel.trim() } : {}),
      ...(sentAtTouched && sentAt ? { sent_at: new Date(sentAt).toISOString() } : {}),
      ...(message.trim() ? { message: message.trim() } : {}),
    }
    logSent.mutate(body, {
      onSuccess: (result) => {
        saveLastUsed({ channel, cvLabel: options.resumeVersionId ? undefined : cvLabel.trim() || undefined })
        options.onLogged?.()
        const text = `Logged as sent to ${company.name}`
        if (result.event_id) {
          toastWithUndo(text, () => undo(result.application.id, result.event_id!, 'Log'))
        } else {
          toastSuccess(text)
        }
        onClose()
      },
      onError: (error) => toastError('Could not log application', error.message),
    })
  }

  return (
    <Modal title="Log application sent" onClose={onClose}>
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault()
          submit()
        }}
      >
        <CompanyPicker
          value={company}
          onChange={(next) => {
            setCompany(next)
            setJobId('')
            setPickedContacts(null)
          }}
        />
        {submitted && !company && <p role="alert" className="-mt-2 text-meta text-destructive">Choose a company.</p>}

        <Field label="Job" hint="Leave empty for a spontaneous application.">
          {(a11y) => (
            <SelectInput {...a11y} value={jobId} disabled={!company} onChange={(event) => setJobId(event.target.value)}>
              <option value="">No job (spontaneous)</option>
              {jobId && !knownJob && <option value={jobId}>{options.jobTitle ?? 'Selected job'}</option>}
              {jobOptions.map((job) => (
                <option key={job.id} value={job.id}>{job.title}</option>
              ))}
            </SelectInput>
          )}
        </Field>

        <fieldset className="space-y-1">
          <legend className="text-sm font-medium">Channel</legend>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {channels.map((option) => (
              <label key={option.value} className="inline-flex items-center gap-1.5 text-sm">
                <input
                  type="radio"
                  name="channel"
                  className="size-4 accent-primary"
                  checked={channel === option.value}
                  onChange={() => setChannel(option.value)}
                />
                {option.label}
              </label>
            ))}
          </div>
        </fieldset>

        {company && contactList.length > 0 && (
          <fieldset className="space-y-1">
            <legend className="text-sm font-medium">Contacts <span className="font-normal text-muted-foreground">(optional)</span></legend>
            <ul className="space-y-1">
              {contactList.map((contact) => {
                const label = contact.name ?? contact.email ?? 'Contact'
                return (
                  <li key={contact.id} className="flex flex-wrap items-center gap-2 text-sm">
                    <label className="inline-flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        className="size-4 accent-primary"
                        checked={selectedContacts.includes(contact.id)}
                        onChange={(event) =>
                          setPickedContacts(
                            event.target.checked ? [...selectedContacts, contact.id] : selectedContacts.filter((id) => id !== contact.id),
                          )
                        }
                      />
                      {label}
                      {contact.role && <span className="text-muted-foreground"> · {contact.role}</span>}
                    </label>
                    <VerificationBadge value={verificationLabel[contact.verification]} />
                  </li>
                )
              })}
            </ul>
          </fieldset>
        )}

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="CV label" hint="Free text, e.g. the file name you sent.">
            {(a11y) => <TextInput {...a11y} value={cvLabel} onChange={(event) => setCvLabel(event.target.value)} maxLength={200} />}
          </Field>
          <Field label="Sent on">
            {(a11y) => (
              <TextInput
                {...a11y}
                type="datetime-local"
                value={sentAt}
                onChange={(event) => {
                  setSentAt(event.target.value)
                  setSentAtTouched(true)
                }}
              />
            )}
          </Field>
        </div>

        <Field label="Message (optional)" hint="Paste what you sent, if you want to keep it.">
          {(a11y) => <TextArea {...a11y} value={message} onChange={(event) => setMessage(event.target.value)} maxLength={10000} />}
        </Field>

        <div className="flex items-center justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button type="submit" disabled={logSent.isPending}>
            {logSent.isPending ? 'Logging…' : 'Log as sent'}
          </Button>
        </div>
      </form>
    </Modal>
  )
}
