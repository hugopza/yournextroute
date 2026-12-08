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
  sources: ['sources'] as const,
  runs: (id: string) => ['sources', 'runs', id] as const,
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
  sort?: 'newest' | 'oldest' | 'posted' | 'last_seen' | 'title' | 'company'
}

export const PAGE_SIZE = 50

export const useJobs = (filters: JobFilters) =>
  useInfiniteQuery({
    queryKey: [...keys.jobs, 'list', filters],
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
