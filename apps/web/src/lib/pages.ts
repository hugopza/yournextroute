import {
  BriefcaseBusiness,
  Building2,
  ClipboardList,
  LayoutDashboard,
  Rocket,
  Rss,
  Settings,
  UserRound,
  type LucideIcon,
} from 'lucide-react'

export type PageDef = {
  path: string
  title: string
  icon: LucideIcon
  /** Second key of the `g <key>` go-to sequence. */
  goKey: string
  group: 'main' | 'bottom'
  description: string
}

export const pages: PageDef[] = [
  { path: '/', title: 'Overview', icon: LayoutDashboard, goKey: 'o', group: 'main', description: 'What is new, what is pending and who replied.' },
  { path: '/jobs', title: 'Jobs', icon: BriefcaseBusiness, goKey: 'j', group: 'main', description: 'Discovered and saved job postings.' },
  { path: '/companies', title: 'Companies', icon: Building2, goKey: 'c', group: 'main', description: 'Companies you track or want to contact.' },
  { path: '/startups', title: 'Startups', icon: Rocket, goKey: 't', group: 'main', description: 'Irish startups with short profiles and contacts.' },
  { path: '/applications', title: 'Applications', icon: ClipboardList, goKey: 'a', group: 'main', description: 'Your application pipeline from Saved to Offer.' },
  { path: '/sources', title: 'Sources', icon: Rss, goKey: 's', group: 'main', description: 'Where jobs are discovered and how they sync.' },
  { path: '/profile', title: 'My Profile', icon: UserRound, goKey: 'p', group: 'bottom', description: 'Your CV facts and job preferences.' },
  { path: '/settings', title: 'Settings', icon: Settings, goKey: ',', group: 'bottom', description: 'Theme, integrations and data.' },
]

export function pageForPath(pathname: string): PageDef | undefined {
  return pages.find((page) => page.path === pathname)
}
