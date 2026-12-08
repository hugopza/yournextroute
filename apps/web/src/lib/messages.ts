import type { ApplicationChannel, MessageChannel } from '@/api/hooks'

export const INVITE_DEFAULT_MAX = 200
export const INVITE_HARD_MAX = 300

export const messageChannels: { value: MessageChannel; label: string }[] = [
  { value: 'email', label: 'Email' },
  { value: 'linkedin_invite', label: 'LinkedIn invite' },
  { value: 'linkedin_message', label: 'LinkedIn message' },
  { value: 'follow_up', label: 'Follow-up' },
]

export const hasSubject = (channel: MessageChannel) => channel === 'email' || channel === 'follow_up'

/** The application channel a message channel is logged under. */
export function loggedChannel(channel: MessageChannel): ApplicationChannel {
  return channel === 'linkedin_invite' || channel === 'linkedin_message' ? 'linkedin' : 'email'
}

const PLACEHOLDER = /\[[^[\]\n]{1,80}\]/g

/** `[specific thing...]` markers the user still has to fill in. */
export function findPlaceholders(text: string): string[] {
  return [...new Set(text.match(PLACEHOLDER) ?? [])]
}

/** Splits text into plain and placeholder parts so placeholders can be highlighted. */
export function splitPlaceholders(text: string): { text: string; placeholder: boolean }[] {
  const parts: { text: string; placeholder: boolean }[] = []
  let last = 0
  for (const match of text.matchAll(PLACEHOLDER)) {
    if (match.index > last) parts.push({ text: text.slice(last, match.index), placeholder: false })
    parts.push({ text: match[0], placeholder: true })
    last = match.index + match[0].length
  }
  if (last < text.length) parts.push({ text: text.slice(last), placeholder: false })
  return parts
}

/** mailto: link; the app never sends email itself. */
export function mailtoHref(to: string | null | undefined, subject: string, body: string): string {
  const query = [subject ? `subject=${encodeURIComponent(subject)}` : '', `body=${encodeURIComponent(body)}`]
    .filter(Boolean)
    .join('&')
  return `mailto:${to ? encodeURIComponent(to).replace(/%40/g, '@') : ''}?${query}`
}
