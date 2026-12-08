import { Globe, Link2, Mail, MoreHorizontal, type LucideIcon } from 'lucide-react'
import type { ApplicationChannel, ApplicationStatusValue } from '@/api/hooks'
import type { Schemas } from '@/api/client'
import type { ApplicationStatus } from '@/lib/statuses'

export type ApplicationSummary = Schemas['ApplicationSummary']
export type EventOut = Schemas['EventOut']

export const statusOrder: ApplicationStatusValue[] = [
  'saved', 'preparing', 'sent', 'replied', 'interview', 'offer', 'rejected', 'withdrawn', 'closed',
]
export const openColumns: ApplicationStatusValue[] = ['saved', 'preparing', 'sent', 'replied', 'interview', 'offer']
export const closedStatuses: ApplicationStatusValue[] = ['rejected', 'withdrawn', 'closed']

/** The API uses lower-case slugs; the UI shows (and StatusPill expects) capitalised labels. */
export function statusLabel(status: ApplicationStatusValue): ApplicationStatus {
  return (status.charAt(0).toUpperCase() + status.slice(1)) as ApplicationStatus
}

export const channels: { value: ApplicationChannel; label: string; icon: LucideIcon }[] = [
  { value: 'email', label: 'Email', icon: Mail },
  { value: 'linkedin', label: 'LinkedIn', icon: Link2 },
  { value: 'web', label: 'Company site', icon: Globe },
  { value: 'other', label: 'Other', icon: MoreHorizontal },
]

export const channelLabel = (value: ApplicationChannel) => channels.find((c) => c.value === value)?.label ?? value

export const originLabel: Record<EventOut['origin'], string> = {
  manual: 'Manual',
  gmail: 'Gmail',
  ai: 'AI',
  system: 'System',
}

export function roleLabel(app: { title: string | null; job: { title: string } | null; kind: 'posted' | 'spontaneous' }): string {
  return app.job?.title ?? app.title ?? (app.kind === 'spontaneous' ? 'Spontaneous' : 'Untitled role')
}

/** Short relative time ("3d ago"); absolute dates belong in a title attribute. */
export function formatRelative(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return '—'
  const time = new Date(iso).getTime()
  if (Number.isNaN(time)) return '—'
  const seconds = Math.round((now - time) / 1000)
  const abs = Math.abs(seconds)
  if (abs < 60) return seconds >= 0 ? 'just now' : 'in under 1 min'
  const [amount, unit] = abs < 3600 ? [Math.round(abs / 60), 'min'] : abs < 86400 ? [Math.round(abs / 3600), 'h'] : [Math.round(abs / 86400), 'd']
  return seconds >= 0 ? `${amount}${unit} ago` : `in ${amount}${unit}`
}

export function eventSummary(event: EventOut): string {
  const text = (key: string) => {
    const value = event.payload[key]
    return typeof value === 'string' && value ? value : null
  }
  const channel = event.channel ? ` via ${channelLabel(event.channel)}` : ''
  switch (event.type) {
    case 'created':
      return 'Application created'
    case 'status_changed':
      return `Status ${event.from_status ? statusLabel(event.from_status) : '—'} → ${event.to_status ? statusLabel(event.to_status) : '—'}`
    case 'sent':
      return `Sent${channel}`
    case 'reply_human':
      return `Reply received${channel}${text('text') ? `: ${text('text')}` : ''}`
    case 'reply_auto':
      return 'Automatic acknowledgement (not counted as a reply)'
    case 'bounce':
      return `Delivery failure${channel}`
    case 'interview_scheduled': {
      const when = text('scheduled_at')
      return `Interview scheduled${when ? ` for ${new Date(when).toLocaleString('en-IE', { dateStyle: 'medium', timeStyle: 'short' })}` : ''}`
    }
    case 'note':
      return text('text') ?? text('note') ?? 'Note'
    case 'follow_up_due':
      return 'Follow-up due'
    case 'contact_added':
      return 'Contact added'
    case 'contact_removed':
      return 'Contact removed'
    case 'reverted':
      return 'Earlier change undone'
  }
}

const lastUsedKey = 'yournextroute-log-sent-defaults'

type LastUsed = { channel?: ApplicationChannel; cvLabel?: string }

export function readLastUsed(): LastUsed {
  try {
    return JSON.parse(window.localStorage.getItem(lastUsedKey) ?? '{}') as LastUsed
  } catch {
    return {}
  }
}

export function saveLastUsed(value: LastUsed) {
  try {
    window.localStorage.setItem(lastUsedKey, JSON.stringify(value))
  } catch {
    // Defaults are a convenience only.
  }
}

/**
 * Only a single contact that is verified with high (or unstated) confidence is preselected.
 * Inferred, unverified and low-confidence contacts are never ticked for the user.
 */
export function defaultContactIds(contacts: Schemas['ContactOut'][]): string[] {
  const safe = contacts.filter((c) => c.verification === 'verified' && (c.confidence === null || c.confidence === 'high'))
  return safe.length === 1 ? [safe[0].id] : []
}
