import { useCallback, useState } from 'react'
import { Route, Routes } from 'react-router'
import { CommandPalette } from '@/components/CommandPalette'
import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'
import { Sidebar } from '@/components/Sidebar'
import { TopBar } from '@/components/TopBar'
import { Toaster } from '@/components/ui/sonner'
import { useShortcuts } from '@/hooks/useShortcuts'
import { useSidebarCollapsed } from '@/hooks/useSidebarCollapsed'
import { pages } from '@/lib/pages'
import { useApplyTheme } from '@/lib/theme'
import { PlaceholderPage } from '@/pages/PlaceholderPage'

/** What each screen will show once its feature lands. No fake rows. */
const emptyContent: Record<string, { title: string; description: string }> = {
  '/': {
    title: 'Your overview will appear here',
    description: 'New matches, pending follow-ups, replies and sync status will be summarised here once jobs and applications exist.',
  },
  '/jobs': {
    title: 'No jobs yet',
    description: 'Discovered and imported job postings will be listed here with match score, source and status.',
  },
  '/companies': {
    title: 'No companies yet',
    description: 'Companies you track, their contacts and verification status will appear here.',
  },
  '/applications': {
    title: 'No applications yet',
    description: 'Your applications will appear here, tracked from Saved through Sent, Replied and Interview to Offer.',
  },
  '/sources': {
    title: 'No sources yet',
    description: 'Job sources, their sync status and any that need your approval will appear here.',
  },
  '/profile': {
    title: 'Your profile is empty',
    description: 'CV facts and job preferences you confirm will appear here. Nothing is added without your approval.',
  },
  '/settings': {
    title: 'Settings are coming',
    description: 'Integrations, AI provider, data export and appearance preferences will live here.',
  },
}

export default function App() {
  useApplyTheme()
  const [collapsed, toggleSidebar] = useSidebarCollapsed()
  const [paletteOpen, setPaletteOpen] = useState(false)
  const openPalette = useCallback(() => setPaletteOpen(true), [])
  useShortcuts(toggleSidebar)

  return (
    <div className="flex h-dvh">
      <a
        href="#main-content"
        className="sr-only z-50 rounded-md bg-primary px-3 py-2 text-sm font-medium text-primary-foreground focus:not-sr-only focus:fixed focus:left-2 focus:top-2"
      >
        Skip to content
      </a>
      <Sidebar collapsed={collapsed} />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar sidebarCollapsed={collapsed} onToggleSidebar={toggleSidebar} onOpenPalette={openPalette} />
        <main id="main-content" tabIndex={-1} className="min-w-0 flex-1 overflow-y-auto p-4 outline-none sm:p-6">
          <Routes>
            {pages.map(({ path, title, icon, description }) => (
              <Route
                key={path}
                path={path}
                element={
                  <PlaceholderPage
                    title={title}
                    description={description}
                    icon={icon}
                    emptyTitle={emptyContent[path].title}
                    emptyDescription={emptyContent[path].description}
                  />
                }
              />
            ))}
            <Route
              path="*"
              element={
                <>
                  <PageHeader title="Page not found" />
                  <EmptyState title="This page does not exist" description="Use the sidebar or press Ctrl K to go somewhere else." />
                </>
              }
            />
          </Routes>
        </main>
      </div>
      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
      <Toaster />
    </div>
  )
}
