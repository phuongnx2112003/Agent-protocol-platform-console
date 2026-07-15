import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Network, Plus, Save, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Badge, Button, Card, Field, Input, LoadingBlock, PageHeader, Textarea } from '@/components/ui'
import { api, ApiError } from '@/lib/api'
import type { RemoteA2AAgent } from '@/types'

const emptyRemote = (): RemoteA2AAgent => ({
  remote_agent_id: 'remote-agent',
  base_url: 'http://localhost:9001',
  enabled: true,
  description: '',
})

export function A2ARemotesPage() {
  const queryClient = useQueryClient()
  const query = useQuery({ queryKey: ['a2a-remotes'], queryFn: api.a2aRemotes })
  const [agents, setAgents] = useState<RemoteA2AAgent[]>([])
  const [selected, setSelected] = useState(0)
  const [message, setMessage] = useState('')

  useEffect(() => { if (query.data) setAgents(query.data.agents) }, [query.data])
  const mutation = useMutation({
    mutationFn: () => api.saveA2ARemotes(agents),
    onSuccess: async () => {
      setMessage('Đã cập nhật allowlist A2A remote agents.')
      await queryClient.invalidateQueries({ queryKey: ['a2a-remotes'] })
    },
    onError: (error) => setMessage(error instanceof ApiError ? error.message : 'Không thể lưu A2A configuration'),
  })

  if (query.isLoading) return <LoadingBlock />
  const current = agents[selected]
  const updateCurrent = (value: RemoteA2AAgent) => setAgents((items) => items.map((item, index) => index === selected ? value : item))

  return (
    <>
      <PageHeader
        title="A2A Remote Agents"
        description="Chỉ remote agent nằm trong allowlist mới có thể được tool delegation gọi tới."
        actions={<><Button variant="secondary" onClick={() => { setAgents((items) => [...items, emptyRemote()]); setSelected(agents.length) }}><Plus size={16} />Thêm remote</Button><Button onClick={() => mutation.mutate()}><Save size={16} />Lưu tất cả</Button></>}
      />
      {message ? <div className="alert alert-info">{message}</div> : null}
      <div className="management-layout">
        <Card className="management-list">
          {agents.map((agent, index) => (
            <button className={index === selected ? 'selected' : ''} key={`${agent.remote_agent_id}-${index}`} onClick={() => setSelected(index)}>
              <span className="list-icon"><Network size={17} /></span>
              <span><strong>{agent.remote_agent_id}</strong><small>{agent.base_url}</small></span>
              <Badge tone={agent.enabled ? 'success' : 'neutral'}>{agent.enabled ? 'On' : 'Off'}</Badge>
            </button>
          ))}
          {!agents.length ? <p className="muted">Chưa có remote agent.</p> : null}
        </Card>
        {current ? (
          <Card>
            <div className="card-header"><h2>{current.remote_agent_id}</h2><Button variant="danger" size="sm" onClick={() => { setAgents((items) => items.filter((_, index) => index !== selected)); setSelected(Math.max(0, selected - 1)) }}><Trash2 size={15} />Xóa</Button></div>
            <div className="form-grid">
              <Field label="Remote agent ID"><Input value={current.remote_agent_id} onChange={(event) => updateCurrent({ ...current, remote_agent_id: event.target.value })} /></Field>
              <Field label="Base URL"><Input value={current.base_url} onChange={(event) => updateCurrent({ ...current, base_url: event.target.value })} /></Field>
              <Field label="Mô tả" className="span-2"><Textarea rows={5} value={current.description} onChange={(event) => updateCurrent({ ...current, description: event.target.value })} /></Field>
              <label className="switch-row"><input type="checkbox" checked={current.enabled} onChange={(event) => updateCurrent({ ...current, enabled: event.target.checked })} /><span>Cho phép delegation</span></label>
            </div>
          </Card>
        ) : <Card><p className="muted">Chọn hoặc tạo một remote agent.</p></Card>}
      </div>
    </>
  )
}
