import { BellRing } from 'lucide-react'
import type { ApplicationChannel, ApplicationStatusValue } from '@/api/hooks'
import { Pill } from '@/components/StatusPill'
import { SelectInput } from '@/components/ui/controls'
import { channels, originLabel, statusLabel, statusOrder } from '@/lib/applications'
import type { Schemas } from '@/api/client'

export function ChannelIcons({ values }: { values: ApplicationChannel[] }) {
  if (values.length === 0) return <span className="text-muted-foreground">—</span>
  return (
    <ul className="flex items-center gap-1.5" aria-label="Channels">
      {values.map((value) => {
        const channel = channels.find((c) => c.value === value)
        if (!channel) return null
        const Icon = channel.icon
        return (
          <li key={value} title={channel.label} className="text-muted-foreground">
            <Icon className="size-3.5" strokeWidth={1.75} aria-hidden="true" />
            <span className="sr-only">{channel.label}</span>
          </li>
        )
      })}
    </ul>
  )
}

/** A follow-up is an action, not a status, so it is a warning badge next to the status. */
export function FollowUpBadge({ due }: { due: boolean }) {
  if (!due) return null
  return (
    <Pill tone="warning" icon={BellRing}>
      Follow-up due
    </Pill>
  )
}

export function OriginBadge({ origin }: { origin: Schemas['EventOut']['origin'] }) {
  return <Pill tone={origin === 'ai' ? 'ai' : 'neutral'}>{originLabel[origin]}</Pill>
}

type StatusSelectProps = {
  value: ApplicationStatusValue
  /** Names the application for screen readers, e.g. "Example Labs". */
  name: string
  onChange: (status: ApplicationStatusValue) => void
  disabled?: boolean
  className?: string
}

/** Non-drag way to change status; works with keyboard and touch. */
export function StatusSelect({ value, name, onChange, disabled, className }: StatusSelectProps) {
  return (
    <SelectInput
      aria-label={`Status of ${name}`}
      value={value}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value as ApplicationStatusValue)}
      className={className ?? 'h-7 w-auto text-meta'}
      onClick={(event) => event.stopPropagation()}
      onKeyDown={(event) => event.stopPropagation()}
    >
      {statusOrder.map((status) => (
        <option key={status} value={status}>
          {statusLabel(status)}
        </option>
      ))}
    </SelectInput>
  )
}
