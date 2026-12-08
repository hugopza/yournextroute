import { Compass, Info } from 'lucide-react'
import { NavLink } from 'react-router'
import { ApiStatus } from '@/components/ApiStatus'
import { pages, type PageDef } from '@/lib/pages'
import { cn } from '@/lib/utils'

function NavItem({ page, collapsed }: { page: PageDef; collapsed: boolean }) {
  const { path, title, icon: Icon } = page
  return (
    <NavLink
      to={path}
      end
      title={collapsed ? title : undefined}
      aria-label={collapsed ? title : undefined}
      className={({ isActive }) => cn(
        'relative flex h-8 items-center gap-2.5 rounded-md px-2.5 text-sm font-medium text-muted-foreground hover:bg-surface-hover hover:text-foreground',
        collapsed && 'justify-center px-0',
        isActive && 'bg-surface-hover text-foreground before:absolute before:inset-y-1.5 before:left-0 before:w-0.5 before:rounded-full before:bg-primary',
      )}
    >
      <Icon className="size-[18px] shrink-0" strokeWidth={1.75} aria-hidden="true" />
      {!collapsed && title}
    </NavLink>
  )
}

export function Sidebar({ collapsed }: { collapsed: boolean }) {
  const main = pages.filter((page) => page.group === 'main')
  const bottom = pages.filter((page) => page.group === 'bottom')

  return (
    <aside
      className={cn(
        'flex shrink-0 flex-col border-r border-sidebar-border bg-sidebar px-2 text-sidebar-foreground',
        collapsed ? 'w-14' : 'w-52',
      )}
    >
      <div className={cn('flex h-12 items-center gap-2 px-2.5 font-semibold', collapsed && 'justify-center px-0')}>
        <Compass className="size-[18px] shrink-0 text-primary" strokeWidth={1.75} aria-hidden="true" />
        {!collapsed && <span>yourNextRoute</span>}
      </div>
      <nav aria-label="Main navigation" className="flex flex-1 flex-col gap-0.5 pt-1">
        {main.map((page) => <NavItem key={page.path} page={page} collapsed={collapsed} />)}
        <div className="my-2 border-t border-sidebar-border" role="separator" />
        {bottom.map((page) => <NavItem key={page.path} page={page} collapsed={collapsed} />)}
      </nav>
      <footer className="space-y-2 py-3">
        <p
          className={cn('flex gap-2 text-meta text-muted-foreground', collapsed && 'justify-center')}
          title="Local mode: sync runs only while the app is open"
        >
          <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
          {collapsed ? (
            <span className="sr-only">Local mode: sync runs only while the app is open</span>
          ) : (
            <span>Local mode: sync runs only while the app is open</span>
          )}
        </p>
        <div className={cn('border-t border-sidebar-border pt-2', collapsed && 'flex justify-center')}>
          <ApiStatus compact={collapsed} />
        </div>
      </footer>
    </aside>
  )
}
