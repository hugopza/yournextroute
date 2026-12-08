import { useCallback } from 'react'
import { useChangeStatus, useUndoEvent, type ApplicationStatusValue } from '@/api/hooks'
import { roleLabel, statusLabel, type ApplicationSummary } from '@/lib/applications'
import { toastError, toastSuccess, toastWithUndo } from '@/lib/toast'

/** Undo of an application event, with a confirmation or error toast. */
export function useUndoWithToast() {
  const undo = useUndoEvent()
  return useCallback(
    (applicationId: string, eventId: string, what = 'Change') =>
      undo.mutate(
        { applicationId, eventId },
        {
          onSuccess: () => toastSuccess(`${what} undone`),
          onError: (error) => toastError('Could not undo', error.message),
        },
      ),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [undo.mutate],
  )
}

/**
 * Changes an application's status (drag-and-drop, card menu, table menu, drawer).
 * Every change shows a toast with Undo that calls the undo endpoint.
 */
export function useStatusChangeWithUndo() {
  const change = useChangeStatus()
  const undo = useUndoWithToast()
  const run = useCallback(
    (app: Pick<ApplicationSummary, 'id' | 'status' | 'company' | 'title' | 'job' | 'kind'>, status: ApplicationStatusValue) => {
      if (status === app.status) return
      change.mutate(
        { id: app.id, status },
        {
          onSuccess: (result) => {
            const message = `${app.company.name} moved to ${statusLabel(status)}`
            if (result.event_id) {
              toastWithUndo(message, () => undo(app.id, result.event_id!, 'Status change'), roleLabel(app))
            } else {
              toastSuccess(message)
            }
          },
          onError: (error) => toastError('Could not change status', error.message),
        },
      )
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [change.mutate, undo],
  )
  return { run, isPending: change.isPending }
}
