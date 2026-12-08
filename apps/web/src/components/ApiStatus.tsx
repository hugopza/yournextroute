import { useEffect, useState } from 'react'
import { fetchHealth } from '@/lib/api'
import { cn } from '@/lib/utils'

const states = {
  checking: { label: 'Checking API…', color: 'bg-muted-foreground' },
  online: { label: 'API online', color: 'bg-status-online' },
  unavailable: { label: 'API unavailable', color: 'bg-status-unavailable' },
} as const

export function ApiStatus({ compact = false }: { compact?: boolean }) {
  const [status, setStatus] = useState<keyof typeof states>('checking')

  useEffect(() => {
    const controller = new AbortController()

    void fetchHealth(controller.signal).then(
      () => {
        if (!controller.signal.aborted) setStatus('online')
      },
      () => {
        if (!controller.signal.aborted) setStatus('unavailable')
      },
    )

    return () => controller.abort()
  }, [])

  const { label, color } = states[status]

  return (
    <p role="status" title={label} className="flex items-center gap-2 text-meta text-muted-foreground">
      <span className={cn('size-2 shrink-0 rounded-full', color)} aria-hidden="true" />
      <span className={cn(compact && 'sr-only')}>{label}</span>
    </p>
  )
}
