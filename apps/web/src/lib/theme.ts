import { useEffect, useSyncExternalStore } from 'react'

const storageKey = 'yournextroute-theme'

export const themes = {
  system: 'System',
  light: 'Light',
  dark: 'Dark',
} as const

export type Theme = keyof typeof themes

export function isTheme(value: string | null): value is Theme {
  return value !== null && Object.hasOwn(themes, value)
}

function readTheme(): Theme {
  try {
    const saved = window.localStorage.getItem(storageKey)
    return isTheme(saved) ? saved : 'system'
  } catch {
    return 'system'
  }
}

let current: Theme | undefined
const listeners = new Set<() => void>()

function getSnapshot(): Theme {
  current ??= readTheme()
  return current
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function setTheme(theme: Theme) {
  current = theme
  try {
    window.localStorage.setItem(storageKey, theme)
  } catch {
    // The selected theme still applies for this session.
  }
  listeners.forEach((listener) => listener())
}

export function useTheme() {
  return [useSyncExternalStore(subscribe, getSnapshot, () => 'system' as Theme), setTheme] as const
}

/** Applies the theme class to <html>. Mount once, at the app root. */
export function useApplyTheme() {
  const [theme] = useTheme()
  useEffect(() => {
    const preference = window.matchMedia('(prefers-color-scheme: dark)')
    const apply = () => {
      const isDark = theme === 'dark' || (theme === 'system' && preference.matches)
      document.documentElement.classList.toggle('dark', isDark)
    }
    apply()
    if (theme === 'system') {
      preference.addEventListener('change', apply)
      return () => preference.removeEventListener('change', apply)
    }
  }, [theme])
}
