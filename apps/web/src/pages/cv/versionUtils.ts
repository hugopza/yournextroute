import { useCreateExport } from '@/api/hooks'
import type { Schemas } from '@/api/client'
import { toastError } from '@/lib/toast'

export type VersionSummary = Schemas['ResumeVersionSummary']

export const kindLabel: Record<VersionSummary['kind'], string> = {
  original_import: 'Original',
  manual: 'Manual',
  tailored: 'Tailored',
}

/** "Alex CV v2": the label used for a version in pickers and in Log sent. */
export function versionName(resumeName: string, version: { version_no: number }): string {
  return `${resumeName} v${version.version_no}`
}

/** Creates the export, then downloads it through the files endpoint (cookie auth, same origin). */
export function useDownloadVersion() {
  const create = useCreateExport()
  const download = (versionId: string, format: 'pdf' | 'docx' = 'pdf') =>
    create.mutate(
      { versionId, format },
      {
        onSuccess: (out) => {
          const link = document.createElement('a')
          link.href = out.file.download_url
          link.download = out.file.original_name
          link.rel = 'noopener'
          document.body.appendChild(link)
          link.click()
          link.remove()
        },
        onError: (error) => toastError('Could not create the file', error.message),
      },
    )
  return { download, isPending: create.isPending }
}
