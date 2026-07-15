import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from '@/components/AppShell'
import { A2ARemotesPage } from '@/pages/A2ARemotesPage'
import { AgentEditorPage } from '@/pages/AgentEditorPage'
import { AgentsPage } from '@/pages/AgentsPage'
import { DashboardPage } from '@/pages/DashboardPage'
import { McpPage } from '@/pages/McpPage'
import { PlaygroundPage } from '@/pages/PlaygroundPage'
import { ProtocolsPage } from '@/pages/ProtocolsPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { UnlockPage } from '@/pages/UnlockPage'
import { useAuthStore } from '@/store/auth'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 10_000, retry: 1, refetchOnWindowFocus: false },
    mutations: { retry: 0 },
  },
})

export default function App() {
  const adminKey = useAuthStore((state) => state.adminKey)
  if (!adminKey) return <UnlockPage />

  return (
    <QueryClientProvider client={queryClient}>
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<DashboardPage />} />
          <Route path="agents" element={<AgentsPage />} />
          <Route path="agents/new" element={<AgentEditorPage />} />
          <Route path="agents/:agentId/:version" element={<AgentEditorPage />} />
          <Route path="mcp" element={<McpPage />} />
          <Route path="a2a" element={<A2ARemotesPage />} />
          <Route path="playground" element={<PlaygroundPage />} />
          <Route path="protocols" element={<ProtocolsPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </QueryClientProvider>
  )
}
