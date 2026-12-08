import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

type EmptyStateProps = {
  title: string
  description?: ReactNode
  icon?: LucideIcon
  /** Primary and secondary actions. */
  actions?: ReactNode
  className?: string
}

/** One sentence, optional actions, no illustration (UX.md section 3). */
export function EmptyState({ title, description, icon: Icon, actions, className }: EmptyStateProps) {
  return (
    <div className={cn('flex flex-col items-center gap-2 px-6 py-12 text-center', className)}>
      {Icon && <Icon className="size-5 text-subtle-foreground" strokeWidth={1.75} aria-hidden="true" />}
      <h2 className="text-base font-semibold">{title}</h2>
      {description && <p className="max-w-md text-sm text-muted-foreground">{description}</p>}
      {actions && <div className="mt-2 flex items-center gap-2">{actions}</div>}
    </div>
  )
}
