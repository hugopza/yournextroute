import { useEffect } from 'react'
import { useNavigate } from 'react-router'
import { pages } from '@/lib/pages'

export function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  return (
    target.isContentEditable ||
    ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) ||
    target.getAttribute('role') === 'textbox'
  )
}

const SEQUENCE_TIMEOUT_MS = 1200

/** `g <key>` go-to sequences and `[` sidebar toggle. Ignored while typing. */
export function useShortcuts(toggleSidebar: () => void) {
  const navigate = useNavigate()

  useEffect(() => {
    let pendingG = false
    let timer: ReturnType<typeof setTimeout> | undefined

    const reset = () => {
      pendingG = false
      clearTimeout(timer)
    }

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented) return
      if (isTypingTarget(event.target)) return
      // Radix dialogs (command palette) own the keyboard while open.
      if (document.querySelector('[role="dialog"]')) return

      if (pendingG) {
        const page = pages.find((p) => p.goKey === event.key)
        reset()
        if (page) {
          event.preventDefault()
          void navigate(page.path)
        }
        return
      }

      if (event.key === 'g') {
        pendingG = true
        timer = setTimeout(reset, SEQUENCE_TIMEOUT_MS)
      } else if (event.key === '[') {
        toggleSidebar()
      }
    }

    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      reset()
    }
  }, [navigate, toggleSidebar])
}
