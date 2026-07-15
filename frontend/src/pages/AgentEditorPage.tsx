import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, Copy, Save, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'
import { JsonEditor } from '@/components/JsonEditor'
import { TagInput } from '@/components/TagInput'
import { Badge, Button, Card, Field, Input, LoadingBlock, PageHeader, Select, Textarea } from '@/components/ui'
import { api, ApiError } from '@/lib/api'
import { emptyAgent } from '@/lib/defaults'
import type { AgentDefinition, ModelDefinition, NamedComponentDefinition } from '@/types'
import { useAuthStore } from '@/store/auth'

type Tab = 'general' | 'capabilities' | 'runtime' | 'subagents' | 'raw'

export function AgentEditorPage() {
  const { agentId, version } = useParams()
  const canWrite = useAuthStore((state) => state.hasPermission('agents:write'))
  const canDelete = useAuthStore((state) => state.hasPermission('agents:delete'))
  const location = useLocation()
  const isNew = location.pathname.endsWith('/agents/new')
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const agents = useQuery({ queryKey: ['agents'], queryFn: api.agents })
  const capabilities = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  const assets = useQuery({ queryKey: ['assets'], queryFn: api.assets })
  const [agent, setAgent] = useState<AgentDefinition | null>(null)
  const [tab, setTab] = useState<Tab>('general')
  const [message, setMessage] = useState<{ tone: 'success' | 'danger'; text: string } | null>(null)

  useEffect(() => {
    if (agent || agents.isLoading) return
    if (isNew) {
      const draft = sessionStorage.getItem('agent-draft')
      setAgent(draft ? JSON.parse(draft) as AgentDefinition : emptyAgent())
      sessionStorage.removeItem('agent-draft')
      return
    }
    const found = agents.data?.find((item) => item.agent_id === agentId && item.version === Number(version))
    if (found) setAgent(structuredClone(found))
  }, [agent, agentId, agents.data, agents.isLoading, isNew, version])

  const validateMutation = useMutation({
    mutationFn: () => api.validateAgent(agent!),
    onSuccess: (result) => {
      setAgent(result.normalized)
      setMessage({ tone: 'success', text: 'Definition hợp lệ và mọi component reference đều resolve được.' })
    },
    onError: (error) => setMessage({ tone: 'danger', text: formatError(error) }),
  })

  const saveMutation = useMutation({
    mutationFn: () => api.saveAgent(agent!, !isNew),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['agents'] })
      setMessage({ tone: 'success', text: 'Đã lưu definition và reload agent registry.' })
      navigate(`/agents/${agent!.agent_id}/${agent!.version}`, { replace: true })
    },
    onError: (error) => setMessage({ tone: 'danger', text: formatError(error) }),
  })

  const deleteMutation = useMutation({
    mutationFn: () => api.deleteAgent(agent!.agent_id, agent!.version),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['agents'] })
      navigate('/agents')
    },
    onError: (error) => setMessage({ tone: 'danger', text: formatError(error) }),
  })

  const middlewareNames = capabilities.data?.middleware ?? []
  const unusedMiddleware = useMemo(
    () => middlewareNames.filter((name) => !agent?.middleware.some((item) => item.name === name)),
    [agent?.middleware, middlewareNames],
  )

  if (agents.isLoading || capabilities.isLoading || assets.isLoading || !agent) return <LoadingBlock />

  const update = <K extends keyof AgentDefinition>(key: K, value: AgentDefinition[K]) =>
    setAgent((current) => current ? { ...current, [key]: value } : current)

  return (
    <>
      <PageHeader
        title={isNew ? 'Tạo Agent Definition' : `${agent.name} · v${agent.version}`}
        description="Definition được validate ở cả frontend và backend trước khi compile Deep Agent."
        actions={
          <>
            {!isNew && canDelete ? <Button variant="danger" onClick={() => confirm('Xóa version agent này?') && deleteMutation.mutate()}><Trash2 size={16} />Xóa</Button> : null}
            {canWrite ? <Button variant="secondary" onClick={() => validateMutation.mutate()} disabled={validateMutation.isPending}><CheckCircle2 size={16} />Validate</Button> : null}
            {canWrite ? <Button onClick={() => saveMutation.mutate()} disabled={saveMutation.isPending}><Save size={16} />Lưu definition</Button> : null}
          </>
        }
      />

      {!canWrite ? <div className="alert alert-info">Bạn đang ở chế độ chỉ đọc. Role hiện tại không có quyền agents:write.</div> : null}
      {message ? <div className={`alert alert-${message.tone}`}>{message.tone === 'danger' ? <AlertTriangle size={17} /> : <CheckCircle2 size={17} />}{message.text}</div> : null}

      <div className="tabs">
        {([
          ['general', 'Thông tin & Model'],
          ['capabilities', 'Tools, MCP & Skills'],
          ['runtime', 'Runtime & Safety'],
          ['subagents', 'Subagents'],
          ['raw', 'Raw JSON'],
        ] as Array<[Tab, string]>).map(([value, label]) => (
          <button key={value} className={tab === value ? 'active' : ''} onClick={() => setTab(value)}>{label}</button>
        ))}
      </div>

      {tab === 'general' ? (
        <div className="editor-grid">
          <Card className="span-2">
            <div className="card-header"><h2>Identity</h2><Badge tone={agent.enabled ? 'success' : 'neutral'}>{agent.enabled ? 'Enabled' : 'Disabled'}</Badge></div>
            <div className="form-grid">
              <Field label="Agent ID" hint="Không thay đổi ID của version đã tồn tại."><Input value={agent.agent_id} disabled={!isNew} onChange={(event) => update('agent_id', event.target.value)} /></Field>
              <Field label="Version"><Input type="number" min={1} value={agent.version} disabled={!isNew} onChange={(event) => update('version', Number(event.target.value))} /></Field>
              <Field label="Tên hiển thị"><Input value={agent.name} onChange={(event) => update('name', event.target.value)} /></Field>
              <Field label="Graph name"><Input value={agent.graph_name ?? ''} placeholder={agent.agent_id} onChange={(event) => update('graph_name', event.target.value || null)} /></Field>
              <Field label="Mô tả" className="span-2"><Textarea rows={3} value={agent.description} onChange={(event) => update('description', event.target.value)} /></Field>
              <Field label="Tags" className="span-2"><TagInput value={agent.tags} onChange={(value) => update('tags', value)} /></Field>
              <label className="switch-row"><input type="checkbox" checked={agent.enabled} onChange={(event) => update('enabled', event.target.checked)} /><span>Cho phép các thread mới sử dụng agent này</span></label>
              <label className="switch-row"><input type="checkbox" checked={agent.debug} onChange={(event) => update('debug', event.target.checked)} /><span>Bật debug LangGraph</span></label>
            </div>
          </Card>

          <Card className="span-2">
            <div className="card-header"><h2>System prompt</h2><small>{agent.system_prompt.length.toLocaleString()} ký tự</small></div>
            <Textarea className="prompt-editor" rows={16} value={agent.system_prompt} onChange={(event) => update('system_prompt', event.target.value)} />
          </Card>

          <Card className="span-2">
            <div className="card-header"><h2>Model</h2></div>
            <div className="form-grid">
              <Field label="Registered model"><Select value={agent.model.registry_name ?? ''} onChange={(event) => update('model', { ...agent.model, registry_name: event.target.value || null, model_name: event.target.value ? null : agent.model.model_name })}><option value="">Direct provider config</option>{(capabilities.data?.models ?? []).map((name) => <option key={name}>{name}</option>)}</Select></Field>
              <Field label="Adapter"><Select disabled={Boolean(agent.model.registry_name)} value={agent.model.adapter} onChange={(event) => update('model', { ...agent.model, adapter: event.target.value as ModelDefinition['adapter'] })}><option value="openai_compatible">OpenAI-compatible</option><option value="ollama_native">Ollama native /api/chat</option></Select></Field>
              <Field label="Model name"><Input disabled={Boolean(agent.model.registry_name)} value={agent.model.model_name ?? ''} onChange={(event) => update('model', { ...agent.model, model_name: event.target.value || null })} /></Field>
              <Field label="Base URL"><Input disabled={Boolean(agent.model.registry_name)} value={agent.model.base_url ?? ''} onChange={(event) => update('model', { ...agent.model, base_url: event.target.value || null })} /></Field>
              <Field label="API path" hint="Chỉ dùng bởi ollama_native."><Input disabled={Boolean(agent.model.registry_name) || agent.model.adapter !== 'ollama_native'} value={agent.model.api_path} onChange={(event) => update('model', { ...agent.model, api_path: event.target.value })} /></Field>
              <Field label="API key secret"><Input disabled={Boolean(agent.model.registry_name)} value={agent.model.api_key_secret ?? ''} onChange={(event) => update('model', { ...agent.model, api_key_secret: event.target.value || null })} /></Field>
              <Field label="API key header"><Input disabled={Boolean(agent.model.registry_name)} value={agent.model.api_key_header} onChange={(event) => update('model', { ...agent.model, api_key_header: event.target.value })} /></Field>
              <Field label="API key prefix"><Input disabled={Boolean(agent.model.registry_name)} value={agent.model.api_key_prefix} onChange={(event) => update('model', { ...agent.model, api_key_prefix: event.target.value })} /></Field>
              <Field label="Timeout (seconds)"><Input type="number" min={1} value={agent.model.timeout_seconds} onChange={(event) => update('model', { ...agent.model, timeout_seconds: Number(event.target.value) })} /></Field>
              <Field label="Max retries"><Input type="number" min={0} value={agent.model.max_retries} onChange={(event) => update('model', { ...agent.model, max_retries: Number(event.target.value) })} /></Field>
              <Field label="Temperature"><Input type="number" min={0} max={2} step={0.1} value={agent.model.temperature ?? ''} onChange={(event) => update('model', { ...agent.model, temperature: event.target.value === '' ? null : Number(event.target.value) })} /></Field>
              <label className="switch-row"><input type="checkbox" disabled={Boolean(agent.model.registry_name) || agent.model.adapter !== 'ollama_native'} checked={agent.model.enable_thinking} onChange={(event) => update('model', { ...agent.model, enable_thinking: event.target.checked })} /><span>Yêu cầu Ollama-native trả thinking</span></label>
              <Field label="Static headers"><JsonEditor value={agent.model.headers} onChange={(headers) => update('model', { ...agent.model, headers })} rows={6} /></Field>
              <Field label="Headers from secrets" hint="Map header name → environment secret name."><JsonEditor value={agent.model.headers_from_secrets} onChange={(headers_from_secrets) => update('model', { ...agent.model, headers_from_secrets })} rows={6} /></Field>
              <Field label={agent.model.adapter === 'ollama_native' ? 'Provider request options' : 'Extra model kwargs'}><JsonEditor value={agent.model.extra} onChange={(extra) => update('model', { ...agent.model, extra })} rows={7} /></Field>
            </div>
          </Card>
        </div>
      ) : null}

      {tab === 'capabilities' ? (
        <div className="editor-grid">
          <Card>
            <div className="card-header"><h2>Native tools</h2><Badge>{agent.tool_names.length}</Badge></div>
            <TagInput value={agent.tool_names} suggestions={capabilities.data?.tools} onChange={(value) => update('tool_names', value)} />
          </Card>
          <Card>
            <div className="card-header"><h2>MCP servers</h2><Badge>{agent.mcp.server_names.length}</Badge></div>
            <TagInput value={agent.mcp.server_names} suggestions={capabilities.data?.mcp_servers} onChange={(server_names) => update('mcp', { ...agent.mcp, server_names })} />
            <Field label="Tool allowlist"><TagInput value={agent.mcp.tool_allowlist} onChange={(tool_allowlist) => update('mcp', { ...agent.mcp, tool_allowlist })} /></Field>
            <Field label="Tool denylist"><TagInput value={agent.mcp.tool_denylist} onChange={(tool_denylist) => update('mcp', { ...agent.mcp, tool_denylist })} /></Field>
            <label className="switch-row"><input type="checkbox" checked={agent.mcp.handle_tool_errors} onChange={(event) => update('mcp', { ...agent.mcp, handle_tool_errors: event.target.checked })} /><span>Handle MCP tool errors</span></label>
            <label className="switch-row"><input type="checkbox" checked={agent.mcp.tool_name_prefix} onChange={(event) => update('mcp', { ...agent.mcp, tool_name_prefix: event.target.checked })} /><span>Prefix tên MCP tool</span></label>
          </Card>
          <Card className="span-2">
            <div className="card-header"><h2>Middleware pipeline</h2></div>
            <div className="inline-add">
              <Select id="middleware-picker" defaultValue=""><option value="">Chọn middleware…</option>{unusedMiddleware.map((name) => <option key={name}>{name}</option>)}</Select>
              <Button variant="secondary" onClick={() => {
                const select = document.getElementById('middleware-picker') as HTMLSelectElement
                if (!select.value) return
                update('middleware', [...agent.middleware, { name: select.value, config: {} }])
                select.value = ''
              }}>Thêm</Button>
            </div>
            <div className="stack-list">
              {agent.middleware.map((item, index) => (
                <div className="config-row" key={`${item.name}-${index}`}>
                  <div><strong>{item.name}</strong><button onClick={() => update('middleware', agent.middleware.filter((_, position) => position !== index))}>Xóa</button></div>
                  <JsonEditor value={item.config} rows={5} onChange={(config) => {
                    const next: NamedComponentDefinition[] = agent.middleware.map((current, position) => position === index ? { ...current, config } : current)
                    update('middleware', next)
                  }} />
                </div>
              ))}
              {!agent.middleware.length ? <p className="muted">Agent chưa cấu hình middleware.</p> : null}
            </div>
          </Card>
          <Card>
            <div className="card-header"><h2>Skills</h2></div>
            <TagInput value={agent.skills} suggestions={assets.data?.skills} onChange={(value) => update('skills', value)} />
          </Card>
          <Card>
            <div className="card-header"><h2>Static memory</h2></div>
            <TagInput value={agent.memory} suggestions={assets.data?.memory} onChange={(value) => update('memory', value)} />
          </Card>
          <Card className="span-2">
            <div className="card-header"><h2>Registered subagents</h2></div>
            <TagInput value={agent.registered_subagent_names} suggestions={capabilities.data?.registered_subagents} onChange={(value) => update('registered_subagent_names', value)} />
          </Card>
        </div>
      ) : null}

      {tab === 'runtime' ? (
        <div className="editor-grid">
          <Card className="span-2">
            <div className="card-header"><h2>Backend và state services</h2></div>
            <div className="form-grid">
              <Field label="Backend kind"><Select value={agent.backend.kind} onChange={(event) => update('backend', { ...agent.backend, kind: event.target.value as AgentDefinition['backend']['kind'] })}>{['state', 'filesystem', 'local_shell', 'store', 'composite', 'registry'].map((value) => <option key={value}>{value}</option>)}</Select></Field>
              <Field label="Root directory"><Input value={agent.backend.root_dir ?? ''} onChange={(event) => update('backend', { ...agent.backend, root_dir: event.target.value || null })} /></Field>
              <Field label="State schema"><Select value={agent.state_schema_name ?? ''} onChange={(event) => update('state_schema_name', event.target.value || null)}><option value="">Default</option>{capabilities.data?.state_schemas.map((name) => <option key={name}>{name}</option>)}</Select></Field>
              <Field label="Context schema"><Select value={agent.context_schema_name ?? ''} onChange={(event) => update('context_schema_name', event.target.value || null)}><option value="">None</option>{capabilities.data?.context_schemas.map((name) => <option key={name}>{name}</option>)}</Select></Field>
              <Field label="Checkpointer"><Select value={agent.checkpointer_name ?? ''} onChange={(event) => update('checkpointer_name', event.target.value || null)}><option value="">Default</option>{capabilities.data?.checkpointers.map((name) => <option key={name}>{name}</option>)}</Select></Field>
              <Field label="Store"><Select value={agent.store_name ?? ''} onChange={(event) => update('store_name', event.target.value || null)}><option value="">None</option>{capabilities.data?.stores.map((name) => <option key={name}>{name}</option>)}</Select></Field>
              <Field label="Cache"><Select value={agent.cache_name ?? ''} onChange={(event) => update('cache_name', event.target.value || null)}><option value="">None</option>{capabilities.data?.caches.map((name) => <option key={name}>{name}</option>)}</Select></Field>
              <label className="switch-row"><input type="checkbox" checked={agent.backend.virtual_mode} onChange={(event) => update('backend', { ...agent.backend, virtual_mode: event.target.checked })} /><span>Virtual filesystem mode</span></label>
            </div>
          </Card>
          <Card>
            <div className="card-header"><h2>Filesystem permissions</h2></div>
            <JsonEditor value={agent.permissions} onChange={(value) => update('permissions', value)} rows={15} />
          </Card>
          <Card>
            <div className="card-header"><h2>Interrupt rules</h2></div>
            <JsonEditor value={agent.interrupt_on} onChange={(value) => update('interrupt_on', value)} rows={15} />
          </Card>
          <Card>
            <div className="card-header"><h2>Response format</h2></div>
            <JsonEditor value={agent.response_format} onChange={(value) => update('response_format', value)} rows={12} />
          </Card>
          <Card>
            <div className="card-header"><h2>Seed files</h2></div>
            <JsonEditor value={agent.seed_files} onChange={(value) => update('seed_files', value)} rows={12} />
          </Card>
          <Card className="span-2">
            <div className="card-header"><h2>Backend advanced configuration</h2></div>
            <JsonEditor value={agent.backend} onChange={(value) => update('backend', value)} rows={18} />
          </Card>
        </div>
      ) : null}

      {tab === 'subagents' ? (
        <Card>
          <div className="card-header"><h2>Inline subagents</h2><Badge>{agent.subagents.length}</Badge></div>
          <p className="muted">Editor JSON giữ được toàn bộ model, tools, MCP, middleware, skills, permissions, interrupt và response format của từng subagent.</p>
          <JsonEditor value={agent.subagents} onChange={(value) => update('subagents', value)} rows={28} />
        </Card>
      ) : null}

      {tab === 'raw' ? (
        <Card>
          <div className="card-header"><h2>Raw AgentDefinition JSON</h2><Button variant="ghost" size="sm" onClick={() => navigator.clipboard.writeText(JSON.stringify(agent, null, 2))}><Copy size={15} />Copy</Button></div>
          <JsonEditor value={agent} onChange={setAgent} rows={36} />
        </Card>
      ) : null}
    </>
  )
}

function formatError(error: unknown): string {
  if (error instanceof ApiError) {
    const suffix = error.requestId ? ` · Request ${error.requestId}` : ''
    if (typeof error.detail === 'string') return `${error.code}: ${error.detail}${suffix}`
    return `${error.code}: ${error.message}${suffix}`
  }
  return error instanceof Error ? error.message : 'Đã xảy ra lỗi không xác định'
}
