import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export const keys = {
  authStatus: ['auth', 'status'] as const,
  me: ['me'] as const,
  settings: ['settings'] as const,
  profile: ['profile'] as const,
  versions: ['profile', 'versions'] as const,
  jobs: ['jobs'] as const,
  job: (id: string) => ['jobs', 'detail', id] as const,
  companies: ['companies'] as const,
  company: (id: string) => ['companies', 'detail', id] as const,
  applications: ['applications'] as const,
  application: (id: string) => ['applications', 'detail', id] as const,
  followUps: ['follow-ups'] as const,
  overview: ['overview'] as const,
  contacts: (companyId: string) => ['contacts', companyId] as const,
  sources: ['sources'] as const,
  runs: (id: string) => ['sources', 'runs', id] as const,
  resumes: ['resumes'] as const,
  resume: (id: string) => ['resumes', 'detail', id] as const,
  resumeVersion: (id: string) => ['resumes', 'version', id] as const,
  resumeDiff: (id: string, against: string) => ['resumes', 'diff', id, against] as const,
  exports: (id: string) => ['resumes', 'exports', id] as const,
  tailorings: ['tailorings'] as const,
  tailoring: (id: string) => ['tailorings', 'detail', id] as const,
  messages: ['messages'] as const,
  aiStatus: ['ai', 'status'] as const,
}

export const useAuthStatus = () =>
  useQuery({
    queryKey: keys.authStatus,
    queryFn: async () => unwrap(await api.GET('/api/v1/auth/status')),
    retry: false,
  })

/** 401 means "not signed in"; it is a result, not an error to retry. */
export const useMe = (enabled: boolean) =>
  useQuery({
    queryKey: keys.me,
    enabled,
    retry: false,
    staleTime: Infinity,
    queryFn: async () => {
      const result = await api.GET('/api/v1/me')
      if (result.response.status === 401) return null
      return unwrap(result)
    },
  })

export function useSetup() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['SetupRequest']) => unwrap(await api.POST('/api/v1/auth/setup', { body })),
    onSuccess: (user) => {
      qc.setQueryData(keys.me, user)
      qc.setQueryData(keys.authStatus, { setup_required: false, registration_open: false })
    },
  })
}

export function useLogin() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['LoginRequest']) => unwrap(await api.POST('/api/v1/auth/login', { body })),
    onSuccess: (user) => qc.setQueryData(keys.me, user),
  })
}

export function useLogout() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async () => unwrap(await api.POST('/api/v1/auth/logout')),
    onSettled: () => {
      // Drop user data so the next account never sees it.
      qc.removeQueries({ queryKey: keys.profile })
      qc.removeQueries({ queryKey: keys.settings })
      qc.setQueryData(keys.me, null)
    },
  })
}

export const useProfile = () =>
  useQuery({ queryKey: keys.profile, queryFn: async () => unwrap(await api.GET('/api/v1/profile')) })

export function useSaveProfile() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['ProfileUpdate']) => unwrap(await api.PUT('/api/v1/profile', { body })),
    onSuccess: (profile) => {
      qc.setQueryData(keys.profile, profile)
      void qc.invalidateQueries({ queryKey: keys.versions })
    },
  })
}

export const useProfileVersions = () =>
  useQuery({
    queryKey: keys.versions,
    queryFn: async () => unwrap(await api.GET('/api/v1/profile/versions')),
  })

export const useSettings = (enabled = true) =>
  useQuery({ queryKey: keys.settings, enabled, queryFn: async () => unwrap(await api.GET('/api/v1/settings')) })

export function useUpdateSettings() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['SettingsUpdate']) => unwrap(await api.PATCH('/api/v1/settings', { body })),
    onSuccess: (settings) => qc.setQueryData(keys.settings, settings),
  })
}

// ---- Jobs ----

export type JobFilters = {
  q?: string
  company_id?: string
  location?: string
  workplace?: 'remote' | 'hybrid' | 'onsite' | 'unknown'
  seniority?: Schemas['SeniorityLevel']
  status?: 'open' | 'closed_evidence' | 'unknown'
  state?: 'new' | 'saved' | 'dismissed'
  include_dismissed?: boolean
  source_id?: string
  sort?: 'newest' | 'oldest' | 'posted' | 'last_seen' | 'title' | 'company' | 'match'
  fit?: 'all' | 'recommended' | 'low'
}

export const PAGE_SIZE = 50

