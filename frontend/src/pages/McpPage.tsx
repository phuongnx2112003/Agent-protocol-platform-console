import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Cable, Plus, Save, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { JsonEditor } from '@/components/JsonEditor'
import { Badge, Button, Card, Field, Input, LoadingBlock, PageHeader, Select } from '@/components/ui'
import { api, ApiError } from '@/lib/api'
import type { MCPServerDefinition } from '@/types'
import { useAuthStore } from '@/store/auth'

const emptyServer = (): MCPServerDefinition => ({
  name: 'new-mcp-server',
  transport: 'streamable_http',
  enabled: true,
  url: 'http://localhost:9000/mcp',
  command: null,
  args: [],
  cwd: null,
  env: {},
  env_from_secrets: {},
  headers: {},
  headers_from_secrets: {},
})

export function McpPage() {
  const canWrite = useAuthStore((state) => state.hasPermission('mcp:write'))
  const queryClient = useQueryClient()
  const query = useQuery({ queryKey: ['mcp-servers'], queryFn: api.mcpServers })
  const [servers, setServers] = useState<MCPServerDefinition[]>([])
  const [selected, setSelected] = useState(0)
  const [message, setMessage] = useState('')

  useEffect(() => { if (query.data) setServers(query.data.servers) }, [query.data])
  const mutation = useMutation({
    mutationFn: () => api.saveMcpServers(servers),
    onSuccess: async () => {
      setMessage('Đã lưu MCP configuration và reload agent registry.')
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['mcp-servers'] }),
        queryClient.invalidateQueries({ queryKey: ['capabilities'] }),
      ])
    },
    onError: (error) => setMessage(error instanceof ApiError ? error.message : 'Không thể lưu MCP configuration'),
  })

  if (query.isLoading) return <LoadingBlock />
  if (query.error) return <div className="alert alert-danger">{query.error instanceof ApiError ? `${query.error.code}: ${query.error.message}` : 'Không thể tải MCP configuration.'}</div>
  const current = servers[selected]
  const updateCurrent = (value: MCPServerDefinition) => setServers((items) => items.map((item, index) => index === selected ? value : item))

  return (
    <>
      <PageHeader
        title="MCP Servers"
        description="Quản lý allowlist kết nối MCP. Secret chỉ được tham chiếu bằng tên biến môi trường."
        actions={canWrite ? <><Button variant="secondary" onClick={() => { setServers((items) => [...items, emptyServer()]); setSelected(servers.length) }}><Plus size={16} />Thêm server</Button><Button disabled={mutation.isPending} onClick={() => mutation.mutate()}><Save size={16} />Lưu tất cả</Button></> : undefined}
      />
      {!canWrite ? <div className="alert alert-info">Bạn đang ở chế độ chỉ đọc. Thiếu quyền mcp:write.</div> : null}
      {message ? <div className="alert alert-info">{message}</div> : null}
      <div className="management-layout">
        <Card className="management-list">
          {servers.map((server, index) => (
            <button className={index === selected ? 'selected' : ''} key={`${server.name}-${index}`} onClick={() => setSelected(index)}>
              <span className="list-icon"><Cable size={17} /></span>
              <span><strong>{server.name}</strong><small>{server.transport}</small></span>
              <Badge tone={server.enabled ? 'success' : 'neutral'}>{server.enabled ? 'On' : 'Off'}</Badge>
            </button>
          ))}
          {!servers.length ? <p className="muted">Chưa có MCP server.</p> : null}
        </Card>
        {current ? (
          <Card>
            <div className="card-header"><h2>{current.name}</h2><Button variant="danger" size="sm" disabled={!canWrite} onClick={() => { setServers((items) => items.filter((_, index) => index !== selected)); setSelected(Math.max(0, selected - 1)) }}><Trash2 size={15} />Xóa</Button></div>
            <div className="form-grid">
              <Field label="Name"><Input disabled={!canWrite} value={current.name} onChange={(event) => updateCurrent({ ...current, name: event.target.value })} /></Field>
              <Field label="Transport"><Select disabled={!canWrite} value={current.transport} onChange={(event) => updateCurrent({ ...current, transport: event.target.value as MCPServerDefinition['transport'] })}>{['streamable_http', 'http', 'sse', 'stdio'].map((value) => <option key={value}>{value}</option>)}</Select></Field>
              {current.transport === 'stdio' ? <>
                <Field label="Command"><Input disabled={!canWrite} value={current.command ?? ''} onChange={(event) => updateCurrent({ ...current, command: event.target.value || null })} /></Field>
                <Field label="Working directory"><Input disabled={!canWrite} value={current.cwd ?? ''} onChange={(event) => updateCurrent({ ...current, cwd: event.target.value || null })} /></Field>
              </> : <Field label="URL" className="span-2"><Input disabled={!canWrite} value={current.url ?? ''} onChange={(event) => updateCurrent({ ...current, url: event.target.value || null })} /></Field>}
              <label className="switch-row"><input type="checkbox" disabled={!canWrite} checked={current.enabled} onChange={(event) => updateCurrent({ ...current, enabled: event.target.checked })} /><span>Enabled</span></label>
            </div>
            <div className="card-header section-header"><h3>Advanced JSON</h3></div>
            <JsonEditor value={current} onChange={updateCurrent} rows={24} readOnly={!canWrite} />
          </Card>
        ) : <Card><p className="muted">Chọn hoặc tạo một MCP server.</p></Card>}
      </div>
    </>
  )
}
