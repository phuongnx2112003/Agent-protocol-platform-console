import { useQuery } from '@tanstack/react-query'
import { Boxes, Cable, Copy, MonitorUp, Network } from 'lucide-react'
import { api, API_BASE_URL } from '@/lib/api'
import { Badge, Button, Card, LoadingBlock, PageHeader } from '@/components/ui'

export function ProtocolsPage() {
  const health = useQuery({ queryKey: ['health'], queryFn: api.health })
  if (health.isLoading) return <LoadingBlock />
  if (!health.data) return <div className="alert alert-danger">Không thể đọc protocol status.</div>

  const rows = [
    {
      name: 'A2A',
      enabled: health.data.protocols.a2a,
      endpoint: `${API_BASE_URL || window.location.origin}/a2a/`,
      description: 'Agent-to-agent discovery, task execution và artifact streaming.',
      icon: Network,
    },
    {
      name: 'AG-UI',
      enabled: health.data.protocols.ag_ui,
      endpoint: `${API_BASE_URL || window.location.origin}/api/ag-ui`,
      description: 'Event protocol giữa agent backend và generative UI client.',
      icon: Cable,
    },
    {
      name: 'A2UI',
      enabled: health.data.protocols.a2ui,
      endpoint: `${API_BASE_URL || window.location.origin}/api/v1/a2ui/catalogs`,
      description: 'Declarative UI envelopes và trusted catalog renderer.',
      icon: MonitorUp,
    },
  ]

  return (
    <>
      <PageHeader title="Protocol Center" description="Quan sát các adapter được bật và endpoint public của nền tảng." />
      <div className="protocol-card-grid">
        {rows.map(({ name, enabled, endpoint, description, icon: Icon }) => (
          <Card key={name} className="protocol-card">
            <div className="protocol-card-icon"><Icon size={24} /></div>
            <div className="card-header"><h2>{name}</h2><Badge tone={enabled ? 'success' : 'neutral'}>{enabled ? 'Enabled' : 'Disabled'}</Badge></div>
            <p>{description}</p>
            <div className="endpoint-box"><code>{endpoint}</code><Button size="sm" variant="ghost" onClick={() => navigator.clipboard.writeText(endpoint)}><Copy size={15} /></Button></div>
          </Card>
        ))}
      </div>
      <Card>
        <div className="card-header"><h2><Boxes size={19} />Boundary architecture</h2></div>
        <div className="architecture-flow">
          <span>Client / Remote Agent</span><b>→</b><span>A2A · AG-UI · A2UI adapters</span><b>→</b><span>Coordinator</span><b>→</b><span>Deep Agent Runtime</span>
        </div>
      </Card>
    </>
  )
}
