import { toast } from 'sonner'
import { ApiError } from '@/api/client'
import { useSyncAll } from '@/api/hooks'
import { toastError, toastSuccess } from '@/lib/toast'

export const ALREADY_RUNNING = 'A sync is already running for this source. Try again in a moment.'

/** Sync-all with friendly toasts (a skipped source means it is already running, not a failure). */
export function useSyncAllWithToast() {
  const syncAll = useSyncAll()
  return {
    isPending: syncAll.isPending,
    run: () =>
      syncAll.mutate(undefined, {
        onSuccess: (result) => {
          const queued = result.queued_source_ids.length
          const skipped = result.skipped_source_ids.length
          if (queued === 0 && skipped > 0) {
            toast.info('Sync already running', { description: 'Every source is already being synced.' })
          } else if (queued === 0) {
            toast.info('Nothing to sync', { description: 'Add a source first.' })
          } else {
            toastSuccess(
              `Syncing ${queued} source${queued === 1 ? '' : 's'}`,
              skipped ? `${skipped} already running.` : 'Results appear when each run finishes.',
            )
          }
        },
        onError: (error) =>
          error instanceof ApiError && error.status === 409
            ? toast.info('Sync already running', { description: ALREADY_RUNNING })
            : toastError('Could not start sync', error.message),
      }),
  }
}
