import { Lock } from 'lucide-react'
import { Pill } from '@/components/StatusPill'
import { formatDate } from '@/lib/format'
import { kindLabel, type VersionSummary } from '@/pages/cv/versionUtils'

export function KindBadge({ kind }: { kind: VersionSummary['kind'] }) {
  return <Pill tone={kind === 'tailored' ? 'ai' : 'neutral'}>{kindLabel[kind]}</Pill>
}

/** Sent versions are frozen; the badge says since when. */
export function LockedBadge({ lockedAt }: { lockedAt: string | null }) {
  if (!lockedAt) return null
  return (
    <Pill tone="warning" icon={Lock} title="Sent versions cannot be edited. Restore it to work on a copy.">
      Sent on {formatDate(lockedAt)}
    </Pill>
  )
}
