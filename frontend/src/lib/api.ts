import { useAuthStore } from '@/store/auth'
import type {
  AdminOverview,
  AgentDefinition,
  Capabilities,
  HealthResponse,
  MCPServerDefinition,
  RemoteA2AAgent,
} from '@/types'

const configuredBase = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '')
export const API_BASE_URL = configuredBase || ''

export class ApiError extends Error {
  status: number
  detail: unknown

  constructor(status: number, detail: unknown) {
    super(typeof detail === 'string' ? detail : `API request failed with status ${status}`)
    this.status = status
    this.detail = detail
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  admin = false,
): Promise<T> {
  const headers = new Headers(options.headers)
  if (options.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  if (admin) {
    const key = useAuthStore.getState().adminKey
    if (key) headers.set('X-Admin-Key', key)
  }
  const response = await fetch(`${API_BASE_URL}${path}`, { ...options, headers })
  const body = response.status === 204 ? null : await response.json().catch(() => null)
  if (!response.ok) {
    throw new ApiError(response.status, body?.detail ?? body ?? response.statusText)
  }
  return body as T
}

export const api = {
  verifyAdminKey: (adminKey: string) =>
    request<AdminOverview>(
      '/api/v1/admin/overview',
      { headers: { 'X-Admin-Key': adminKey } },
      false,
    ),
  health: () => request<HealthResponse>('/health'),
  overview: () => request<AdminOverview>('/api/v1/admin/overview', {}, true),
  capabilities: () => request<Capabilities>('/api/v1/agents/capabilities'),
  agentSchema: () => request<Record<string, unknown>>('/api/v1/agents/schema'),
  agents: () => request<AgentDefinition[]>('/api/v1/admin/agents', {}, true),
  validateAgent: (definition: AgentDefinition) =>
    request<{ valid: boolean; normalized: AgentDefinition }>(
      '/api/v1/admin/agents/validate',
      { method: 'POST', body: JSON.stringify(definition) },
      true,
    ),
  saveAgent: (definition: AgentDefinition, overwrite: boolean) =>
    request<Record<string, unknown>>(
      `/api/v1/admin/agents/${encodeURIComponent(definition.agent_id)}/${definition.version}`,
      {
        method: 'PUT',
        body: JSON.stringify({ definition, overwrite }),
      },
      true,
    ),
  deleteAgent: (agentId: string, version: number) =>
    request<Record<string, unknown>>(
      `/api/v1/admin/agents/${encodeURIComponent(agentId)}/${version}`,
      { method: 'DELETE' },
      true,
    ),
  mcpServers: () =>
    request<{ servers: MCPServerDefinition[] }>('/api/v1/admin/mcp-servers', {}, true),
  saveMcpServers: (servers: MCPServerDefinition[]) =>
    request<Record<string, unknown>>(
      '/api/v1/admin/mcp-servers',
      { method: 'PUT', body: JSON.stringify({ servers }) },
      true,
    ),
  a2aRemotes: () =>
    request<{ agents: RemoteA2AAgent[] }>('/api/v1/admin/a2a-remotes', {}, true),
  saveA2ARemotes: (agents: RemoteA2AAgent[]) =>
    request<Record<string, unknown>>(
      '/api/v1/admin/a2a-remotes',
      { method: 'PUT', body: JSON.stringify({ agents }) },
      true,
    ),
  assets: () => request<{ skills: string[]; memory: string[] }>('/api/v1/admin/assets', {}, true),
  reload: () => request<Record<string, unknown>>('/api/v1/admin/reload', { method: 'POST' }, true),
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
  ) =>
    request<Record<string, any>>(
      `/api/v1/threads/${encodeURIComponent(threadId)}/messages`,
      { method: 'POST', body: JSON.stringify(body) },
    ),
  cancelThread: (threadId: string) =>
    request<Record<string, any>>(
      `/api/v1/threads/${encodeURIComponent(threadId)}/cancel`,
      { method: 'POST' },
    ),
  threadStatus: (threadId: string) =>
    request<Record<string, any>>(`/api/v1/threads/${encodeURIComponent(threadId)}/status`),
  a2uiAction: (threadId: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(
      `/api/v1/threads/${encodeURIComponent(threadId)}/a2ui/actions`,
      { method: 'POST', body: JSON.stringify(body) },
    ),
}
