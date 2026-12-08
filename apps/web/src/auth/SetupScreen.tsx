import { useState, type FormEvent } from 'react'
import { ApiError, fieldErrors } from '@/api/client'
import { useSetup } from '@/api/hooks'
import { Button, Field, TextInput } from '@/components/ui/controls'
import { AuthLayout } from './AuthLayout'

export const MIN_PASSWORD_LENGTH = 10

function timezone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  } catch {
    return 'UTC'
  }
}

export function SetupScreen() {
  const setup = useSetup()
  const [setupToken, setSetupToken] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [touched, setTouched] = useState(false)

  const server = fieldErrors(setup.error)
  const errors = {
    email: server.email,
    password:
      touched && password.length < MIN_PASSWORD_LENGTH
        ? `Use at least ${MIN_PASSWORD_LENGTH} characters.`
        : server.password,
    confirm: touched && confirm !== password ? 'Passwords do not match.' : undefined,
  }
  const blocked = Boolean(errors.password) || Boolean(errors.confirm)
  const badToken = setup.error instanceof ApiError && setup.error.status === 403
  const alreadyDone = setup.error instanceof ApiError && setup.error.status === 409
  const general = setup.isError && !Object.keys(server).length

  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTouched(true)
    if (password.length < MIN_PASSWORD_LENGTH || confirm !== password) return
    setup.mutate({
      email: email.trim(),
      password,
      display_name: displayName.trim() || null,
      timezone: timezone(),
      setup_token: setupToken.trim(),
    })
  }

  return (
    <AuthLayout
      title="Welcome to yourNextRoute"
      description="Create the owner account for this installation. Your data stays on this machine."
    >
      <form onSubmit={submit} className="space-y-4" noValidate>
        {general && (
          <p role="alert" className="rounded-md bg-tone-negative px-3 py-2 text-sm text-tone-negative-foreground">
            {badToken
              ? 'Invalid setup token. Copy it from the API console output.'
              : alreadyDone
                ? 'Setup has already been completed. Reload the page to sign in.'
                : 'Could not create the account. Check that the API is running and try again.'}
          </p>
        )}
        <Field label="Setup token" error={server.setup_token} hint="Printed in the API console when no account exists yet.">
          {(a11y) => <TextInput {...a11y} autoComplete="off" required value={setupToken} onChange={(e) => setSetupToken(e.target.value)} />}
        </Field>
        <Field label="Display name">
          {(a11y) => <TextInput {...a11y} autoComplete="name" value={displayName} onChange={(e) => setDisplayName(e.target.value)} />}
        </Field>
        <Field label="Email" error={errors.email}>
          {(a11y) => <TextInput {...a11y} type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />}
        </Field>
        <Field label="Password" error={errors.password} hint={`At least ${MIN_PASSWORD_LENGTH} characters.`}>
          {(a11y) => <TextInput {...a11y} type="password" autoComplete="new-password" required value={password} onChange={(e) => setPassword(e.target.value)} />}
        </Field>
        <Field label="Confirm password" error={errors.confirm}>
          {(a11y) => <TextInput {...a11y} type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} />}
        </Field>
        <Button type="submit" className="w-full" disabled={setup.isPending || !setupToken.trim() || !email || !password || (touched && blocked)}>
          {setup.isPending ? 'Creating account…' : 'Create account'}
        </Button>
      </form>
    </AuthLayout>
  )
}
