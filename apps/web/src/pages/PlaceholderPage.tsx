import type { LucideIcon } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'

type PlaceholderPageProps = {
  title: string
  description: string
  icon: LucideIcon
  emptyTitle: string
  emptyDescription: string
}

export function PlaceholderPage({ title, description, icon, emptyTitle, emptyDescription }: PlaceholderPageProps) {
  return (
    <>
      <PageHeader title={title} description={description} />
      <div className="rounded-lg border border-border">
        <EmptyState icon={icon} title={emptyTitle} description={emptyDescription} />
      </div>
    </>
  )
}