export const useJobs = (filters: JobFilters, enabled = true) =>
  useInfiniteQuery({
    queryKey: [...keys.jobs, 'list', filters],
    enabled,
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ pageParam }) =>
      unwrap(await api.GET('/api/v1/jobs', { params: { query: { ...filters, cursor: pageParam, limit: PAGE_SIZE } } })),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  })

export const useJob = (id: string | null) =>
  useQuery({
    queryKey: keys.job(id ?? ''),
    enabled: id !== null,
    queryFn: async () => unwrap(await api.GET('/api/v1/jobs/{job_id}', { params: { path: { job_id: id! } } })),
  })

export function useUpdateJobState(jobId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['UserJobUpdate']) =>
      unwrap(await api.PATCH('/api/v1/jobs/{job_id}/user-state', { params: { path: { job_id: jobId } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.jobs }),
  })
}

// ---- Companies and contacts ----

export type CompanyFilters = {
  q?: string
  is_startup?: boolean
  city?: string
  sector?: string
  has_open_roles?: boolean
  watching?: boolean
  sort?: 'name' | 'open_jobs' | 'recent'
}

export const useCompanies = (filters: CompanyFilters) =>
  useInfiniteQuery({
    queryKey: [...keys.companies, 'list', filters],
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ pageParam }) =>
      unwrap(await api.GET('/api/v1/companies', { params: { query: { ...filters, cursor: pageParam, limit: PAGE_SIZE } } })),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  })

export const useCompany = (id: string | null) =>
  useQuery({
    queryKey: keys.company(id ?? ''),
    enabled: id !== null,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/companies/{company_id}', { params: { path: { company_id: id! } } })),
  })

export function useUpdateCompanyState(companyId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['UserCompanyUpdate']) =>
      unwrap(
        await api.PATCH('/api/v1/companies/{company_id}/user-state', { params: { path: { company_id: companyId } }, body }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.companies }),
  })
}

export function useCreateContact() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['ContactCreate']) => unwrap(await api.POST('/api/v1/contacts', { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.companies }),
  })
}

export function useUpdateContact() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: Schemas['ContactUpdate'] }) =>
      unwrap(await api.PATCH('/api/v1/contacts/{contact_id}', { params: { path: { contact_id: id } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.companies }),
  })
}

export function useDeleteContact() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.DELETE('/api/v1/contacts/{contact_id}', { params: { path: { contact_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.companies }),
  })
}

// ---- Sources ----

export const useSources = () =>
  useQuery({ queryKey: keys.sources, queryFn: async () => unwrap(await api.GET('/api/v1/sources')) })

export const useSourceRuns = (id: string | null) =>
  useQuery({
    queryKey: keys.runs(id ?? ''),
    enabled: id !== null,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/sources/{source_id}/runs', { params: { path: { source_id: id! }, query: { limit: 20 } } })),
  })

export function usePauseResumeSource() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, action }: { id: string; action: 'pause' | 'resume' }) =>
      unwrap(
        action === 'pause'
          ? await api.POST('/api/v1/sources/{source_id}/pause', { params: { path: { source_id: id } } })
          : await api.POST('/api/v1/sources/{source_id}/resume', { params: { path: { source_id: id } } }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.sources }),
  })
}

/** After a sync, refresh everything that may have changed. */
function refreshCatalog(qc: ReturnType<typeof useQueryClient>) {
  void qc.invalidateQueries({ queryKey: keys.sources })
  void qc.invalidateQueries({ queryKey: keys.jobs })
  void qc.invalidateQueries({ queryKey: keys.companies })
}

export function useSyncSource() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.POST('/api/v1/sources/{source_id}/sync', { params: { path: { source_id: id } } })),
    onSettled: () => refreshCatalog(qc),
  })
}

export function useSyncAll() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async () => unwrap(await api.POST('/api/v1/sources/sync')),
    onSettled: () => refreshCatalog(qc),
  })
}

export function useChangePassword() {
  return useMutation({
    mutationFn: async (body: Schemas['PasswordChangeRequest']) =>
      unwrap(await api.POST('/api/v1/auth/password', { body })),
  })
}

// ---- Applications ----

export type ApplicationStatusValue = Schemas['ApplicationSummary']['status']
export type ApplicationChannel = Schemas['ApplicationSummary']['channels'][number]

export type ApplicationFilters = {
  status?: ApplicationStatusValue[]
  kind?: 'posted' | 'spontaneous'
  channel?: ApplicationChannel
  has_open_follow_up?: boolean
  company_id?: string
  q?: string
  sort?: 'last_activity' | 'created' | 'applied' | 'company' | 'status'
}

