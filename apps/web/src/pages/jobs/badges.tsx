import { Bookmark, EyeOff } from 'lucide-react'
import { Pill } from '@/components/StatusPill'

export function StateBadge({ state }: { state: 'new' | 'saved' | 'dismissed' }) {
  if (state === 'saved') return <Pill tone="info" icon={Bookmark}>Saved</Pill>
  if (state === 'dismissed') return <Pill tone="neutral" icon={EyeOff}>Dismissed</Pill>
  return null
}

/** Seniority is a hint inferred from the title, never a fact. */
export function SeniorityHint({ value }: { value: string | null }) {
  if (!value) return <span className="text-muted-foreground">—</span>
  return <span title="Hint inferred from the posting; may be wrong" className="capitalize">{value}</span>
}
