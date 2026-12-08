import { SunMoon } from 'lucide-react'
import { useEffect, useState } from 'react'

const storageKey = 'yournextroute-theme'
const themes = {
  system: 'System',
  light: 'Light',
  dark: 'Dark',
} as const

type Theme = keyof typeof themes

function isTheme(value: string | null): value is Theme {
  return value !== null && Object.hasOwn(themes, value)
}

function initialTheme(): Theme {
  try {
    const savedTheme = window.localStorage.getItem(storageKey)
    return isTheme(savedTheme) ? savedTheme : 'system'
  } catch {
    return 'system'
  }
}

export function ThemeSelect() {
  const [theme, setTheme] = useState(initialTheme)

  useEffect(() => {
    const preference = window.matchMedia('(prefers-color-scheme: dark)')
    const applyTheme = () => {
      const isDark = theme === 'dark' || (theme === 'system' && preference.matches)
      document.documentElement.classList.toggle('dark', isDark)
    }
    applyTheme()

    if (theme === 'system') {
      preference.addEventListener('change', applyTheme)
      return () => preference.removeEventListener('change', applyTheme)
    }
  }, [theme])

  function changeTheme(value: string) {
    if (!isTheme(value)) return
    setTheme(value)
    try {
      window.localStorage.setItem(storageKey, value)
    } catch {
      // The selected theme still applies for this session.
    }
  }

  return (
    <label className="flex items-center gap-2 text-sm text-sidebar-foreground">
      <SunMoon className="hidden size-4 shrink-0 sm:block" aria-hidden="true" />
      <span className="sr-only sm:not-sr-only">Theme</span>
      <select
        className="w-full rounded-md border border-input bg-sidebar px-2 py-1 text-sm sm:ml-auto sm:w-auto"
        value={theme}
        onChange={(event) => changeTheme(event.target.value)}
      >
        {Object.entries(themes).map(([value, label]) => (
          <option key={value} value={value}>{label}</option>
        ))}
      </select>
    </label>
  )
}
