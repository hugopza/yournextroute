import {
  BriefcaseBusiness,
  Building2,
  ClipboardList,
  Compass,
  LayoutDashboard,
  Rss,
  Settings,
  UserRound,
} from 'lucide-react'
import { NavLink, Route, Routes } from 'react-router'
import { ApiStatus } from '@/components/ApiStatus'
import { ThemeSelect } from '@/components/ThemeSelect'
import { cn } from '@/lib/utils'

const pages = [
  { path: '/', title: 'Overview', icon: LayoutDashboard },
  { path: '/jobs', title: 'Jobs', icon: BriefcaseBusiness },
  { path: '/companies', title: 'Companies', icon: Building2 },
  { path: '/applications', title: 'Applications', icon: ClipboardList },
  { path: '/sources', title: 'Sources', icon: Rss },
  { path: '/profile', title: 'My Profile', icon: UserRound },
  { path: '/settings', title: 'Settings', icon: Settings },
]

function PageHeading({ title }: { title: string }) {
  return <h1 className="text-xl font-semibold tracking-tight sm:text-3xl">{title}</h1>
}

export default function App() {
  return (
    <div className="flex min-h-dvh">
      <aside className="flex w-36 shrink-0 flex-col border-r border-sidebar-border bg-sidebar px-2 text-sidebar-foreground sm:w-56 sm:px-3">
        <div className="flex min-h-16 items-center gap-2 px-2 font-semibold tracking-tight">
          <Compass className="hidden size-5 shrink-0 sm:block" aria-hidden="true" />
          <span>yourNextRoute</span>
        </div>
        <nav aria-label="Main navigation" className="space-y-1">
          {pages.map(({ path, title, icon: Icon }) => (
            <NavLink
              key={path}
              to={path}
              end
              className={({ isActive }) => cn(
                'flex min-h-9 items-center gap-2 rounded-md px-2 text-sm font-medium hover:bg-accent',
                isActive && 'bg-sidebar-accent text-sidebar-accent-foreground hover:bg-sidebar-accent',
              )}
            >
              <Icon className="size-4 shrink-0" aria-hidden="true" />
              {title}
            </NavLink>
          ))}
        </nav>
        <footer className="mt-auto space-y-3 px-2 py-4">
          <ThemeSelect />
          <div className="border-t border-sidebar-border pt-3">
            <ApiStatus />
          </div>
        </footer>
      </aside>

      <main className="min-w-0 flex-1 px-4 py-6 sm:px-10 sm:py-8">
        <Routes>
          {pages.map(({ path, title }) => (
            <Route key={path} path={path} element={<PageHeading title={title} />} />
          ))}
          <Route path="*" element={<PageHeading title="Page not found" />} />
        </Routes>
      </main>
    </div>
  )
}
