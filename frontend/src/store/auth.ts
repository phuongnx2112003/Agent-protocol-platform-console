import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'

interface AuthState {
  adminKey: string
  setAdminKey: (value: string) => void
  clearAdminKey: () => void
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      adminKey: '',
      setAdminKey: (adminKey) => set({ adminKey }),
      clearAdminKey: () => set({ adminKey: '' }),
    }),
    {
      name: 'agent-platform-admin-auth',
      storage: createJSONStorage(() => sessionStorage),
    },
  ),
)
