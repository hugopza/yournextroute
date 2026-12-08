import { useEffect, useState } from 'react'
import { Moon, Sun } from 'lucide-react'
import { useTheme } from '@/lib/theme'

const darkQuery = '(prefers-color-scheme: dark)'

const hasMatchMedia = () => typeof window.matchMedia === 'function'

function useSystemDark() {
  const [dark, setDark] = useState(() => hasMatchMedia() && window.matchMedia(darkQuery).matches)
  useEffect(() => {
    if (!hasMatchMedia()) return
    const media = window.matchMedia(darkQuery)
    const onChange = () => setDark(media.matches)
    media.addEventListener('change', onChange)
    return () => media.removeEventListener('change', onChange)
  }, [])
  return dark
}

/** Single icon button: shows the current theme and toggles light <-> dark on click. */
export function ThemeSelect() {
  const [theme, setTheme] = useTheme()
  const systemDark = useSystemDark()
  const isDark = theme === 'dark' || (theme === 'system' && systemDark)
  const label = isDark ? 'Switch to light theme' : 'Switch to dark theme'

  return (
    <button
      type="button"
      onClick={() => setTheme(isDark ? 'light' : 'dark')}
      aria-label={label}
      title={label}
      className="inline-flex size-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {isDark ? <Moon className="size-4" aria-hidden="true" /> : <Sun className="size-4" aria-hidden="true" />}
    </button>
  )
}
