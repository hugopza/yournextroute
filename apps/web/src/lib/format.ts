const dateFmt = new Intl.DateTimeFormat('en-IE', { day: 'numeric', month: 'short', year: 'numeric' })
const dateTimeFmt = new Intl.DateTimeFormat('en-IE', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? '—' : dateFmt.format(date)
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? '—' : dateTimeFmt.format(date)
}

/** Only http(s) links are ever rendered as hrefs (job and company URLs are untrusted data). */
export function safeHref(url: string | null | undefined): string | null {
  if (!url) return null
  try {
    const parsed = new URL(url)
    return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? parsed.href : null
  } catch {
    return null
  }
}

/**
 * Description is shown as plain text only. We prefer the API's plain-text field and, when only
 * the sanitised HTML exists, flatten it to text through an inert DOM parse. HTML is never injected.
 */
export function descriptionText(job: { description_text: string | null; description_html_safe: string | null }): string | null {
  if (job.description_text) return job.description_text
  if (!job.description_html_safe) return null
  const doc = new DOMParser().parseFromString(job.description_html_safe, 'text/html')
  return doc.body.textContent?.trim() || null
}
