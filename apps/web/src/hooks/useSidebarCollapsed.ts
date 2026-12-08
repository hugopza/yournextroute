import { useCallback, useState } from 'react'

const storageKey = 'yournextroute-sidebar-collapsed'

function read(): boolean {
  try {
    return window.localStorage.getItem(storageKey) === '1'
  } catch {
    return false
  }
}

export function useSidebarCollapsed() {
  const [collapsed, setCollapsed] = useState(read)

  const toggle = useCallback(() => {
    setCollapsed((value) => {
      const next = !value
      try {
        window.localStorage.setItem(storageKey, next ? '1' : '0')
      } catch {
        // Collapsed state still applies for this session.
      }
      return next
    })
  }, [])

  return [collapsed, toggle] as const
}
