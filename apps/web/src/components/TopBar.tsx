import { PanelLeft, Search } from 'lucide-react'
import { useLocation } from 'react-router'
import { ThemeSelect } from '@/components/ThemeSelect'
import { pageForPath } from '@/lib/pages'

type TopBarProps = {
  sidebarCollapsed: boolean
  onToggleSidebar: () => void
  onOpenPalette: () => void
}

export function TopBar({ sidebarCollapsed, onToggleSidebar, onOpenPalette }: TopBarProps) {
  const { pathname } = useLocation()
  const title = pageForPath(pathname)?.title ?? 'Not found'

  return (
    <div className="flex h-12 shrink-0 items-center gap-3 border-b border-border px-4">
      <button
        type="button"
        onClick={onToggleSidebar}
        aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        aria-expanded={!sidebarCollapsed}
        title="Toggle sidebar ["
        className="grid size-8 place-items-center rounded-md text-muted-foreground hover:bg-surface-hover hover:text-foreground"
      >
        <PanelLeft className="size-[18px]" strokeWidth={1.75} aria-hidden="true" />
      </button>
      <span className="hidden text-sm font-medium sm:inline" data-testid="topbar-title">{title}</span>
      <button
        type="button"
        onClick={onOpenPalette}
        aria-label="Open command palette"
        aria-keyshortcuts="Control+K Meta+K"
        className="mx-auto flex h-8 w-full max-w-sm items-center gap-2 rounded-md border border-border-strong px-2.5 text-sm text-subtle-foreground hover:bg-surface-hover"
      >
        <Search className="size-4 shrink-0" aria-hidden="true" />
        <span className="truncate">Search or run a command…</span>
        <kbd className="ml-auto font-sans text-meta">Ctrl K</kbd>
      </button>
      <ThemeSelect />
    </div>
  )
}
