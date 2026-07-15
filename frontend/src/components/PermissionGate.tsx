import type { ReactNode } from 'react'
import { useAuthStore } from '@/store/auth'

export function PermissionGate({ permission, children, fallback = null }: {
  permission: string
  children: ReactNode
  fallback?: ReactNode
}) {
  const allowed = useAuthStore((state) => state.hasPermission(permission))
  return allowed ? children : fallback
}
