import { X } from 'lucide-react'
import { useEffect, useRef, type ReactNode } from 'react'

type DrawerProps = {
  title: string
  onClose: () => void
  children: ReactNode
}

/** Right-hand detail panel. Escape or the close button dismisses it; focus moves in on open. */
export function Drawer({ title, onClose, children }: DrawerProps) {
  const ref = useRef<HTMLElement>(null)

  useEffect(() => {
    ref.current?.focus()
  }, [])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  return (
    <div className="fixed inset-0 z-30 flex justify-end bg-black/30" onClick={onClose}>
      <aside
        ref={ref}
        role="dialog"
        aria-label={title}
        tabIndex={-1}
        onClick={(event) => event.stopPropagation()}
        className="flex h-full w-full max-w-xl flex-col overflow-y-auto border-l border-border bg-background shadow-overlay outline-none"
      >
        <div className="sticky top-0 z-10 flex items-start justify-between gap-3 border-b border-border bg-background px-4 py-3">
          <h2 className="min-w-0 text-base font-semibold leading-6">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close details"
            className="grid size-8 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-surface-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>
        <div className="space-y-4 p-4">{children}</div>
      </aside>
    </div>
  )
}

/** Links to untrusted URLs always open in a new tab without referrer or opener. */
export function ExternalLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {children}
    </a>
  )
}