/** Drops undefined values and empty arrays so the query string stays minimal. */
function cleanFilters(filters: ApplicationFilters) {
  return Object.fromEntries(
    Object.entries(filters).filter(([, v]) => v !== undefined && !(Array.isArray(v) && v.length === 0)),
  ) as ApplicationFilters
}

export function applicationsExportUrl(filters: ApplicationFilters): string {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(cleanFilters(filters))) {
    if (key === 'sort') continue
    for (const v of Array.isArray(value) ? value : [value]) query.append(key, String(v))
  }
  const qs = query.toString()
  return `/api/v1/applications/export.csv${qs ? `?${qs}` : ''}`
}

export const useApplications = (filters: ApplicationFilters, enabled = true) =>
  useInfiniteQuery({
    queryKey: [...keys.applications, 'list', cleanFilters(filters)],
    enabled,
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ pageParam }) =>
      unwrap(
        await api.GET('/api/v1/applications', {
          params: { query: { ...cleanFilters(filters), cursor: pageParam, limit: PAGE_SIZE } },
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  })

export const useBoard = (filters: ApplicationFilters, enabled = true) =>
  useQuery({
    queryKey: [...keys.applications, 'board', cleanFilters(filters)],
    enabled,
    queryFn: async () => unwrap(await api.GET('/api/v1/applications/board', { params: { query: cleanFilters(filters) } })),
  })

export const useApplication = (id: string | null) =>
  useQuery({
    queryKey: keys.application(id ?? ''),
    enabled: id !== null,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/applications/{application_id}', { params: { path: { application_id: id! } } })),
  })

/** Applications, overview numbers and follow-ups all derive from the same events. */
function refreshApplications(qc: ReturnType<typeof useQueryClient>) {
  void qc.invalidateQueries({ queryKey: keys.applications })
  void qc.invalidateQueries({ queryKey: keys.followUps })
  void qc.invalidateQueries({ queryKey: keys.overview })
}

export function useCreateApplication() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['ApplicationCreate']) => unwrap(await api.POST('/api/v1/applications', { body })),
    onSuccess: () => refreshApplications(qc),
  })
}

export function useLogSent() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['LogSent']) => unwrap(await api.POST('/api/v1/applications/log-sent', { body })),
    onSuccess: () => refreshApplications(qc),
  })
}

export function useUpdateApplication(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['ApplicationUpdate']) =>
      unwrap(await api.PATCH('/api/v1/applications/{application_id}', { params: { path: { application_id: id } }, body })),
    onSuccess: () => refreshApplications(qc),
  })
}

export function useChangeStatus() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, status }: { id: string; status: ApplicationStatusValue }) =>
      unwrap(
        await api.POST('/api/v1/applications/{application_id}/status', {
          params: { path: { application_id: id } },
          body: { status, idempotency_key: crypto.randomUUID() },
        }),
      ),
    onSuccess: () => refreshApplications(qc),
  })
}

export function useAddEvent(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['EventCreate']) =>
      unwrap(await api.POST('/api/v1/applications/{application_id}/events', { params: { path: { application_id: id } }, body })),
    onSuccess: () => refreshApplications(qc),
  })
}

export function useUndoEvent() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ applicationId, eventId }: { applicationId: string; eventId: string }) =>
      unwrap(
        await api.POST('/api/v1/applications/{application_id}/events/{event_id}/undo', {
          params: { path: { application_id: applicationId, event_id: eventId } },
        }),
      ),
    onSuccess: () => refreshApplications(qc),
  })
}

/** Contacts of a company; used by Log sent and the application drawer. */
export const useCompanyContacts = (companyId: string | null) =>
  useQuery({
    queryKey: keys.contacts(companyId ?? ''),
    enabled: companyId !== null,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/contacts', { params: { query: { company_id: companyId!, limit: 100 } } })),
  })

export function useAttachContact(applicationId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['ContactAttach']) =>
      unwrap(
        await api.POST('/api/v1/applications/{application_id}/contacts', {
          params: { path: { application_id: applicationId } },
          body,
        }),
      ),
    onSuccess: () => refreshApplications(qc),
  })
}

export function useDetachContact(applicationId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (contactId: string) =>
      unwrap(
        await api.DELETE('/api/v1/applications/{application_id}/contacts/{contact_id}', {
          params: { path: { application_id: applicationId, contact_id: contactId } },
        }),
      ),
    onSuccess: () => refreshApplications(qc),
  })
}

