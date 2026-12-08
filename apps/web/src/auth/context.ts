import { createContext, useContext } from 'react'
import type { Schemas } from '@/api/client'

export type AuthValue = {
  user: Schemas['UserOut']
  logout: () => void
}

export const AuthContext = createContext<AuthValue | null>(null)

/** Null outside an authenticated session (e.g. isolated component tests). */
export const useAuth = () => useContext(AuthContext)
