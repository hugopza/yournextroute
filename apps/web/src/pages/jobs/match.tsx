import { Link } from 'react-router'
import type { Schemas } from '@/api/client'
import { Pill, type Tone } from '@/components/StatusPill'

type Match = Schemas['Match']

const labelTone: Record<Match['label'], Tone> = {
  strong: 'positive',
  good: 'info',
  stretch: 'warning',
  low: 'negative',
  unknown: 'neutral',
}

const labelText: Record<Match['label'], string> = {
  strong: 'Strong',
  good: 'Good',
  stretch: 'Stretch',
  low: 'Low',
  unknown: 'Not scored',
}

/** Score pill: the label text is always rendered, colour is only a hint. */
export function MatchPill({ match }: { match: Match | null | undefined }) {
  if (!match) return <span className="text-muted-foreground">—</span>
  return (
    <Pill tone={labelTone[match.label]} title="Compatibility with your profile, not a hiring probability">
      {labelText[match.label]}
      {match.score !== null && ` ${match.score}`}
    </Pill>
  )
}

function Bullets({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null
  return (
    <div>
      <h4 className="text-meta font-medium text-muted-foreground">{title}</h4>
      <ul className="list-disc space-y-0.5 pl-5 text-sm">
        {items.map((item) => <li key={item}>{item}</li>)}
      </ul>
    </div>
  )
}

export function MatchPanel({ match }: { match: Match | null | undefined }) {
  if (!match) return null
  const known = match.dimensions.filter((dimension) => dimension.score !== null).length
  return (
    <section aria-label="Why this match" className="space-y-2 rounded-md border border-border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">Why this match</h3>
        <MatchPill match={match} />
        {match.score !== null && (
          <span className="text-meta text-muted-foreground">
            {match.confidence} confidence, based on {known} of {match.dimensions.length} dimensions
          </span>
        )}
      </div>

      {match.profile_empty && (
        <p className="text-sm">
          Your profile is empty, so jobs cannot be compared yet.{' '}
          <Link to="/profile" className="text-primary hover:underline">Add skills and preferences in My Profile</Link>.
        </p>
      )}

      {match.hard_flags.length > 0 && (
        <div role="note" aria-label="Hard flags" className="rounded-md bg-tone-negative px-2 py-1 text-sm text-tone-negative-foreground">
          <ul className="space-y-0.5">
            {match.hard_flags.map((flag) => (
              <li key={flag.message}>
                {flag.message}
                {flag.quote && <span className="text-meta"> — “{flag.quote}”</span>}
              </li>
            ))}
          </ul>
        </div>
      )}

      <Bullets title="Strengths" items={match.strengths} />
      <Bullets title="Gaps" items={match.gaps} />

      <p className="text-meta text-muted-foreground">
        Compatibility score based on fixed rules, not a probability of being hired.
      </p>
    </section>
  )
}