// ---- Follow-ups and overview ----

export const useFollowUps = (due: 'overdue' | 'due' | 'upcoming' | 'all' = 'all') =>
  useQuery({
    queryKey: [...keys.followUps, due],
    queryFn: async () => unwrap(await api.GET('/api/v1/follow-ups', { params: { query: { status: 'open', due, limit: 100 } } })),
  })

export function useFollowUpAction() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (
      action: { id: string; type: 'complete' | 'cancel' } | { id: string; type: 'snooze'; days: number },
    ) => {
      const path = { params: { path: { follow_up_id: action.id } } }
      if (action.type === 'snooze') {
        return unwrap(await api.POST('/api/v1/follow-ups/{follow_up_id}/snooze', { ...path, body: { days: action.days } }))
      }
      if (action.type === 'complete') return unwrap(await api.POST('/api/v1/follow-ups/{follow_up_id}/complete', path))
      return unwrap(await api.POST('/api/v1/follow-ups/{follow_up_id}/cancel', path))
    },
    onSuccess: () => refreshApplications(qc),
  })
}

export type OverviewPeriod = '7d' | '30d' | '90d'

export const useOverview = (period: OverviewPeriod) =>
  useQuery({
    queryKey: [...keys.overview, period],
    queryFn: async () => unwrap(await api.GET('/api/v1/overview', { params: { query: { period } } })),
  })

// ---- CV, tailoring and messages ----

export type ResumeVersion = Schemas['ResumeVersionOut']
export type ImportDraft = Schemas['ImportDraft']
export type MessageChannel = Schemas['MessageOut']['channel']

export const useAiStatus = () =>
  useQuery({ queryKey: keys.aiStatus, queryFn: async () => unwrap(await api.GET('/api/v1/ai/status')), staleTime: 60_000 })

export const useResumes = () =>
  useQuery({ queryKey: keys.resumes, queryFn: async () => unwrap(await api.GET('/api/v1/resumes')) })

export const useResume = (id: string | null) =>
  useQuery({
    queryKey: keys.resume(id ?? ''),
    enabled: id !== null,
    queryFn: async () => unwrap(await api.GET('/api/v1/resumes/{resume_id}', { params: { path: { resume_id: id! } } })),
  })

export const useResumeVersion = (id: string | null) =>
  useQuery({
    queryKey: keys.resumeVersion(id ?? ''),
    enabled: id !== null,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/resume-versions/{version_id}', { params: { path: { version_id: id! } } })),
  })

export const useVersionDiff = (id: string | null, against: string | null) =>
  useQuery({
    queryKey: keys.resumeDiff(id ?? '', against ?? ''),
    enabled: id !== null && against !== null,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/resume-versions/{version_id}/diff', {
          params: { path: { version_id: id! }, query: { against: against! } },
        }),
      ),
  })

/** Uploads the CV as multipart; the API returns a parsed draft and saves nothing else. */
export function useImportResume() {
  return useMutation({
    mutationFn: async (file: File) =>
      unwrap(
        await api.POST('/api/v1/resumes/import', {
          body: { file: file as unknown as string },
          bodySerializer: () => {
            const form = new FormData()
            form.append('file', file)
            return form
          },
        }),
      ),
  })
}

export function useConfirmImport() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['ImportConfirm']) =>
      unwrap(await api.POST('/api/v1/resumes/import/confirm', { body })),
    onSuccess: (result) => {
      void qc.invalidateQueries({ queryKey: keys.resumes })
      if (result.profile_version_id) {
        void qc.invalidateQueries({ queryKey: keys.profile })
        void qc.invalidateQueries({ queryKey: keys.versions })
      }
    },
  })
}

export function useEditVersion(versionId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['VersionEdit']) =>
      unwrap(
        await api.POST('/api/v1/resume-versions/{version_id}/edit', { params: { path: { version_id: versionId } }, body }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.resumes }),
  })
}

export function useRestoreVersion() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (versionId: string) =>
      unwrap(await api.POST('/api/v1/resume-versions/{version_id}/restore', { params: { path: { version_id: versionId } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.resumes }),
  })
}

export function useCreateExport() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: { versionId: string; format: 'pdf' | 'docx' }) =>
      unwrap(
        await api.POST('/api/v1/resume-versions/{version_id}/exports', {
          params: { path: { version_id: input.versionId } },
          body: { format: input.format },
        }),
      ),
    onSuccess: (out) => qc.invalidateQueries({ queryKey: keys.exports(out.resume_version_id) }),
  })
}

