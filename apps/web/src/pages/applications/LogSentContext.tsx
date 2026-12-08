import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react'
import { LogSentDialog, type LogSentOptions } from '@/pages/applications/LogSentDialog'

type OpenLogSent = (options?: LogSentOptions) => void

const LogSentContext = createContext<OpenLogSent | null>(null)

/** Lets the command palette, drawers and the Overview open the same Log sent dialog. */
export function LogSentProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<{ options: LogSentOptions; key: number } | null>(null)
  const open = useCallback<OpenLogSent>((options = {}) => setState((s) => ({ options, key: (s?.key ?? 0) + 1 })), [])
  const close = useCallback(() => setState(null), [])
  const value = useMemo(() => open, [open])
  return (
    <LogSentContext.Provider value={value}>
      {children}
      {/* A new key per open gives each dialog its own idempotency key and fresh defaults. */}
      {state && <LogSentDialog key={state.key} options={state.options} onClose={close} />}
    </LogSentContext.Provider>
  )
}

// eslint-disable-next-line react-refresh/only-export-components
export function useLogSentDialog(): OpenLogSent {
  const open = useContext(LogSentContext)
  if (!open) throw new Error('useLogSentDialog must be used inside LogSentProvider')
  return open
}
