import { useQuery } from '@tanstack/react-query'
import { Activity, Bot, Cable, Layers3, Network, RefreshCw, Wrench } from 'lucide-react'
import { api } from '@/lib/api'
import { Badge, Button, Card, LoadingBlock, PageHeader } from '@/components/ui'

export function DashboardPage() {
  const overview = useQuery({ queryKey: ['overview'], queryFn: api.overview, refetchInterval: 15_000 })
  const health = useQuery({ queryKey: ['health'], queryFn: api.health, refetchInterval: 15_000 })

  if (overview.isLoading || health.isLoading) return <LoadingBlock />
  if (overview.error || health.error || !overview.data || !health.data) {
    return <div className="alert alert-danger">Không thể tải trạng thái hệ thống.</div>
  }

  const data = overview.data
  const cards = [
    { label: 'Agent definitions', value: data.agents.definitions, meta: `${data.agents.enabled} đang bật`, icon: Bot },
    { label: 'Agent identities', value: data.agents.identities, meta: 'Agent ID duy nhất', icon: Layers3 },
    { label: 'Tools', value: data.capabilities.tools, meta: 'Server-side allowlist', icon: Wrench },
    { label: 'MCP servers', value: data.capabilities.mcp_servers, meta: 'Đang enabled', icon: Cable },
    { label: 'Middleware', value: data.capabilities.middleware, meta: 'Factory đã đăng ký', icon: Activity },
    { label: 'Subagents', value: data.capabilities.registered_subagents, meta: 'Compiled registry', icon: Network },
  ]

  return (
    <>
      <PageHeader
        title="Tổng quan hệ thống"
        description={`Revision cấu hình #${data.config_revision}`}
        actions={<Button variant="secondary" onClick={() => void Promise.all([overview.refetch(), health.refetch()])}><RefreshCw size={16} />Làm mới</Button>}
      />
      <div className="metric-grid">
        {cards.map(({ label, value, meta, icon: Icon }) => (
          <Card key={label} className="metric-card">
            <div className="metric-icon"><Icon size={20} /></div>
            <div><span>{label}</span><strong>{value}</strong><small>{meta}</small></div>
          </Card>
        ))}
      </div>
      <div className="two-column">
        <Card>
          <div className="card-header"><h2>Trạng thái protocol</h2><Badge tone="success">Backend online</Badge></div>
          <div className="protocol-list">
            {Object.entries(data.protocols).map(([name, enabled]) => (
              <div key={name}><span>{name.replace('_', '-').toUpperCase()}</span><Badge tone={enabled ? 'success' : 'neutral'}>{enabled ? 'Enabled' : 'Disabled'}</Badge></div>
            ))}
          </div>
        </Card>
        <Card>
          <div className="card-header"><h2>Kiến trúc lưu trữ</h2></div>
          <dl className="definition-list">
            <div><dt>Redis</dt><dd>Run control, queue, event stream, distributed lock</dd></div>
            <div><dt>PostgreSQL</dt><dd>LangGraph checkpoints và conversation state</dd></div>
            <div><dt>JSON definitions</dt><dd>Agent, MCP và A2A remote configuration</dd></div>
          </dl>
        </Card>
      </div>
    </>
  )
}
