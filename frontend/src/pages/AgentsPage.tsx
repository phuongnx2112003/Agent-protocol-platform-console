import { useQuery } from '@tanstack/react-query'
import { Bot, Copy, Plus, Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, ApiError } from '@/lib/api'
import { Badge, Button, Card, EmptyState, Input, LoadingBlock, PageHeader } from '@/components/ui'
import { emptyAgent } from '@/lib/defaults'
import { useAuthStore } from '@/store/auth'

export function AgentsPage() {
  const navigate = useNavigate()
  const canWrite = useAuthStore((state) => state.hasPermission('agents:write'))
  const query = useQuery({ queryKey: ['agents'], queryFn: api.agents })
  const [search, setSearch] = useState('')

  const rows = useMemo(() => {
    const normalized = search.toLowerCase().trim()
    return (query.data ?? []).filter((agent) =>
      !normalized || [agent.agent_id, agent.name, agent.description, ...agent.tags].join(' ').toLowerCase().includes(normalized),
    )
  }, [query.data, search])

  const createAgent = () => {
    sessionStorage.setItem('agent-draft', JSON.stringify(emptyAgent()))
    navigate('/agents/new')
  }

  if (query.isLoading) return <LoadingBlock />
  if (query.error) return <div className="alert alert-danger">{query.error instanceof ApiError ? `${query.error.code}: ${query.error.message}` : 'Không thể tải danh sách agent.'}</div>

  return (
    <>
      <PageHeader
        title="Quản lý Agents"
        description="Mỗi agent được version hóa và compile động từ JSON definition."
        actions={canWrite ? <Button onClick={createAgent}><Plus size={16} />Tạo agent</Button> : undefined}
      />
      <Card className="toolbar-card">
        <div className="search-box"><Search size={17} /><Input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Tìm agent, tag hoặc mô tả…" /></div>
        <Badge tone="info">{rows.length} definitions</Badge>
      </Card>
      {!rows.length ? (
        <EmptyState title="Chưa có agent phù hợp" description="Tạo definition đầu tiên hoặc thay đổi điều kiện tìm kiếm." action={canWrite ? <Button onClick={createAgent}>Tạo agent</Button> : undefined} />
      ) : (
        <div className="agent-grid">
          {rows.map((agent) => (
            <Card key={`${agent.agent_id}:${agent.version}`} className="agent-card">
              <div className="agent-card-top">
                <div className="agent-avatar"><Bot size={21} /></div>
                <div className="agent-title"><h3>{agent.name}</h3><code>{agent.agent_id}:v{agent.version}</code></div>
                <Badge tone={agent.enabled ? 'success' : 'neutral'}>{agent.enabled ? 'Enabled' : 'Disabled'}</Badge>
              </div>
              <p>{agent.description || 'Không có mô tả.'}</p>
              <div className="chip-row">
                <Badge>{agent.backend.kind}</Badge>
                <Badge>{agent.model.registry_name || agent.model.model_name}</Badge>
                {agent.tool_names.slice(0, 3).map((tool) => <Badge key={tool} tone="info">{tool}</Badge>)}
              </div>
              <div className="agent-stats">
                <span>{agent.subagents.length + agent.registered_subagent_names.length} subagents</span>
                <span>{agent.mcp.server_names.length} MCP</span>
                <span>{agent.middleware.length} middleware</span>
              </div>
              <div className="card-actions">
                <Link className="button button-secondary button-sm" to={`/agents/${agent.agent_id}/${agent.version}`}>Chỉnh sửa</Link>
                {canWrite ? <Button variant="ghost" size="sm" onClick={() => {
                  const copy = structuredClone(agent)
                  copy.version += 1
                  copy.name += ' Copy'
                  sessionStorage.setItem('agent-draft', JSON.stringify(copy))
                  navigate('/agents/new')
                }}><Copy size={15} />Clone version</Button> : null}
              </div>
            </Card>
          ))}
        </div>
      )}
    </>
  )
}
