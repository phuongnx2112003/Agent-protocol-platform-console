import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { RefreshCw, RotateCw } from 'lucide-react'
import { api } from '@/lib/api'
import { Badge, Button, Card, LoadingBlock, PageHeader } from '@/components/ui'

export function SettingsPage() {
  const queryClient = useQueryClient()
  const capabilities = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  const schema = useQuery({ queryKey: ['agent-schema'], queryFn: api.agentSchema })
  const reload = useMutation({
    mutationFn: api.reload,
    onSuccess: async () => {
      await queryClient.invalidateQueries()
    },
  })

  if (capabilities.isLoading || schema.isLoading) return <LoadingBlock />
  if (!capabilities.data) return <div className="alert alert-danger">Không thể tải capabilities.</div>

  const entries = Object.entries(capabilities.data) as Array<[string, string[]]>
  return (
    <>
      <PageHeader
        title="Capabilities Registry"
        description="Các component mà agent JSON được phép tham chiếu. JSON không được import Python tùy ý."
        actions={<Button onClick={() => reload.mutate()} disabled={reload.isPending}><RotateCw size={16} />Reload backend config</Button>}
      />
      {reload.isSuccess ? <div className="alert alert-success"><RefreshCw size={16} />Đã reload toàn bộ agent, MCP và A2A registry.</div> : null}
      <div className="capability-grid">
        {entries.map(([name, values]) => (
          <Card key={name}>
            <div className="card-header"><h2>{name.replaceAll('_', ' ')}</h2><Badge>{values.length}</Badge></div>
            <div className="chip-row large">
              {values.length ? values.map((value) => <Badge key={value} tone="info">{value}</Badge>) : <span className="muted">Chưa đăng ký component.</span>}
            </div>
          </Card>
        ))}
      </div>
      <Card>
        <div className="card-header"><h2>AgentDefinition JSON Schema</h2><Badge>{Object.keys(schema.data ?? {}).length} top-level keys</Badge></div>
        <details><summary>Mở JSON Schema</summary><pre className="schema-viewer">{JSON.stringify(schema.data, null, 2)}</pre></details>
      </Card>
    </>
  )
}
