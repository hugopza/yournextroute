import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useSettings } from '@/api/hooks'
import { AuthGate } from '@/auth/AuthGate'
import { setTheme } from '@/lib/theme'
import App from './App'

/** Applies the saved server-side theme once after sign-in. */
function ThemeFromServer() {
  const settings = useSettings()
  const theme = settings.data?.theme
  useEffect(() => {
    if (theme) setTheme(theme)
  }, [theme])
  return null
}

export default function Root({ client }: { client?: QueryClient }) {
  const [fallback] = useState(() => new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false } } }))
  return (
    <QueryClientProvider client={client ?? fallback}>
      <AuthGate>
        <ThemeFromServer />
        <App />
      </AuthGate>
    </QueryClientProvider>
  )
}
