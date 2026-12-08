import { useEffect, useState } from 'react'
import { useBlocker, useSearchParams } from 'react-router'
import { fieldErrors, type Schemas } from '@/api/client'
import { useProfile, useProfileVersions, useSaveProfile } from '@/api/hooks'
import { PageHeader } from '@/components/PageHeader'
import { Button, CheckGroup, ChipInput, Field, SelectInput, TextArea } from '@/components/ui/controls'
import { toastError, toastSuccess } from '@/lib/toast'
import { CvSection } from './profile/CvSection'
import { AreaField, Card, DateField, Repeatable, TextField } from './profile/fields'
import {
  newEducation, newExperience, newLanguage, newProject, newSkill, SENIORITY, toForm, toUpdate, WORK_MODES,
  type ProfileForm,
} from './profile/model'

const formatDate = (iso: string) => new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(iso))
const optionalNumber = (value: string) => (value === '' ? null : Number(value))

function Versions() {
  const versions = useProfileVersions()
  return (
    <section aria-labelledby="sec-versions" className="space-y-2 rounded-lg border border-border p-4">
      <h2 id="sec-versions" className="text-base font-semibold leading-6">Version history</h2>
      {versions.isPending && <p className="text-sm text-muted-foreground">Loading…</p>}
      {versions.isError && <p role="alert" className="text-sm text-destructive">Could not load version history.</p>}
      {versions.data && versions.data.items.length === 0 && (
        <p className="text-sm text-muted-foreground">No versions yet. Every save creates one.</p>
      )}
      {versions.data && versions.data.items.length > 0 && (
        <ul className="divide-y divide-border text-table">
          {versions.data.items.map((v) => (
            <li key={v.id} className="flex flex-wrap items-center gap-x-3 py-1.5">
              <span className="font-medium">v{v.version_no}</span>
              <time dateTime={v.created_at} className="text-muted-foreground">{formatDate(v.created_at)}</time>
              <code className="font-mono text-meta" title={v.content_hash}>{v.content_hash.slice(0, 8)}</code>
              <span className="text-meta text-muted-foreground">{v.origin.replaceAll('_', ' ')}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function ProfileEditor({ profile }: { profile: Schemas['ProfileOut'] }) {
  const save = useSaveProfile()
  const [form, setForm] = useState<ProfileForm>(() => toForm(profile))
  const errors = fieldErrors(save.error)

  const dirty = JSON.stringify(toUpdate(form)) !== JSON.stringify(toUpdate(toForm(profile)))
  const blocker = useBlocker(dirty)

  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const { facts, preferences } = form
  const setFacts = (patch: Partial<ProfileForm['facts']>) => setForm((f) => ({ ...f, facts: { ...f.facts, ...patch } }))
  const setPrefs = (patch: Partial<ProfileForm['preferences']>) => setForm((f) => ({ ...f, preferences: { ...f.preferences, ...patch } }))
  const err = (path: string) => errors[path]
  const unplaced = Object.entries(errors).filter(([path]) => !/^(facts|preferences)\./.test(path))

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    save.mutate(toUpdate(form), {
      onSuccess: () => toastSuccess('Profile saved'),
      onError: (error) => {
        if (Object.keys(fieldErrors(error)).length === 0) toastError('Could not save profile', 'Try again in a moment.')
      },
    })
  }

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {Object.keys(errors).length > 0 && (
        <p role="alert" className="rounded-md bg-tone-negative px-3 py-2 text-sm text-tone-negative-foreground">
          Some fields need attention. Fix the highlighted fields and save again.
          {unplaced.map(([path, msg]) => <span key={path} className="block">{msg}</span>)}
        </p>
      )}

      <Card title="Summary" description="How you describe yourself. Nothing is filled in for you.">
        <TextField className="sm:col-span-2" label="Headline" value={facts.headline} onChange={(v) => setFacts({ headline: v })} error={err('facts.headline')} />
        <AreaField className="sm:col-span-2" label="Summary" value={facts.summary} onChange={(v) => setFacts({ summary: v })} error={err('facts.summary')} />
      </Card>

      <Card title="Job preferences" description="Used to match and rank jobs.">
        <ChipInput label="Locations" values={preferences.locations} onChange={(v) => setPrefs({ locations: v })} error={err('preferences.locations')} placeholder="City or country" />
        <Field label="Open to relocation" error={err('preferences.open_to_relocation')}>
          {(a11y) => (
            <SelectInput
              {...a11y}
              value={preferences.open_to_relocation === null ? '' : String(preferences.open_to_relocation)}
              onChange={(e) => setPrefs({ open_to_relocation: e.target.value === '' ? null : e.target.value === 'true' })}
            >
              <option value="">Not specified</option>
              <option value="true">Yes</option>
              <option value="false">No</option>
            </SelectInput>
          )}
        </Field>
        <ChipInput label="Target roles" values={preferences.target_roles} onChange={(v) => setPrefs({ target_roles: v })} error={err('preferences.target_roles')} placeholder="Role title" />
        <ChipInput label="Company types" values={preferences.company_types} onChange={(v) => setPrefs({ company_types: v })} error={err('preferences.company_types')} placeholder="e.g. startup, scale-up" />
        <ChipInput label="Sectors" values={preferences.sectors} onChange={(v) => setPrefs({ sectors: v })} error={err('preferences.sectors')} />
        <TextField label="Work authorization (optional)" value={preferences.work_authorization} onChange={(v) => setPrefs({ work_authorization: v })} error={err('preferences.work_authorization')} hint="Leave blank to prefer not to say." />
        <CheckGroup legend="Seniority" options={SENIORITY} values={preferences.seniority} onChange={(v) => setPrefs({ seniority: v })} error={err('preferences.seniority')} />
        <CheckGroup legend="Work modes" options={WORK_MODES} values={preferences.work_modes} onChange={(v) => setPrefs({ work_modes: v })} error={err('preferences.work_modes')} />
      </Card>

      <Repeatable title="Experience" noun="experience" items={facts.experience} make={newExperience} onChange={(experience) => setFacts({ experience })}>
        {(item, i, update) => {
          const p = `facts.experience.${i}`
          return (
            <>
              <TextField label="Job title" value={item.title} onChange={(title) => update({ title })} error={err(`${p}.title`)} />
              <TextField label="Company" value={item.company} onChange={(company) => update({ company })} error={err(`${p}.company`)} />
              <TextField label="Location" value={item.location} onChange={(location) => update({ location })} error={err(`${p}.location`)} />
              <div className="grid grid-cols-2 gap-3">
                <DateField label="Start date" value={item.start_date} onChange={(start_date) => update({ start_date })} error={err(`${p}.start_date`)} />
                <DateField label="End date" value={item.end_date} onChange={(end_date) => update({ end_date })} error={err(`${p}.end_date`)} />
              </div>
              <label className="flex items-center gap-2 text-sm sm:col-span-2">
                <input type="checkbox" className="size-4 accent-primary" checked={item.current ?? false} onChange={(e) => update({ current: e.target.checked })} />
                I currently work here
              </label>
              <AreaField className="sm:col-span-2" label="Description" value={item.description} onChange={(description) => update({ description })} error={err(`${p}.description`)} />
              <Field className="sm:col-span-2" label="Highlights" hint="One per line" error={err(`${p}.highlights`)}>
                {(a11y) => (
                  <TextArea {...a11y} value={(item.highlights ?? []).join('\n')} onChange={(e) => update({ highlights: e.target.value.split('\n') })} />
                )}
              </Field>
              <div className="sm:col-span-2">
                <ChipInput label="Skills used" values={item.skills ?? []} onChange={(skills) => update({ skills })} error={err(`${p}.skills`)} />
              </div>
            </>
          )
        }}
      </Repeatable>

      <Repeatable title="Education" noun="education" items={facts.education} make={newEducation} onChange={(education) => setFacts({ education })}>
        {(item, i, update) => {
          const p = `facts.education.${i}`
          return (
            <>
              <TextField label="Institution" value={item.institution} onChange={(institution) => update({ institution })} error={err(`${p}.institution`)} />
              <TextField label="Degree" value={item.degree} onChange={(degree) => update({ degree })} error={err(`${p}.degree`)} />
              <TextField label="Field of study" value={item.field_of_study} onChange={(field_of_study) => update({ field_of_study })} error={err(`${p}.field_of_study`)} />
              <div className="grid grid-cols-2 gap-3">
                <DateField label="Start date" value={item.start_date} onChange={(start_date) => update({ start_date })} error={err(`${p}.start_date`)} />
                <DateField label="End date" value={item.end_date} onChange={(end_date) => update({ end_date })} error={err(`${p}.end_date`)} />
              </div>
              <AreaField className="sm:col-span-2" label="Description" value={item.description} onChange={(description) => update({ description })} error={err(`${p}.description`)} />
            </>
          )
        }}
      </Repeatable>

      <Repeatable title="Projects" noun="project" items={facts.projects} make={newProject} onChange={(projects) => setFacts({ projects })}>
        {(item, i, update) => {
          const p = `facts.projects.${i}`
          return (
            <>
              <TextField label="Project name" value={item.name} onChange={(name) => update({ name })} error={err(`${p}.name`)} />
              <TextField label="Your role" value={item.role} onChange={(role) => update({ role })} error={err(`${p}.role`)} />
              <TextField label="URL" value={item.url} onChange={(url) => update({ url })} error={err(`${p}.url`)} placeholder="https://" />
              <div className="grid grid-cols-2 gap-3">
                <DateField label="Start date" value={item.start_date} onChange={(start_date) => update({ start_date })} error={err(`${p}.start_date`)} />
                <DateField label="End date" value={item.end_date} onChange={(end_date) => update({ end_date })} error={err(`${p}.end_date`)} />
              </div>
              <AreaField className="sm:col-span-2" label="Description" value={item.description} onChange={(description) => update({ description })} error={err(`${p}.description`)} />
              <div className="sm:col-span-2">
                <ChipInput label="Skills used" values={item.skills ?? []} onChange={(skills) => update({ skills })} error={err(`${p}.skills`)} />
              </div>
            </>
          )
        }}
      </Repeatable>

      <Repeatable title="Languages" noun="language" items={facts.languages} make={newLanguage} onChange={(languages) => setFacts({ languages })}>
        {(item, i, update) => (
          <>
            <TextField label="Language" value={item.language} onChange={(language) => update({ language })} error={err(`facts.languages.${i}.language`)} />
            <TextField label="Level" value={item.level} onChange={(level) => update({ level })} error={err(`facts.languages.${i}.level`)} placeholder="e.g. native, B2" />
          </>
        )}
      </Repeatable>

      <Repeatable title="Skills" noun="skill" items={facts.skills} make={newSkill} onChange={(skills) => setFacts({ skills })}>
        {(item, i, update) => (
          <>
            <TextField label="Skill" value={item.name} onChange={(name) => update({ name })} error={err(`facts.skills.${i}.name`)} />
            <div className="grid grid-cols-2 gap-3">
              <TextField label="Level" value={item.level} onChange={(level) => update({ level })} error={err(`facts.skills.${i}.level`)} />
              <TextField label="Years" value={item.years == null ? '' : String(item.years)} onChange={(years) => update({ years: optionalNumber(years) })} error={err(`facts.skills.${i}.years`)} />
            </div>
          </>
        )}
      </Repeatable>

      <div className="sticky bottom-0 -mx-4 flex items-center gap-3 border-t border-border bg-background px-4 py-3 sm:-mx-6 sm:px-6">
        <Button type="submit" disabled={save.isPending || !dirty}>{save.isPending ? 'Saving…' : 'Save profile'}</Button>
        <Button variant="ghost" disabled={!dirty || save.isPending} onClick={() => { setForm(toForm(profile)); save.reset() }}>Discard changes</Button>
        {dirty && <span className="text-meta text-muted-foreground" role="status">Unsaved changes</span>}
      </div>

      {blocker.state === 'blocked' && (
        <div role="alertdialog" aria-labelledby="leave-title" className="fixed inset-x-4 bottom-20 z-50 mx-auto max-w-md space-y-3 rounded-xl border border-border bg-popover p-4 shadow-overlay">
          <h2 id="leave-title" className="text-base font-semibold">Leave without saving?</h2>
          <p className="text-sm text-muted-foreground">Your profile changes have not been saved.</p>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => blocker.reset()}>Keep editing</Button>
            <Button variant="danger" onClick={() => blocker.proceed()}>Leave</Button>
          </div>
        </div>
      )}
    </form>
  )
}

export default function ProfilePage() {
  const profile = useProfile()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') === 'cv' ? 'cv' : 'facts'
  const tabs = [
    { id: 'facts', label: 'Profile' },
    { id: 'cv', label: 'CV' },
  ] as const
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <PageHeader title="My Profile" description="CV facts and job preferences. Only what you enter and save is stored." />
      <div role="tablist" aria-label="Profile sections" className="flex gap-1 border-b border-border">
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            type="button"
            id={`tab-${t.id}`}
            aria-selected={tab === t.id}
            aria-controls={`panel-${t.id}`}
            onClick={() => setParams(t.id === 'cv' ? { tab: 'cv' } : {}, { replace: true })}
            className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${tab === t.id ? 'border-primary text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground'}`}
          >
            {t.label}
          </button>
        ))}
      </div>
      {tab === 'cv' ? (
        <div role="tabpanel" id="panel-cv" aria-labelledby="tab-cv"><CvSection /></div>
      ) : (
        <div role="tabpanel" id="panel-facts" aria-labelledby="tab-facts" className="space-y-4">
          {profile.isPending && <p role="status" className="text-sm text-muted-foreground">Loading profile…</p>}
          {profile.isError && <p role="alert" className="text-sm text-destructive">Could not load your profile.</p>}
          {profile.data && <ProfileEditor key={profile.data.updated_at} profile={profile.data} />}
          {profile.data && <Versions />}
        </div>
      )}
    </div>
  )
}
