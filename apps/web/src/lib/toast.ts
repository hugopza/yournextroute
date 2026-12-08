import { toast } from 'sonner'

/** Reversible changes keep an Undo action visible for 8s (UX.md section 2). */
export const UNDO_DURATION_MS = 8000

export function toastWithUndo(message: string, onUndo: () => void, description?: string) {
  return toast(message, {
    description,
    duration: UNDO_DURATION_MS,
    action: { label: 'Undo', onClick: onUndo },
  })
}

/** Errors persist until dismissed. */
export function toastError(message: string, description?: string) {
  return toast.error(message, { description, duration: Infinity, closeButton: true })
}

export function toastSuccess(message: string, description?: string) {
  return toast.success(message, { description })
}

/** Honest placeholder for actions that are not built yet. */
export function toastComingSoon(feature: string) {
  return toast.info('Coming soon', { description: `${feature} is not available yet.` })
}
