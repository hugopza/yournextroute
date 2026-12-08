import type { ReactNode } from 'react'
import type { Schemas } from '@/api/client'
import { Button, Field, TextArea, TextInput } from '@/components/ui/controls'

export type CvContent = Schemas['ResumeContent']
type Work = CvContent['work'][number]
type Education = CvContent['education'][number]
type Project = CvContent['projects'][number]
type Skill = CvContent['skills'][number]
type Language = CvContent['languages'][number]

const nullable = (value: string) => (value.trim() === '' ? null : value)

function Txt({
  label,
  value,
  onChange,
  readOnly,
  className,
}: {
  label: string
  value: string | null | undefined
  onChange: (value: string | null) => void
  readOnly: boolean
  className?: string
}) {
  return (
    <Field label={label} className={className}>
      {(a11y) => (
        <TextInput {...a11y} value={value ?? ''} readOnly={readOnly} onChange={(event) => onChange(nullable(event.target.value))} />
      )}
    </Field>
  )
}

function Group({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  return (
    <section aria-label={title} className="space-y-2">
      <h4 className="text-sm font-semibold">
        {title}
        {count !== undefined && <span className="font-normal text-muted-foreground"> ({count})</span>}
      </h4>
      {children}
    </section>
  )
}

function ItemCard({ label, onRemove, readOnly, children }: { label: string; onRemove: () => void; readOnly: boolean; children: ReactNode }) {
  return (
    <div className="space-y-2 rounded-md border border-border p-3">
      <div className="grid gap-2 sm:grid-cols-2">{children}</div>
      {!readOnly && (
        <Button variant="ghost" className="h-7 text-meta" aria-label={`Remove ${label}`} onClick={onRemove}>
          Remove
        </Button>
      )}
    </div>
  )
}

function Highlights({
  items,
  onChange,
  readOnly,
}: {
  items: { id?: string; text: string; hidden: boolean }[]
  onChange: (items: { id?: string; text: string; hidden: boolean }[]) => void
  readOnly: boolean
}) {
  return (
    <Field label="Highlights" hint="One bullet per line." className="sm:col-span-2">
      {(a11y) => (
        <TextArea
          {...a11y}
          readOnly={readOnly}
          value={items.map((item) => item.text).join('\n')}
          onChange={(event) =>
            onChange(
              event.target.value.split('\n').map((text, index) => ({
                id: items[index]?.id,
                text,
                hidden: items[index]?.hidden ?? false,
              })),
            )
          }
        />
      )}
    </Field>
  )
}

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

function replaceAt<T>(list: T[], index: number, next: T): T[] {
  return list.map((item, i) => (i === index ? next : item))
}

/** Structured editor (or read-only viewer) for a CV: basics plus one card per item. */
export function ContentEditor({
  content,
  onChange,
  readOnly = false,
}: {
  content: CvContent
  onChange: (content: CvContent) => void
  readOnly?: boolean
}) {
  const set = (patch: Partial<CvContent>) => onChange({ ...content, ...patch })
  const basics = content.basics
  const setBasics = (patch: Partial<CvContent['basics']>) => set({ basics: { ...basics, ...patch } })
  const remove = <K extends 'work' | 'education' | 'projects' | 'skills' | 'languages'>(key: K, index: number) =>
    set({ [key]: content[key].filter((_, i) => i !== index) } as Partial<CvContent>)

  return (
    <div className="space-y-4">
      <Group title="Basics">
        <div className="grid gap-2 sm:grid-cols-2">
          <Txt label="Name" value={basics.name} onChange={(name) => setBasics({ name })} readOnly={readOnly} />
          <Txt label="Headline" value={basics.label} onChange={(label) => setBasics({ label })} readOnly={readOnly} />
          <Txt label="Email" value={basics.email} onChange={(email) => setBasics({ email })} readOnly={readOnly} />
          <Txt label="Phone" value={basics.phone} onChange={(phone) => setBasics({ phone })} readOnly={readOnly} />
          <Txt label="Location" value={basics.location} onChange={(location) => setBasics({ location })} readOnly={readOnly} className="sm:col-span-2" />
          <Field label="Summary" className="sm:col-span-2">
            {(a11y) => (
              <TextArea {...a11y} readOnly={readOnly} value={basics.summary ?? ''} onChange={(event) => setBasics({ summary: nullable(event.target.value) })} />
            )}
          </Field>
        </div>
      </Group>

      <Group title="Work experience" count={content.work.length}>
        {content.work.map((item: Work, index) => (
          <ItemCard key={item.id} label={`work item ${index + 1}`} readOnly={readOnly} onRemove={() => remove('work', index)}>
            <Txt label="Position" value={item.position} readOnly={readOnly} onChange={(position) => set({ work: replaceAt(content.work, index, { ...item, position }) })} />
            <Txt label="Company" value={item.name} readOnly={readOnly} onChange={(name) => set({ work: replaceAt(content.work, index, { ...item, name }) })} />
            <Txt label="Start date" value={item.start_date} readOnly={readOnly} onChange={(start_date) => set({ work: replaceAt(content.work, index, { ...item, start_date }) })} />
            <Txt label="End date" value={item.end_date} readOnly={readOnly} onChange={(end_date) => set({ work: replaceAt(content.work, index, { ...item, end_date }) })} />
            <Highlights items={item.highlights} readOnly={readOnly} onChange={(highlights) => set({ work: replaceAt(content.work, index, { ...item, highlights }) })} />
          </ItemCard>
        ))}
      </Group>

      <Group title="Education" count={content.education.length}>
        {content.education.map((item: Education, index) => (
          <ItemCard key={item.id} label={`education item ${index + 1}`} readOnly={readOnly} onRemove={() => remove('education', index)}>
            <Txt label="Institution" value={item.institution} readOnly={readOnly} onChange={(institution) => set({ education: replaceAt(content.education, index, { ...item, institution }) })} />
            <Txt label="Degree" value={item.study_type} readOnly={readOnly} onChange={(study_type) => set({ education: replaceAt(content.education, index, { ...item, study_type }) })} />
            <Txt label="Field of study" value={item.area} readOnly={readOnly} onChange={(area) => set({ education: replaceAt(content.education, index, { ...item, area }) })} />
            <div className="grid grid-cols-2 gap-2">
              <Txt label="Start date" value={item.start_date} readOnly={readOnly} onChange={(start_date) => set({ education: replaceAt(content.education, index, { ...item, start_date }) })} />
              <Txt label="End date" value={item.end_date} readOnly={readOnly} onChange={(end_date) => set({ education: replaceAt(content.education, index, { ...item, end_date }) })} />
            </div>
          </ItemCard>
        ))}
      </Group>

      <Group title="Projects" count={content.projects.length}>
        {content.projects.map((item: Project, index) => (
          <ItemCard key={item.id} label={`project ${index + 1}`} readOnly={readOnly} onRemove={() => remove('projects', index)}>
            <Txt label="Project name" value={item.name} readOnly={readOnly} onChange={(name) => set({ projects: replaceAt(content.projects, index, { ...item, name: name ?? '' }) })} />
            <Txt label="URL" value={item.url} readOnly={readOnly} onChange={(url) => set({ projects: replaceAt(content.projects, index, { ...item, url }) })} />
            <Field label="Description" className="sm:col-span-2">
              {(a11y) => (
                <TextArea {...a11y} readOnly={readOnly} value={item.description ?? ''} onChange={(event) => set({ projects: replaceAt(content.projects, index, { ...item, description: nullable(event.target.value) }) })} />
              )}
            </Field>
          </ItemCard>
        ))}
      </Group>

      <Group title="Skills" count={content.skills.length}>
        <ul className="flex flex-wrap gap-2">
          {content.skills.map((item: Skill, index) => (
            <li key={item.id} className="flex items-center gap-1">
              <TextInput
                aria-label={`Skill ${index + 1}`}
                className="w-40"
                readOnly={readOnly}
                value={item.name}
                onChange={(event) => set({ skills: replaceAt(content.skills, index, { ...item, name: event.target.value }) })}
              />
              {!readOnly && (
                <Button variant="ghost" className="h-7 px-2" aria-label={`Remove skill ${item.name || index + 1}`} onClick={() => remove('skills', index)}>
                  ×
                </Button>
              )}
            </li>
          ))}
        </ul>
      </Group>

      <Group title="Languages" count={content.languages.length}>
        {content.languages.map((item: Language, index) => (
          <ItemCard key={item.id} label={`language ${index + 1}`} readOnly={readOnly} onRemove={() => remove('languages', index)}>
            <Txt label="Language" value={item.language} readOnly={readOnly} onChange={(language) => set({ languages: replaceAt(content.languages, index, { ...item, language: language ?? '' }) })} />
            <Txt label="Level" value={item.fluency} readOnly={readOnly} onChange={(fluency) => set({ languages: replaceAt(content.languages, index, { ...item, fluency }) })} />
          </ItemCard>
        ))}
      </Group>
    </div>
  )
}