export const useExports = (versionId: string | null) =>
  useQuery({
    queryKey: keys.exports(versionId ?? ''),
    enabled: versionId !== null,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/resume-versions/{version_id}/exports', { params: { path: { version_id: versionId! } } })),
  })

export const useTailorings = (baseVersionId: string | null) =>
  useQuery({
    queryKey: [...keys.tailorings, 'list', baseVersionId],
    enabled: baseVersionId !== null,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/tailorings', { params: { query: { base_version_id: baseVersionId! } } })),
  })

export const useTailoring = (id: string | null) =>
  useQuery({
    queryKey: keys.tailoring(id ?? ''),
    enabled: id !== null,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/tailorings/{tailoring_id}', { params: { path: { tailoring_id: id! } } })),
  })

export function useCreateTailoring() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['TailoringCreate']) => unwrap(await api.POST('/api/v1/tailorings', { body })),
    onSuccess: (t) => qc.setQueryData(keys.tailoring(t.id), t),
  })
}

export function useAddPatch(tailoringId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['UserPatchCreate']) =>
      unwrap(await api.POST('/api/v1/tailorings/{tailoring_id}/patches', { params: { path: { tailoring_id: tailoringId } }, body })),
    onSuccess: (t) => qc.setQueryData(keys.tailoring(t.id), t),
  })
}

export function useDecidePatch(tailoringId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: { patchId: string; decision: Schemas['PatchDecision']['decision'] }) =>
      unwrap(
        await api.POST('/api/v1/tailorings/{tailoring_id}/patches/{patch_id}/decision', {
          params: { path: { tailoring_id: tailoringId, patch_id: input.patchId } },
          body: { decision: input.decision },
        }),
      ),
    onSuccess: (t) => qc.setQueryData(keys.tailoring(t.id), t),
  })
}

export function useMaterialise(tailoringId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async () =>
      unwrap(await api.POST('/api/v1/tailorings/{tailoring_id}/materialise', { params: { path: { tailoring_id: tailoringId } } })),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.tailorings })
      void qc.invalidateQueries({ queryKey: keys.resumes })
    },
  })
}

export function useDiscardTailoring(tailoringId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async () =>
      unwrap(await api.POST('/api/v1/tailorings/{tailoring_id}/discard', { params: { path: { tailoring_id: tailoringId } } })),
    onSuccess: (t) => qc.setQueryData(keys.tailoring(t.id), t),
  })
}

export type MessageFilters = { application_id?: string; company_id?: string; status?: 'draft' | 'used'; channel?: MessageChannel }

export const useMessages = (filters: MessageFilters, enabled = true) =>
  useQuery({
    queryKey: [...keys.messages, 'list', filters],
    enabled,
    queryFn: async () => unwrap(await api.GET('/api/v1/messages', { params: { query: { ...filters, limit: 100 } } })),
  })

export const useMessage = (id: string | null) =>
  useQuery({
    queryKey: [...keys.messages, 'detail', id],
    enabled: id !== null,
    queryFn: async () => unwrap(await api.GET('/api/v1/messages/{message_id}', { params: { path: { message_id: id! } } })),
  })

const refreshMessages = (qc: ReturnType<typeof useQueryClient>) => qc.invalidateQueries({ queryKey: keys.messages })

export function useGenerateMessage() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['MessageGenerate']) => unwrap(await api.POST('/api/v1/messages/generate', { body })),
    onSuccess: () => refreshMessages(qc),
  })
}

export function useCreateMessage() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['MessageCreate']) => unwrap(await api.POST('/api/v1/messages', { body })),
    onSuccess: () => refreshMessages(qc),
  })
}

export function useUpdateMessage() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: { id: string; body: Schemas['MessageUpdate'] }) =>
      unwrap(await api.PATCH('/api/v1/messages/{message_id}', { params: { path: { message_id: input.id } }, body: input.body })),
    onSuccess: () => refreshMessages(qc),
  })
}

export function useDeleteMessage() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.DELETE('/api/v1/messages/{message_id}', { params: { path: { message_id: id } } })),
    onSuccess: () => refreshMessages(qc),
  })
}

export function useMarkMessageUsed() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.POST('/api/v1/messages/{message_id}/mark-used', { params: { path: { message_id: id } } })),
    onSuccess: () => {
      void refreshMessages(qc)
      void qc.invalidateQueries({ queryKey: keys.resumes })
    },
  })
}
