import { SunMoon } from 'lucide-react'
import { isTheme, themes, useTheme } from '@/lib/theme'

export function ThemeSelect() {
  const [theme, setTheme] = useTheme()

  return (
    <label className="flex items-center gap-2 text-sm text-muted-foreground">
      <SunMoon className="size-4 shrink-0" aria-hidden="true" />
      <span className="sr-only">Theme</span>
      <select
        className="h-8 rounded-md border border-input bg-background px-2 text-sm text-foreground"
        value={theme}
        onChange={(event) => {
          if (isTheme(event.target.value)) setTheme(event.target.value)
        }}
      >
        {Object.entries(themes).map(([value, label]) => (
          <option key={value} value={value}>{label}</option>
        ))}
      </select>
    </label>
  )
}
