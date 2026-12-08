import { Compass } from 'lucide-react'
import type { ReactNode } from 'react'

export function AuthLayout({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <main className="grid min-h-dvh place-items-center bg-background p-4">
      <div className="w-full max-w-sm space-y-6">
        <div className="flex items-center gap-2 font-semibold">
          <Compass className="size-[18px] text-primary" strokeWidth={1.75} aria-hidden="true" />
          yourNextRoute
        </div>
        <div className="space-y-1">
          <h1 className="text-xl font-semibold leading-7">{title}</h1>
          <p className="text-sm text-muted-foreground">{description}</p>
        </div>
        {children}
      </div>
    </main>
  )
}
