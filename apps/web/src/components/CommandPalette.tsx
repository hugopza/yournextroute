import { Command } from 'cmdk'
import {
  BriefcaseBusiness,
  Building2,
  ClipboardPen,
  RefreshCw,
  SunMoon,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { pages } from '@/lib/pages'
import { setTheme } from '@/lib/theme'
import { useSyncAllWithToast } from '@/lib/sync'
import { toastComingSoon } from '@/lib/toast'
import { useLogSentDialog } from '@/pages/applications/LogSentContext'

type CommandPaletteProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
}

const itemClass =
  'flex h-9 cursor-pointer items-center gap-2 rounded-md px-2 text-sm text-foreground data-[selected=true]:bg-surface-hover'

function Item({ icon: Icon, children, hint, onSelect, value }: {
  icon: LucideIcon
  children: ReactNode
  hint?: string
  onSelect: () => void
  value: string
}) {
  return (
    <Command.Item value={value} onSelect={onSelect} className={itemClass}>
      <Icon className="size-4 shrink-0 text-muted-foreground" strokeWidth={1.75} aria-hidden="true" />
      {children}
      {hint && <kbd className="ml-auto font-sans text-meta text-subtle-foreground">{hint}</kbd>}
    </Command.Item>
  )
}

const quickActions = [
  { label: 'Add job', icon: BriefcaseBusiness, hint: 'N J' },
  { label: 'Add company', icon: Building2, hint: 'N C' },
  { label: 'Log application', icon: ClipboardPen, hint: 'N A' },
]

export function CommandPalette({ open, onOpenChange }: CommandPaletteProps) {
  const navigate = useNavigate()
  const syncAll = useSyncAllWithToast()
  const logSent = useLogSentDialog()

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() === 'k' && (event.ctrlKey || event.metaKey)) {
        event.preventDefault()
        onOpenChange(!open)
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [open, onOpenChange])

  const run = (action: () => void) => () => {
    onOpenChange(false)
    action()
  }

  return (
    <Command.Dialog
      open={open}
      onOpenChange={onOpenChange}
      label="Command palette"
      overlayClassName="fixed inset-0 z-40 bg-black/40"
      contentClassName="fixed left-1/2 top-[15vh] z-50 w-[calc(100vw-2rem)] max-w-xl -translate-x-1/2 overflow-hidden rounded-xl border border-border bg-popover text-popover-foreground shadow-overlay"
    >
      <Command.Input
        placeholder="Search or run a command…"
        aria-label="Search or run a command"
        className="h-12 w-full border-b border-border bg-transparent px-4 text-sm outline-none placeholder:text-subtle-foreground"
      />
      <Command.List className="max-h-80 overflow-y-auto p-2">
        <Command.Empty className="px-2 py-6 text-center text-sm text-muted-foreground">
          No matching commands.
        </Command.Empty>
        <Command.Group heading="Navigate" className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-micro [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-[0.04em] [&_[cmdk-group-heading]]:text-muted-foreground">
          {pages.map(({ path, title, icon, goKey }) => (
            <Item
              key={path}
              value={`Go to ${title}`}
              icon={icon}
              hint={`G ${goKey.toUpperCase()}`}
              onSelect={run(() => void navigate(path))}
            >
              Go to {title}
            </Item>
          ))}
        </Command.Group>
        <Command.Group heading="Create and actions" className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-micro [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-[0.04em] [&_[cmdk-group-heading]]:text-muted-foreground">
          <Item value="Sync now" icon={RefreshCw} onSelect={run(syncAll.run)}>
            Sync now
          </Item>
          {quickActions.map(({ label, icon, hint }) => (
            <Item key={label} value={label} icon={icon} hint={hint} onSelect={run(() => (label === 'Log application' ? logSent() : toastComingSoon(label)))}>
              {label}
            </Item>
          ))}
        </Command.Group>
        <Command.Group heading="Preferences" className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-micro [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-[0.04em] [&_[cmdk-group-heading]]:text-muted-foreground">
          <Item
            value="Toggle theme"
            icon={SunMoon}
            onSelect={run(() => setTheme(document.documentElement.classList.contains('dark') ? 'light' : 'dark'))}
          >
            Toggle theme
          </Item>
        </Command.Group>
      </Command.List>
    </Command.Dialog>
  )
}
