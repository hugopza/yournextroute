import type { Schemas } from '@/api/client'

/** Fictional data only. */
export const exampleLabs = { id: '00000000-0000-4000-8000-0000000000c1', name: 'Example Labs' }

export function appSummary(overrides: Partial<Schemas['ApplicationSummary']> = {}): Schemas['ApplicationSummary'] {
  return {
    id: '00000000-0000-4000-8000-0000000000a1',
    resume_version_id: null,
    company: exampleLabs,
    job: { id: '00000000-0000-4000-8000-0000000000b1', title: 'Junior Backend Engineer', status: 'open', canonical_url: 'https://example.test/jobs/1' },
    kind: 'posted',
    title: 'Junior Backend Engineer',
    status: 'saved',
    status_origin: 'manual',
    channels: ['email'],
    cv_label: null,
    applied_at: null,
    last_human_reply_at: null,
    last_activity_at: new Date(Date.now() - 2 * 86400_000).toISOString(),
    contacts_count: 0,
    open_follow_up: null,
    follow_up_due: false,
    created_at: '2026-12-01T10:00:00Z',
    updated_at: '2026-12-01T10:00:00Z',
    ...overrides,
  }
}

const statuses = ['saved', 'preparing', 'sent', 'replied', 'interview', 'offer', 'rejected', 'withdrawn', 'closed'] as const

export function board(items: Schemas['ApplicationSummary'][]): Schemas['Board'] {
  return {
    columns: statuses.map((status) => {
      const inColumn = items.filter((item) => item.status === status)
      return { status, count: inColumn.length, items: inColumn }
    }),
  }
}

export function event(overrides: Partial<Schemas['EventOut']> = {}): Schemas['EventOut'] {
  return {
    id: '00000000-0000-4000-8000-0000000000e1',
    resume_version_id: null,
    type: 'note',
    origin: 'manual',
    channel: null,
    from_status: null,
    to_status: null,
    payload: {},
    explanation: null,
    occurred_at: '2026-12-02T10:00:00Z',
    recorded_at: '2026-12-02T10:00:00Z',
    reverts_event_id: null,
    reverted_by_event_id: null,
    reversible: true,
    ...overrides,
  }
}

export function appDetail(overrides: Partial<Schemas['ApplicationDetail']> = {}): Schemas['ApplicationDetail'] {
  return {
    ...appSummary(),
    notes: null,
    contacts: [],
    events: [],
    follow_ups: [],
    other_active_at_company: 0,
    ...overrides,
  }
}

export function contact(overrides: Partial<Schemas['ContactOut']> = {}): Schemas['ContactOut'] {
  return {
    id: '00000000-0000-4000-8000-0000000000d1',
    company_id: exampleLabs.id,
    kind: 'person',
    name: 'Sam Example',
    role: 'Engineering Manager',
    email: 'sam@example.test',
    profile_url: null,
    verification: 'verified',
    confidence: 'high',
    source_url: null,
    verified_at: null,
    notes: null,
    created_at: '2026-12-01T10:00:00Z',
    updated_at: '2026-12-01T10:00:00Z',
    ...overrides,
  }
}

export const emptyOverview: Schemas['Overview'] = {
  period: { name: '7d', start: '2026-12-01T00:00:00Z', end: '2026-12-08T00:00:00Z', previous_start: '2026-11-24T00:00:00Z', previous_end: '2026-12-01T00:00:00Z' },
  metrics: {
    new_opportunities: { current: 0, previous: 0 },
    applications_sent: { current: 0, previous: 0 },
    human_replies: { current: 0, previous: 0 },
    interviews: { current: 0, previous: 0 },
    companies_contacted: { current: 0, previous: 0 },
  },
  pipeline: {},
  pending_actions: [],
  sync: { last_sync_at: null, last_success_at: null, sources_total: 0, failing_sources: [] },
}
