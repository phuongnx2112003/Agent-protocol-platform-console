import { create } from 'zustand'
import type { AuthUser } from '@/types'

interface AuthState {
  initialized: boolean
  accessToken: string
  expiresAt: number
  user: AuthUser | null
  adminKey: string | null;
  setInitialized: (initialized: boolean) => void
  setSession: (accessToken: string, expiresIn: number, user: AuthUser) => void
  setUser: (user: AuthUser) => void
  setAdminKey: (key: string) => void;
  clearSession: () => void
  hasPermission: (permission: string) => boolean
}

export const useAuthStore = create<AuthState>()((set, get) => ({
  initialized: false,
  accessToken: '',
  expiresAt: 0,
  user: null,
    adminKey: null,
  setInitialized: (initialized) => set({ initialized }),
  setSession: (accessToken, expiresIn, user) => set({
    initialized: true,
    accessToken,
    expiresAt: Date.now() + expiresIn * 1000,
    user,
  }),
  setUser: (user) => set({ user }),
  clearSession: () => set({ initialized: true, accessToken: '', expiresAt: 0, user: null }),
  setAdminKey: (key) => set({ adminKey: key }),
  hasPermission: (permission) => Boolean(get().user?.permissions.includes(permission)),
}))
