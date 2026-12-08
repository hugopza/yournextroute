import { useMemo, type ReactNode } from 'react'
import { useAuthStatus, useLogout, useMe } from '@/api/hooks'
import { Button } from '@/components/ui/controls'
import { AuthContext } from './context'
import { LoginScreen } from './LoginScreen'
import { SetupScreen } from './SetupScreen'

function Centered({ children }: { children: ReactNode }) {
  return <main className="grid min-h-dvh place-items-center bg-background p-4 text-sm text-muted-foreground">{children}</main>
}

/** Route guard: renders children only with a valid session. */
export function AuthGate({ children }: { children: ReactNode }) {
  const status = useAuthStatus()
  const setupRequired = status.data?.setup_required === true
  const me = useMe(status.isSuccess && !setupRequired)
  const logout = useLogout()
  const user = me.data ?? null
  const value = useMemo(() => (user ? { user, logout: () => logout.mutate() } : null), [user, logout])

  if (status.isError) {
    return (
      <Centered>
        <div className="space-y-3 text-center" role="alert">
          <p>Cannot reach the yourNextRoute API. Make sure it is running.</p>
          <Button variant="secondary" onClick={() => void status.refetch()}>Retry</Button>
        </div>
      </Centered>
    )
  }
  if (status.isPending) return <Centered><p role="status">Loading…</p></Centered>
  if (setupRequired) return <SetupScreen />
  if (me.isError) {
    return (
      <Centered>
        <div className="space-y-3 text-center" role="alert">
          <p>Something went wrong while checking your session.</p>
          <Button variant="secondary" onClick={() => void me.refetch()}>Retry</Button>
        </div>
      </Centered>
    )
  }
  if (me.isPending) return <Centered><p role="status">Loading…</p></Centered>
  if (!value) return <LoginScreen />
  return <AuthContext value={value}>{children}</AuthContext>
}
