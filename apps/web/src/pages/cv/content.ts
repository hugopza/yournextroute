import type { Schemas } from '@/api/client'

export type CvContent = Schemas['ResumeContent']

const withoutBlank = <T extends { text: string }>(items: T[]) => items.filter((item) => item.text.trim() !== '')

/** Normalises text-area edits before they are sent to the API. */
export function cleanContent(content: CvContent): CvContent {
  return {
    ...content,
    work: content.work.map((w) => ({ ...w, highlights: withoutBlank(w.highlights) })),
    education: content.education.map((e) => ({ ...e, highlights: e.highlights ? withoutBlank(e.highlights) : e.highlights })),
    projects: content.projects.map((p) => ({ ...p, highlights: p.highlights ? withoutBlank(p.highlights) : p.highlights })),
  } as CvContent
}
