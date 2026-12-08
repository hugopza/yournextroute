import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export const keys = {
  authStatus: ['auth', 'status'] as const,
  me: ['me'] as const,
  settings: ['settings'] as const,
  profile: ['profile'] as const,
  versions: ['profile', 'versions'] as const,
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
