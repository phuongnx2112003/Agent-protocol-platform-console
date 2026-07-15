import { create } from 'zustand'
import type { AuthUser } from '@/types'

interface AuthState {
  initialized: boolean
  accessToken: string
  expiresAt: number
  user: AuthUser | null
  setInitialized: (initialized: boolean) => void
  setSession: (accessToken: string, expiresIn: number, user: AuthUser) => void
  clearSession: () => void
  hasPermission: (permission: string) => boolean
}

export const useAuthStore = create<AuthState>()((set, get) => ({
  initialized: false,
  accessToken: '',
  expiresAt: 0,
  user: null,
  setInitialized: (initialized) => set({ initialized }),
  setSession: (accessToken, expiresIn, user) => set({
    initialized: true,
    accessToken,
    expiresAt: Date.now() + expiresIn * 1000,
    user,
  }),
  clearSession: () => set({ initialized: true, accessToken: '', expiresAt: 0, user: null }),
  hasPermission: (permission) => Boolean(get().user?.permissions.includes(permission)),
}))
