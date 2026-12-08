import {
  Archive,
  BadgeCheck,
  Bookmark,
  CalendarClock,
  MessageSquare,
  PenLine,
  Send,
  Undo2,
  XCircle,
  type LucideIcon,
} from 'lucide-react'
import type { Tone } from '@/components/StatusPill'

export const applicationStatuses = {
  Saved: { tone: 'neutral', icon: Bookmark },
  Preparing: { tone: 'info', icon: PenLine },
  Sent: { tone: 'info', icon: Send },
  Replied: { tone: 'positive', icon: MessageSquare },
  Interview: { tone: 'positive', icon: CalendarClock },
  Offer: { tone: 'positive', icon: BadgeCheck },
  Rejected: { tone: 'negative', icon: XCircle },
  Withdrawn: { tone: 'neutral', icon: Undo2 },
  Closed: { tone: 'neutral', icon: Archive },
} as const satisfies Record<string, { tone: Tone; icon: LucideIcon }>

export type ApplicationStatus = keyof typeof applicationStatuses
