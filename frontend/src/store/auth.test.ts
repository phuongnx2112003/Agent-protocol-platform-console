import { beforeEach, describe, expect, it } from 'vitest'
import { useAuthStore } from '@/store/auth'
import type { AuthUser } from '@/types'

const user: AuthUser = {
  id: 'user-1',
  username: 'editor',
  email: null,
  display_name: 'Editor',
  role: 'editor',
  permissions: ['agents:read', 'agents:write'],
  is_active: true,
  created_at: new Date(0).toISOString(),
  updated_at: new Date(0).toISOString(),
}

describe('auth store', () => {
  beforeEach(() => useAuthStore.setState({
    initialized: false,
    accessToken: '',
    expiresAt: 0,
    user: null,
  }))

  it('keeps access credentials in memory and resolves permissions', () => {
    useAuthStore.getState().setSession('access-token', 60, user)
    expect(useAuthStore.getState().initialized).toBe(true)
    expect(useAuthStore.getState().accessToken).toBe('access-token')
    expect(useAuthStore.getState().hasPermission('agents:write')).toBe(true)
    expect(useAuthStore.getState().hasPermission('agents:delete')).toBe(false)
  })

  it('clears authentication state on logout', () => {
    useAuthStore.getState().setSession('access-token', 60, user)
    useAuthStore.getState().clearSession()
    expect(useAuthStore.getState().accessToken).toBe('')
    expect(useAuthStore.getState().user).toBeNull()
  })
})
