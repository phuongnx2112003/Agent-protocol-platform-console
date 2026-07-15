import { useAuthStore } from '@/store/auth'
import type {
  AdminOverview,
  AgentDefinition,
  AuditLog,
  Capabilities,
  HealthResponse,
  MCPServerDefinition,
  PlatformUser,
  RemoteA2AAgent,
  TokenResponse,
} from '@/types'

const configuredBase = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '')
export const API_BASE_URL = configuredBase || ''

interface ErrorEnvelope {
  error?: {
    code?: string
    message?: string
    details?: unknown
    request_id?: string | null
  }
  detail?: unknown
}

export class ApiError extends Error {
  status: number
  code: string
  detail: unknown
  requestId: string | null

  constructor(status: number, payload: ErrorEnvelope | null) {
    const error = payload?.error
    const fallback = typeof payload?.detail === 'string'
      ? payload.detail
      : `API request failed with status ${status}`
    super(error?.message || fallback)
    this.status = status
    this.code = error?.code || `HTTP_${status}`
    this.detail = error?.details ?? payload?.detail ?? payload
    this.requestId = error?.request_id ?? null
  }
}

let refreshPromise: Promise<boolean> | null = null

export async function refreshSession(): Promise<boolean> {
  if (refreshPromise) return refreshPromise
  refreshPromise = (async () => {
    try {
      const response = await fetch(`${API_BASE_URL}/api/v1/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
      })
      if (!response.ok) return false
      const body = await response.json() as TokenResponse
      useAuthStore.getState().setSession(body.access_token, body.expires_in, body.user)
      return true
    } catch {
      return false
    } finally {
      refreshPromise = null
    }
  })()
  return refreshPromise
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  authenticated = true,
  retried = false,
): Promise<T> {
  const headers = new Headers(options.headers)
  if (options.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  if (authenticated) {
    const token = useAuthStore.getState().accessToken
    if (token) headers.set('Authorization', `Bearer ${token}`)
  }
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
    credentials: 'include',
  })
  if (response.status === 401 && authenticated && !retried && await refreshSession()) {
    return request<T>(path, options, authenticated, true)
  }
  const body = response.status === 204 ? null : await response.json().catch(() => null)
  if (!response.ok) {
    if (response.status === 401) useAuthStore.getState().clearSession()
    throw new ApiError(response.status, body as ErrorEnvelope | null)
  }
  return body as T
}

export async function streamAuthenticated(
  path: string,
  signal: AbortSignal,
  onEvent: (event: { event: string; data: string; id?: string }) => void,
): Promise<void> {
  const token = useAuthStore.getState().accessToken
  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    credentials: 'include',
    signal,
  })
  if (!response.ok || !response.body) {
    const body = await response.json().catch(() => null)
    throw new ApiError(response.status, body)
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let boundary = buffer.indexOf('\n\n')
    while (boundary >= 0) {
      const block = buffer.slice(0, boundary)
      buffer = buffer.slice(boundary + 2)
      const parsed = { event: 'message', data: '', id: undefined as string | undefined }
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) parsed.event = line.slice(6).trim()
        if (line.startsWith('data:')) parsed.data += line.slice(5).trim()
        if (line.startsWith('id:')) parsed.id = line.slice(3).trim()
      }
      if (parsed.data) onEvent(parsed)
      boundary = buffer.indexOf('\n\n')
    }
  }
}

export const api = {
  login: (username: string, password: string) =>
    request<TokenResponse>(
      '/api/v1/auth/login',
      { method: 'POST', body: JSON.stringify({ username, password }) },
      false,
    ),
  logout: () => request<void>('/api/v1/auth/logout', { method: 'POST' }),
  me: () => request<PlatformUser>('/api/v1/auth/me'),
  health: () => request<HealthResponse>('/health', {}, false),
  overview: () => request<AdminOverview>('/api/v1/admin/overview'),
  capabilities: () => request<Capabilities>('/api/v1/agents/capabilities'),
  agentSchema: () => request<Record<string, unknown>>('/api/v1/agents/schema'),
  agents: () => request<AgentDefinition[]>('/api/v1/admin/agents'),
  validateAgent: (definition: AgentDefinition) =>
    request<{ valid: boolean; normalized: AgentDefinition }>(
      '/api/v1/admin/agents/validate',
      { method: 'POST', body: JSON.stringify(definition) },
    ),
  saveAgent: (definition: AgentDefinition, overwrite: boolean) =>
    request<Record<string, unknown>>(
      `/api/v1/admin/agents/${encodeURIComponent(definition.agent_id)}/${definition.version}`,
      { method: 'PUT', body: JSON.stringify({ definition, overwrite }) },
    ),
  deleteAgent: (agentId: string, version: number) =>
    request<Record<string, unknown>>(
      `/api/v1/admin/agents/${encodeURIComponent(agentId)}/${version}`,
      { method: 'DELETE' },
    ),
  mcpServers: () => request<{ servers: MCPServerDefinition[] }>('/api/v1/admin/mcp-servers'),
  saveMcpServers: (servers: MCPServerDefinition[]) =>
    request<Record<string, unknown>>(
      '/api/v1/admin/mcp-servers',
      { method: 'PUT', body: JSON.stringify({ servers }) },
    ),
  a2aRemotes: () => request<{ agents: RemoteA2AAgent[] }>('/api/v1/admin/a2a-remotes'),
  saveA2ARemotes: (agents: RemoteA2AAgent[]) =>
    request<Record<string, unknown>>(
      '/api/v1/admin/a2a-remotes',
      { method: 'PUT', body: JSON.stringify({ agents }) },
    ),
  assets: () => request<{ skills: string[]; memory: string[] }>('/api/v1/admin/assets'),
  reload: () => request<Record<string, unknown>>('/api/v1/admin/reload', { method: 'POST' }),
  users: () => request<PlatformUser[]>('/api/v1/admin/users'),
  createUser: (payload: {
    username: string
    password: string
    email?: string | null
    display_name: string
    role: string
  }) => request<PlatformUser>('/api/v1/admin/users', { method: 'POST', body: JSON.stringify(payload) }),
  updateUser: (userId: string, payload: Record<string, unknown>) =>
    request<PlatformUser>(`/api/v1/admin/users/${encodeURIComponent(userId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  auditLogs: (params = new URLSearchParams()) =>
    request<AuditLog[]>(`/api/v1/admin/audit-logs?${params.toString()}`),
  submitMessage: (
    threadId: string,
    body: {
      content: string
      mode: string
      agent_id: string
      agent_version: number
      target_run_id?: string | null
      context?: Record<string, unknown>
    },
  ) => request<Record<string, any>>(
    `/api/v1/threads/${encodeURIComponent(threadId)}/messages`,
    { method: 'POST', body: JSON.stringify(body) },
  ),
  cancelThread: (threadId: string) => request<Record<string, any>>(
    `/api/v1/threads/${encodeURIComponent(threadId)}/cancel`,
    { method: 'POST' },
  ),
  threadStatus: (threadId: string) => request<Record<string, any>>(
    `/api/v1/threads/${encodeURIComponent(threadId)}/status`,
  ),
  a2uiAction: (threadId: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(
      `/api/v1/threads/${encodeURIComponent(threadId)}/a2ui/actions`,
      { method: 'POST', body: JSON.stringify(body) },
    ),
}
