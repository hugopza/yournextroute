import { BadgeCheck, CircleDashed, Gauge, Globe, Sparkles } from 'lucide-react'
import { Pill, type Tone } from '@/components/StatusPill'

/** Where a record came from (job board, manual entry, ...). Always neutral. */
export function SourceBadge({ source }: { source: string }) {
  return (
    <Pill tone="neutral" icon={Globe} title={`Source: ${source}`}>
      {source}
    </Pill>
  )
}

export type Verification = 'Verified' | 'Unverified' | 'Inferred'

const verification = {
  Verified: { tone: 'positive', icon: BadgeCheck },
  Unverified: { tone: 'neutral', icon: CircleDashed },
  Inferred: { tone: 'warning', icon: Sparkles },
} as const satisfies Record<Verification, { tone: Tone; icon: typeof BadgeCheck }>

/** Unverified and inferred values must never look like verified ones. */
export function VerificationBadge({ value }: { value: Verification }) {
  const { tone, icon } = verification[value]
  return (
    <Pill tone={tone} icon={icon} dashed={value === 'Inferred'}>
      {value}
    </Pill>
  )
}

export type Confidence = 'High' | 'Medium' | 'Low'

const confidence = {
  High: 'positive',
  Medium: 'info',
  Low: 'neutral',
} as const satisfies Record<Confidence, Tone>

export function ConfidenceBadge({ level }: { level: Confidence }) {
  return (
    <Pill tone={confidence[level]} icon={Gauge}>
      {level} confidence
    </Pill>
  )
}
