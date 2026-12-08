import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { applicationStatuses, type ApplicationStatus } from '@/lib/statuses'
import { cn } from '@/lib/utils'

export type Tone = 'neutral' | 'info' | 'positive' | 'warning' | 'negative' | 'ai'

const toneClasses: Record<Tone, string> = {
  neutral: 'bg-tone-neutral text-tone-neutral-foreground',
  info: 'bg-tone-info text-tone-info-foreground',
  positive: 'bg-tone-positive text-tone-positive-foreground',
  warning: 'bg-tone-warning text-tone-warning-foreground',
  negative: 'bg-tone-negative text-tone-negative-foreground',
  ai: 'bg-tone-ai text-tone-ai-foreground',
}

type PillProps = {
  tone: Tone
  icon?: LucideIcon
  children: ReactNode
  className?: string
  /** Suggested (AI-proposed) values use a dashed outline. */
  dashed?: boolean
  title?: string
}

/** 20px pill: text label is always rendered; icon is decorative. */
export function Pill({ tone, icon: Icon, children, className, dashed, title }: PillProps) {
  return (
    <span
      title={title}
      className={cn(
        'inline-flex h-5 items-center gap-1 whitespace-nowrap rounded-full px-2 text-meta font-medium',
        toneClasses[tone],
        dashed && 'border border-dashed border-current',
        className,
      )}
    >
      {Icon && <Icon className="size-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />}
      {children}
    </span>
  )
}

export function StatusPill({ status, className }: { status: ApplicationStatus; className?: string }) {
  const { tone, icon } = applicationStatuses[status]
  return (
    <Pill tone={tone} icon={icon} className={cn(status === 'Offer' && 'font-semibold', className)}>
      {status}
    </Pill>
  )
}
