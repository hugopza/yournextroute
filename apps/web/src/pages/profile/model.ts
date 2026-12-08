import type { Schemas } from '@/api/client'

export type Facts = Schemas['ProfileFacts']
export type Preferences = Schemas['ProfilePreferences']
export type Experience = Schemas['ExperienceItem']
export type Education = Schemas['app__modules__profile__schemas__EducationItem']
export type Project = Schemas['app__modules__profile__schemas__ProjectItem']
export type Language = Schemas['app__modules__profile__schemas__LanguageItem']
export type Skill = Schemas['app__modules__profile__schemas__SkillItem']

export type ProfileForm = { facts: Required<Facts>; preferences: Required<Preferences> }

export const SENIORITY: readonly NonNullable<Preferences['seniority']>[number][] = [
  'intern', 'junior', 'mid', 'senior', 'staff', 'principal', 'lead', 'manager', 'director', 'executive',
]
export const WORK_MODES = ['remote', 'hybrid', 'onsite'] as const

/** Normalises an API profile into fully-populated form state. */
export function toForm(profile: { facts: Facts; preferences: Preferences }): ProfileForm {
  const f = profile.facts
  const p = profile.preferences
  return {
    facts: {
      headline: f.headline ?? null,
      summary: f.summary ?? null,
      experience: f.experience ?? [],
      education: f.education ?? [],
      projects: f.projects ?? [],
      languages: f.languages ?? [],
      skills: f.skills ?? [],
    },
    preferences: {
      locations: p.locations ?? [],
      open_to_relocation: p.open_to_relocation ?? null,
      target_roles: p.target_roles ?? [],
      seniority: p.seniority ?? [],
      company_types: p.company_types ?? [],
      sectors: p.sectors ?? [],
      work_modes: p.work_modes ?? [],
      work_authorization: p.work_authorization ?? null,
    },
  }
}

const blankToNull = (value: string | null | undefined) => {
  const trimmed = value?.trim()
  return trimmed ? trimmed : null
}

function clean<T extends object>(item: T): T {
  const out: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(item)) {
    out[key] = typeof value === 'string' ? blankToNull(value) : value
  }
  return out as T
}

/** Builds the PUT body: trims text, turns blanks into null, keeps required strings as typed so the API can report them. */
export function toUpdate(form: ProfileForm): Schemas['ProfileUpdate'] {
  const required = <T extends object>(item: T, keys: (keyof T)[]): T => {
    const cleaned = clean(item)
    for (const key of keys) (cleaned[key] as unknown) = String(item[key] ?? '').trim()
    return cleaned
  }
  const { facts, preferences } = form
  return {
    facts: {
      headline: blankToNull(facts.headline),
      summary: blankToNull(facts.summary),
      experience: facts.experience.map((e) => required({ ...e, highlights: e.highlights?.map((h) => h.trim()).filter(Boolean) }, ['title', 'company'])),
      education: facts.education.map((e) => required(e, ['institution'])),
      projects: facts.projects.map((e) => required(e, ['name'])),
      languages: facts.languages.map((e) => required(e, ['language'])),
      skills: facts.skills.map((e) => required(e, ['name'])),
    },
    preferences: { ...preferences, work_authorization: blankToNull(preferences.work_authorization) },
  }
}

export const newExperience = (): Experience => ({ title: '', company: '', confirmed: true, current: false, highlights: [], skills: [] })
export const newEducation = (): Education => ({ institution: '', confirmed: true })
export const newProject = (): Project => ({ name: '', confirmed: true, skills: [] })
export const newLanguage = (): Language => ({ language: '', confirmed: true })
export const newSkill = (): Skill => ({ name: '', confirmed: true })
