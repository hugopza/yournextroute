import { Download } from 'lucide-react'
import { useMessages, useResume, useResumeVersion } from '@/api/hooks'
import type { Schemas } from '@/api/client'
import { Pill } from '@/components/StatusPill'
import { Button } from '@/components/ui/controls'
import { messageChannels } from '@/lib/messages'
import { KindBadge, LockedBadge } from '@/pages/cv/versions'
import { useDownloadVersion, versionName } from '@/pages/cv/versionUtils'

type Detail = Schemas['ApplicationDetail']

function UsedCv({ versionId }: { versionId: string }) {
  const version = useResumeVersion(versionId)
  const resume = useResume(version.data?.resume_id ?? null)
  const downloader = useDownloadVersion()
  if (version.isPending) return <p className="text-sm text-muted-foreground">Loading the CV version…</p>
  if (!version.data) return <p className="text-sm text-muted-foreground">The CV version used is no longer available.</p>
  const label = resume.data ? versionName(resume.data.name, version.data) : `CV v${version.data.version_no}`
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="font-medium">{label}</span>
      <KindBadge kind={version.data.kind} />
      <LockedBadge lockedAt={version.data.locked_at} />
      <Button variant="secondary" className="ml-auto h-7" disabled={downloader.isPending} onClick={() => downloader.download(versionId, 'pdf')}>
        <Download className="size-4" aria-hidden="true" /> Download PDF
      </Button>
    </div>
  )
}

/** The exact CV version that went out and the message drafts prepared for this application. */
export function PreparedSection({ app }: { app: Detail }) {
  const drafts = useMessages({ company_id: app.company.id })
  const related = (drafts.data?.items ?? []).filter(
    (m) => m.application_id === app.id || (m.application_id === null && (m.job_id ?? null) === (app.job?.id ?? null)),
  )
  const channelLabel = (value: string) => messageChannels.find((c) => c.value === value)?.label ?? value

  return (
    <section aria-label="CV and drafts" className="space-y-2">
      <h3 className="text-sm font-semibold">CV and drafts</h3>
      {app.resume_version_id ? (
        <UsedCv versionId={app.resume_version_id} />
      ) : (
        <p className="text-sm text-muted-foreground">
          {app.cv_label ? `CV label: ${app.cv_label}. ` : ''}No CV version is linked to this application.
        </p>
      )}
      {related.length > 0 && (
        <ul aria-label="Drafts" className="space-y-1">
          {related.map((m) => (
            <li key={m.id} className="rounded-md border border-border p-2 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{channelLabel(m.channel)}</span>
                <Pill tone={m.status === 'used' ? 'positive' : 'neutral'}>{m.status === 'used' ? 'Sent' : 'Draft'}</Pill>
              </div>
              {m.subject && <p className="text-meta text-muted-foreground">{m.subject}</p>}
              <p className="line-clamp-2 whitespace-pre-wrap text-muted-foreground">{m.body}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
