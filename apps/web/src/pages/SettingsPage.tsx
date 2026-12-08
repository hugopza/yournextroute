import { useState } from 'react'
import { fieldErrors } from '@/api/client'
import { useChangePassword, useSettings, useUpdateSettings } from '@/api/hooks'
import { ApiError } from '@/api/client'
import { PageHeader } from '@/components/PageHeader'
import { Button, Field, SelectInput, TextInput } from '@/components/ui/controls'
import { setTheme, themes, type Theme } from '@/lib/theme'
import { toastError, toastSuccess } from '@/lib/toast'
import type { Schemas } from '@/api/client'

const MICRO = 1_000_000

function SettingsForm({ settings }: { settings: Schemas['SettingsOut'] }) {
  const update = useUpdateSettings()
  const [theme, setThemeValue] = useState<Theme>(settings.theme)
  const [followup, setFollowup] = useState(String(settings.followup_days))
  const [interval, setInterval] = useState(String(settings.sync_interval_hours))
  const [aiEnabled, setAiEnabled] = useState(settings.ai_enabled)
  const [budget, setBudget] = useState(String(settings.ai_monthly_budget_microusd / MICRO))
  const errors = fieldErrors(update.error)

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    update.mutate(
      {
        theme,
        followup_days: Number(followup),
        sync_interval_hours: Number(interval),
        ai_enabled: aiEnabled,
        ai_monthly_budget_microusd: Math.round(Number(budget) * MICRO),
      },
      {
        onSuccess: (saved) => {
          setTheme(saved.theme)
          toastSuccess('Settings saved')
        },
        onError: (error) => {
          if (Object.keys(fieldErrors(error)).length === 0) toastError('Could not save settings', 'Try again in a moment.')
        },
      },
    )
  }

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <section className="space-y-3 rounded-lg border border-border p-4">
        <h2 className="text-base font-semibold leading-6">Appearance</h2>
        <Field label="Theme" error={errors.theme}>
          {(a11y) => (
            <SelectInput {...a11y} value={theme} onChange={(e) => { setThemeValue(e.target.value as Theme); setTheme(e.target.value as Theme) }}>
              {Object.entries(themes).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </SelectInput>
          )}
        </Field>
      </section>

      <section className="space-y-3 rounded-lg border border-border p-4">
        <h2 className="text-base font-semibold leading-6">Sync and follow-ups</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Sync interval (hours)" error={errors.sync_interval_hours} hint="1 to 168. Sync runs only while the app is open.">
            {(a11y) => <TextInput {...a11y} type="number" min={1} max={168} value={interval} onChange={(e) => setInterval(e.target.value)} />}
          </Field>
          <Field label="Follow-up after (days)" error={errors.followup_days} hint="1 to 90">
            {(a11y) => <TextInput {...a11y} type="number" min={1} max={90} value={followup} onChange={(e) => setFollowup(e.target.value)} />}
          </Field>
        </div>
      </section>

      <section className="space-y-3 rounded-lg border border-border p-4">
        <h2 className="text-base font-semibold leading-6">AI assistance</h2>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" className="size-4 accent-primary" checked={aiEnabled} onChange={(e) => setAiEnabled(e.target.checked)} />
          Enable AI suggestions
        </label>
        <Field label="Monthly AI budget (USD)" error={errors.ai_monthly_budget_microusd} hint="0 blocks paid AI calls.">
          {(a11y) => <TextInput {...a11y} type="number" min={0} step="0.01" value={budget} onChange={(e) => setBudget(e.target.value)} />}
        </Field>
      </section>

      <Button type="submit" disabled={update.isPending}>{update.isPending ? 'Saving…' : 'Save settings'}</Button>
    </form>
  )
}

const MIN_PASSWORD_LENGTH = 10

function PasswordForm() {
  const change = useChangePassword()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [touched, setTouched] = useState(false)
  const server = fieldErrors(change.error)
  const wrongCurrent = change.error instanceof ApiError && change.error.status === 400
  const errors = {
    current: wrongCurrent ? 'Current password is incorrect.' : server.current_password,
    next: touched && next.length < MIN_PASSWORD_LENGTH ? `Use at least ${MIN_PASSWORD_LENGTH} characters.` : server.new_password,
    confirm: touched && confirm !== next ? 'Passwords do not match.' : undefined,
  }

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    setTouched(true)
    if (next.length < MIN_PASSWORD_LENGTH || confirm !== next) return
    change.mutate(
      { current_password: current, new_password: next },
      {
        onSuccess: () => {
          setCurrent(''); setNext(''); setConfirm(''); setTouched(false)
          toastSuccess('Password changed', 'Other sessions were signed out.')
        },
        onError: (error) => {
          if (error instanceof ApiError && error.status === 429) toastError('Too many attempts', 'Wait a few minutes and try again.')
        },
      },
    )
  }

  return (
    <form onSubmit={submit} className="space-y-3 rounded-lg border border-border p-4" noValidate aria-label="Change password">
      <h2 className="text-base font-semibold leading-6">Password</h2>
      <Field label="Current password" error={errors.current}>
        {(a11y) => <TextInput {...a11y} type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />}
      </Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="New password" error={errors.next} hint={`At least ${MIN_PASSWORD_LENGTH} characters.`}>
          {(a11y) => <TextInput {...a11y} type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />}
        </Field>
        <Field label="Confirm new password" error={errors.confirm}>
          {(a11y) => <TextInput {...a11y} type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} />}
        </Field>
      </div>
      <Button type="submit" disabled={change.isPending || !current || !next}>{change.isPending ? 'Changing…' : 'Change password'}</Button>
    </form>
  )
}

export default function SettingsPage() {
  const settings = useSettings()
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <PageHeader title="Settings" description="Appearance, sync and AI preferences." />
      {settings.isPending && <p role="status" className="text-sm text-muted-foreground">Loading settings…</p>}
      {settings.isError && <p role="alert" className="text-sm text-destructive">Could not load settings.</p>}
      {settings.data && <SettingsForm key={settings.data.updated_at} settings={settings.data} />}
      <PasswordForm />
    </div>
  )
}
