import { useEffect, type ReactNode } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from '@/components/AppShell'
import { LoadingBlock } from '@/components/ui'
import { refreshSession } from '@/lib/api'
import { A2ARemotesPage } from '@/pages/A2ARemotesPage'
import { AgentEditorPage } from '@/pages/AgentEditorPage'
import { AgentsPage } from '@/pages/AgentsPage'
import { AuditPage } from '@/pages/AuditPage'
import { DashboardPage } from '@/pages/DashboardPage'
import { LoginPage } from '@/pages/LoginPage'
import { LLMProvidersPage } from '@/pages/LLMProvidersPage'
import { McpPage } from '@/pages/McpPage'
import { PlaygroundPage } from '@/pages/PlaygroundPage'
import { ProtocolsPage } from '@/pages/ProtocolsPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { ToolsPage } from '@/pages/ToolsPage'
import { UsersPage } from '@/pages/UsersPage'
import { useAuthStore } from '@/store/auth'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 10_000, retry: 1, refetchOnWindowFocus: false },
    mutations: { retry: 0 },
  },
})

function AuthorizedRoute({ permission, children }: { permission: string; children: ReactNode }) {
  const allowed = useAuthStore((state) => state.hasPermission(permission))
  return allowed ? children : <Navigate to="/" replace />
}

export default function App() {
  const initialized = useAuthStore((state) => state.initialized)
  const accessToken = useAuthStore((state) => state.accessToken)
  const setInitialized = useAuthStore((state) => state.setInitialized)

  useEffect(() => {
    if (initialized) return
    void refreshSession().finally(() => setInitialized(true))
  }, [initialized, setInitialized])

  if (!initialized) return <LoadingBlock label="Đang khôi phục phiên đăng nhập…" />
  return (
    <QueryClientProvider client={queryClient}>
      {!accessToken ? <LoginPage /> : (
        <Routes>
          <Route element={<AppShell />}>
            <Route index element={<DashboardPage />} />
            <Route path="agents" element={<AuthorizedRoute permission="agents:read"><AgentsPage /></AuthorizedRoute>} />
            <Route path="agents/new" element={<AuthorizedRoute permission="agents:write"><AgentEditorPage /></AuthorizedRoute>} />
            <Route path="agents/:agentId/:version" element={<AuthorizedRoute permission="agents:read"><AgentEditorPage /></AuthorizedRoute>} />
            <Route path="llm-providers" element={<AuthorizedRoute permission="models:read"><LLMProvidersPage /></AuthorizedRoute>} />
            <Route path="tools" element={<AuthorizedRoute permission="tools:read"><ToolsPage /></AuthorizedRoute>} />
            <Route path="mcp" element={<AuthorizedRoute permission="mcp:read"><McpPage /></AuthorizedRoute>} />
            <Route path="a2a" element={<AuthorizedRoute permission="a2a:read"><A2ARemotesPage /></AuthorizedRoute>} />
            <Route path="playground" element={<AuthorizedRoute permission="playground:use"><PlaygroundPage /></AuthorizedRoute>} />
            <Route path="protocols" element={<ProtocolsPage />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="users" element={<AuthorizedRoute permission="users:read"><UsersPage /></AuthorizedRoute>} />
            <Route path="audit" element={<AuthorizedRoute permission="audit:read"><AuditPage /></AuthorizedRoute>} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      )}
    </QueryClientProvider>
  )
}
