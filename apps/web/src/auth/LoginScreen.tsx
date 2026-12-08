import { useState, type FormEvent } from 'react'
import { ApiError } from '@/api/client'
import { useLogin } from '@/api/hooks'
import { Button, Field, TextInput } from '@/components/ui/controls'
import { AuthLayout } from './AuthLayout'

/** Never says whether the email exists: every failure reads the same, except throttling. */
function loginMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 429) return 'Too many attempts. Wait a few minutes and try again.'
  if (error instanceof ApiError && (error.status === 401 || error.status === 422)) return 'Incorrect email or password.'
  return 'Could not sign in. Check that the API is running and try again.'
}

export function LoginScreen() {
  const login = useLogin()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')

  const submit = (event: FormEvent) => {
    event.preventDefault()
    login.mutate({ email: email.trim(), password })
  }

  return (
    <AuthLayout title="Sign in" description="Sign in to your local yourNextRoute workspace.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        {login.isError && (
          <p role="alert" className="rounded-md bg-tone-negative px-3 py-2 text-sm text-tone-negative-foreground">
            {loginMessage(login.error)}
          </p>
        )}
        <Field label="Email">
          {(a11y) => (
            <TextInput {...a11y} type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
          )}
        </Field>
        <Field label="Password">
          {(a11y) => (
            <TextInput {...a11y} type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          )}
        </Field>
        <Button type="submit" className="w-full" disabled={login.isPending || !email || !password}>
          {login.isPending ? 'Signing in…' : 'Sign in'}
        </Button>
      </form>
    </AuthLayout>
  )
}
