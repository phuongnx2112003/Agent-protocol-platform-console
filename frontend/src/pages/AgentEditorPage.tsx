import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Bot, CheckCircle2, Copy, Save, ScrollText, Sparkles, Trash2, Upload } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { JsonEditor } from '@/components/JsonEditor'
import { TagInput } from '@/components/TagInput'
import { Badge, Button, Card, Field, Input, LoadingBlock, PageHeader, Select, Textarea } from '@/components/ui'
import { api, ApiError } from '@/lib/api'
import { emptyAgent, emptyModel } from '@/lib/defaults'
import type { AgentDefinition, Capabilities, ModelDefinition, NamedComponentDefinition } from '@/types'
import { useAuthStore } from '@/store/auth'

type Tab = 'general' | 'capabilities' | 'runtime' | 'subagents' | 'raw'

const middlewareDefaults: Record<string, Record<string, unknown>> = {
  tool_audit: { include_args: false, include_result: false },
  tool_retry: { max_retries: 2, on_failure: 'continue', initial_delay: 1, max_delay: 60, backoff_factor: 2, jitter: true },
  model_call_limit: { run_limit: 20, exit_behavior: 'end' },
  tool_call_limit: { run_limit: 30, exit_behavior: 'continue' },
  model_retry: { max_retries: 2, on_failure: 'continue', initial_delay: 1, max_delay: 60, backoff_factor: 2, jitter: true },
  todo_list: {},
  pii: { pii_type: 'email', strategy: 'redact', apply_to_input: true, apply_to_output: false, apply_to_tool_results: false },
  human_in_the_loop: { interrupt_on: {}, description_prefix: 'Tool execution requires approval' },
}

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
  const managedModels = useQuery({ queryKey: ['llm-models'], queryFn: api.llmModels })
  const [agent, setAgent] = useState<AgentDefinition | null>(null)
  const [tab, setTab] = useState<Tab>('general')
  const [message, setMessage] = useState<{ tone: 'success' | 'danger'; text: string } | null>(null)
  const [mcpTools, setMcpTools] = useState<string[]>([])
  const [mcpToolsLoading, setMcpToolsLoading] = useState(false)
  const [skillUploadMessage, setSkillUploadMessage] = useState<string | null>(null)
  const [memoryUploadMessage, setMemoryUploadMessage] = useState<string | null>(null)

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

  useEffect(() => {
    if (!agent?.mcp.server_names.length) {
      setMcpTools([])
      return
    }
    let active = true
    setMcpToolsLoading(true)
    api.resolveMcpTools({ server_names: agent.mcp.server_names, tool_name_prefix: agent.mcp.tool_name_prefix })
      .then(({ tools }) => {
        if (!active) return
        setMcpTools(tools)
        setAgent((current) => {
          if (!current) return current
          const selected = current.mcp.tool_allowlist.length
            ? current.mcp.tool_allowlist.filter((name) => tools.includes(name))
            : tools
          return { ...current, mcp: { ...current.mcp, tool_allowlist: selected } }
        })
      })
      .catch((error) => { if (active) setMessage({ tone: 'danger', text: formatError(error) }) })
      .finally(() => { if (active) setMcpToolsLoading(false) })
    return () => { active = false }
  }, [agent?.mcp.server_names.join('|'), agent?.mcp.tool_name_prefix])

  const middlewareNames = capabilities.data?.middleware ?? []
  const unusedMiddleware = useMemo(
    () => middlewareNames.filter((name) => !agent?.middleware.some((item) => item.name === name)),
    [agent?.middleware, middlewareNames],
  )

  if (agents.isLoading || capabilities.isLoading || assets.isLoading || managedModels.isLoading || !agent) return <LoadingBlock />

  const promptLines = agent.system_prompt ? agent.system_prompt.split('\n').length : 0
  const promptWords = agent.system_prompt.trim() ? agent.system_prompt.trim().split(/\s+/).length : 0

  const update = <K extends keyof AgentDefinition>(key: K, value: AgentDefinition[K]) =>
    setAgent((current) => current ? { ...current, [key]: value } : current)

  const uploadSkill = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (!file) return
    const name = file.name.replace(/\.(md|zip)$/i, '').toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^-|-$/g, '')
    try {
      await api.uploadSkill(name, file)
      await queryClient.invalidateQueries({ queryKey: ['assets'] })
      setSkillUploadMessage(`Đã upload skill ${name}`)
    } catch (error) {
      setSkillUploadMessage(formatError(error))
    } finally {
      event.target.value = ''
    }
  }

  const uploadMemory = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (!file) return
    try {
      await api.uploadMemory(file)
      await queryClient.invalidateQueries({ queryKey: ['assets'] })
      setMemoryUploadMessage(`Đã upload ${file.name}`)
    } catch (error) {
      setMemoryUploadMessage(formatError(error))
    } finally {
      event.target.value = ''
    }
  }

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

          <Card className="span-2 system-prompt-card">
            <div className="system-prompt-heading">
              <div className="system-prompt-title">
                <span className="system-prompt-icon"><ScrollText size={19} /></span>
                <div>
                  <h2>System prompt</h2>
                  <p>Định nghĩa vai trò, nguyên tắc hành vi và cách agent sử dụng công cụ.</p>
                </div>
              </div>
              <Badge tone={agent.system_prompt.trim() ? 'info' : 'warning'}>{agent.system_prompt.trim() ? 'Đã cấu hình' : 'Chưa có nội dung'}</Badge>
            </div>
            <div className="prompt-editor-shell">
              <div className="prompt-editor-toolbar"><span><Sparkles size={15} />Chỉ dẫn nền tảng</span><small>Markdown và văn bản thuần</small></div>
              <Textarea className="prompt-editor" rows={16} spellCheck={false} placeholder="Mô tả vai trò, mục tiêu, quy tắc sử dụng tool và định dạng đầu ra mong muốn…" value={agent.system_prompt} onChange={(event) => update('system_prompt', event.target.value)} />
              <div className="prompt-editor-footer">
                <span>Nội dung này được gửi vào mọi lượt gọi model của agent.</span>
                <div><span>{promptLines.toLocaleString()} dòng</span><span>{promptWords.toLocaleString()} từ</span><strong>{agent.system_prompt.length.toLocaleString()} ký tự</strong></div>
              </div>
            </div>
          </Card>

          <Card className="span-2">
            <div className="card-header"><h2>LLM Model</h2><Link className="text-link" to="/llm-providers">Quản lý providers & keys →</Link></div>
            <Field label="Model đã cấu hình" hint="Chọn model dùng chung. API key được lấy an toàn từ provider trong database."><Select value={agent.model.registry_name ?? ''} onChange={(event) => {
              const registryName = event.target.value
              update('model', registryName ? { ...emptyModel(), registry_name: registryName, model_name: null, base_url: null, api_key_secret: null } : emptyModel())
            }}><option value="">Cấu hình trực tiếp (legacy/advanced)</option>{(managedModels.data?.models ?? []).filter((model) => model.ready || model.registry_name === agent.model.registry_name).map((model) => <option key={model.id} value={model.registry_name}>{model.provider_name} · {model.display_name}{model.ready ? '' : ' (chưa sẵn sàng)'}</option>)}</Select></Field>
            {agent.model.registry_name ? (() => {
              const selected = managedModels.data?.models.find((model) => model.registry_name === agent.model.registry_name)
              return <div className="selection-summary"><Bot size={20} /><div><strong>{selected?.display_name ?? agent.model.registry_name}</strong><span>{selected ? `${selected.provider_name} · ${selected.model_id}` : 'Model registry hiện không khả dụng'}</span></div><Badge tone={selected?.ready ? 'success' : 'warning'}>{selected?.ready ? 'Ready' : 'Check provider'}</Badge></div>
            })() : <details className="advanced-panel" open>
              <summary>Cấu hình model trực tiếp</summary>
              <div className="form-grid">
              <div className="alert alert-info span-2">Khuyến nghị tạo provider/model trong menu LLM Providers. Chế độ này chỉ giữ để tương thích cấu hình cũ.</div>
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
            </details>}
          </Card>
        </div>
      ) : null}

      {tab === 'capabilities' ? (
        <div className="editor-grid">
          <Card>
            <div className="card-header"><h2>Tools</h2><Badge>{agent.tool_names.length} đã chọn</Badge></div>
            <p className="muted">Chọn khả năng agent được phép gọi. <Link className="text-link" to="/tools">Tạo và quản lý HTTP tool →</Link></p>
            <div className="choice-grid">{(capabilities.data?.tools ?? []).map((name) => { const selected = agent.tool_names.includes(name); const interrupt = Boolean(agent.interrupt_on[name]); return <label key={name} className={selected ? 'selected' : ''}><input type="checkbox" checked={selected} onChange={(event) => { update('tool_names', event.target.checked ? [...agent.tool_names, name] : agent.tool_names.filter((item) => item !== name)); if (!event.target.checked) { const next = { ...agent.interrupt_on }; delete next[name]; update('interrupt_on', next) } }} /><span><strong>{name}</strong><small>{name === 'emit_a2ui' ? 'Tạo giao diện tương tác A2UI' : name === 'delegate_to_remote_agent' ? 'Ủy quyền tác vụ cho A2A agent' : 'Tool được đăng ký ở backend'}</small>{selected ? <small><input type="checkbox" checked={interrupt} onChange={(event) => update('interrupt_on', { ...agent.interrupt_on, [name]: event.target.checked })} /> Yêu cầu duyệt (interrupt)</small> : null}</span></label> })}</div>
            {!(capabilities.data?.tools ?? []).length ? <p className="muted">Backend chưa đăng ký native tool nào.</p> : null}
          </Card>
          <Card>
            <div className="card-header"><h2>MCP servers</h2><Badge>{agent.mcp.server_names.length} đã chọn</Badge></div>
            <p className="muted">Chọn server để nạp tool động. <Link className="text-link" to="/mcp">Cấu hình MCP server →</Link></p>
            <div className="choice-grid compact">{(capabilities.data?.mcp_servers ?? []).map((name) => <label key={name} className={agent.mcp.server_names.includes(name) ? 'selected' : ''}><input type="checkbox" checked={agent.mcp.server_names.includes(name)} onChange={(event) => update('mcp', { ...agent.mcp, server_names: event.target.checked ? [...agent.mcp.server_names, name] : agent.mcp.server_names.filter((item) => item !== name) })} /><span><strong>{name}</strong><small>MCP server đang bật</small></span></label>)}</div>
            {!(capabilities.data?.mcp_servers ?? []).length ? <div className="alert alert-info">Chưa có MCP server nào đang bật.</div> : null}
            {agent.mcp.server_names.length ? <div className="stack-list"><strong>MCP tools {mcpToolsLoading ? '(đang tải...)' : `(${mcpTools.length})`}</strong>{mcpTools.map((name) => { const allowed = agent.mcp.tool_allowlist.includes(name); const interrupt = Boolean(agent.interrupt_on[name]); return <label key={name} className="switch-row"><input type="checkbox" checked={allowed} onChange={(event) => update('mcp', { ...agent.mcp, tool_allowlist: event.target.checked ? [...agent.mcp.tool_allowlist, name] : agent.mcp.tool_allowlist.filter((item) => item !== name) })} /><span><strong>{name}</strong><small><input type="checkbox" checked={interrupt} onChange={(event) => update('interrupt_on', { ...agent.interrupt_on, [name]: event.target.checked })} /> Yêu cầu duyệt (interrupt)</small></span></label> })}</div> : null}
            <Field label="MCP tool denylist"><TagInput value={agent.mcp.tool_denylist} onChange={(tool_denylist) => update('mcp', { ...agent.mcp, tool_denylist })} /></Field>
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
                update('middleware', [...agent.middleware, { name: select.value, config: structuredClone(middlewareDefaults[select.value] ?? {}) }])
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
            <div className="card-header"><h2>Skills</h2><label className="button secondary"><Upload size={15} /> Add skill package<input hidden type="file" accept=".md,.zip" onChange={uploadSkill} /></label></div>
            <p className="muted">Upload một file <code>SKILL.md</code> hoặc file <code>.zip</code> chứa cả thư mục skill (bắt buộc có SKILL.md, có thể kèm references/scripts/templates).</p>
            {skillUploadMessage ? <p className="muted">{skillUploadMessage}</p> : null}
            <div className="choice-grid compact">{(assets.data?.skills ?? []).map((skill) => <label key={skill} className={agent.skills.includes(skill) ? 'selected' : ''}><input type="checkbox" checked={agent.skills.includes(skill)} onChange={(event) => update('skills', event.target.checked ? [...agent.skills, skill] : agent.skills.filter((item) => item !== skill))} /><span><strong>{skill.split('/').filter(Boolean).at(-1) ?? skill}</strong><small>{skill}</small></span></label>)}</div>
            {!assets.data?.skills.length ? <p className="muted">Chưa có skill nào trong resources.</p> : null}
          </Card>
          <Card>
            <div className="card-header"><h2>Static memory</h2><label className="button secondary"><Upload size={15} /> Add memory<input hidden type="file" accept=".md" onChange={uploadMemory} /></label></div>
            <p className="muted">Tài liệu nền được nạp cố định vào Agent mỗi lần chạy (giống knowledge/system context, không phải bộ nhớ hội thoại).</p>
            {memoryUploadMessage ? <p className="muted">{memoryUploadMessage}</p> : null}
            <div className="choice-grid compact">{(assets.data?.memory ?? []).map((memory) => <label key={memory} className={agent.memory.includes(memory) ? 'selected' : ''}><input type="checkbox" checked={agent.memory.includes(memory)} onChange={(event) => update('memory', event.target.checked ? [...agent.memory, memory] : agent.memory.filter((item) => item !== memory))} /><span><strong>{memory.split('/').filter(Boolean).at(-1) ?? memory}</strong><small>{memory}</small></span></label>)}</div>
            <p className="muted">Agent có thể dùng một hoặc nhiều file static memory. Các file được nạp theo đúng thứ tự đã chọn.</p>
          </Card>
          <Card className="span-2">
            <div className="card-header"><h2>Registered subagents</h2></div>
            <p className="muted">Chọn các chuyên gia đã đăng ký sẵn để Agent chính có thể ủy quyền công việc. Không cần nhập tên thủ công.</p>
            <div className="choice-grid compact">{(capabilities.data?.registered_subagents ?? []).map((name) => <label key={name} className={agent.registered_subagent_names.includes(name) ? 'selected' : ''}><input type="checkbox" checked={agent.registered_subagent_names.includes(name)} onChange={(event) => update('registered_subagent_names', event.target.checked ? [...agent.registered_subagent_names, name] : agent.registered_subagent_names.filter((item) => item !== name))} /><span><strong>{name}</strong><small>Subagent dùng lại từ registry</small></span></label>)}</div>
            {!capabilities.data?.registered_subagents.length ? <p className="muted">Chưa có registered subagent nào. Hãy đăng ký trong backend trước.</p> : null}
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
            <div className="card-header"><h2>Filesystem permissions</h2><Button size="sm" variant="secondary" onClick={() => update('permissions', [...agent.permissions, { operations: ['read'], paths: ['/'], mode: 'allow' }])}>Thêm rule</Button></div>
            <p className="muted">Chọn thao tác, đường dẫn và cách xử lý. Không cần viết JSON.</p>
            <div className="stack-list">
              {agent.permissions.map((rule, index) => <div className="config-row" key={`permission-${index}`}>
                <div><strong>Rule {index + 1}</strong><button type="button" onClick={() => update('permissions', agent.permissions.filter((_, position) => position !== index))}>Xóa</button></div>
                <div className="form-grid">
                  <Field label="Mode"><Select value={rule.mode} onChange={(event) => update('permissions', agent.permissions.map((item, position) => position === index ? { ...item, mode: event.target.value as typeof rule.mode } : item))}><option value="allow">Allow</option><option value="deny">Deny</option><option value="interrupt">Interrupt</option></Select></Field>
                  <Field label="Operations"><div className="choice-inline">{(['read', 'write'] as const).map((operation) => <label key={operation}><input type="checkbox" checked={rule.operations.includes(operation)} onChange={(event) => update('permissions', agent.permissions.map((item, position) => position === index ? { ...item, operations: event.target.checked ? [...new Set([...item.operations, operation])] : item.operations.filter((value) => value !== operation) } : item))} />{operation}</label>)}</div></Field>
                  <Field className="span-2" label="Paths" hint="Nhấn Enter sau mỗi đường dẫn, ví dụ /workspace/**"><TagInput value={rule.paths} onChange={(paths) => update('permissions', agent.permissions.map((item, position) => position === index ? { ...item, paths } : item))} /></Field>
                </div>
              </div>)}
              {!agent.permissions.length ? <p className="muted">Chưa có permission rule.</p> : null}
            </div>
          </Card>
          <Card>
            <div className="card-header"><h2>Interrupt rules</h2><Button size="sm" variant="secondary" onClick={() => update('interrupt_on', { ...agent.interrupt_on, tool_call: { allowed_decisions: ['approve', 'edit', 'reject', 'respond'] } })}>Thêm rule</Button></div>
            <p className="muted">Chọn sự kiện cần người dùng duyệt trước khi agent tiếp tục.</p>
            <div className="stack-list">
              {Object.entries(agent.interrupt_on).map(([eventName, value]) => {
                type InterruptDecision = 'approve' | 'edit' | 'reject' | 'respond'
                const configured = typeof value === 'boolean' ? null : value as { allowed_decisions?: InterruptDecision[]; description?: string | null }
                const allowed = configured?.allowed_decisions ?? ['approve', 'edit', 'reject', 'respond']
                const rule = { enabled: typeof value === 'boolean' ? value : true, allowed_decisions: allowed }
                return <div className="config-row" key={eventName}>
                  <div><strong>{eventName}</strong><button type="button" onClick={() => { const next = { ...agent.interrupt_on }; delete next[eventName]; update('interrupt_on', next) }}>Xóa</button></div>
                  <label className="switch-row"><input type="checkbox" checked={rule.enabled} onChange={(event) => update('interrupt_on', { ...agent.interrupt_on, [eventName]: event.target.checked })} /><span>Bật interrupt</span></label>
                  {rule.enabled && typeof value !== 'boolean' ? <Field label="Allowed decisions"><div className="choice-inline">{(['approve', 'edit', 'reject', 'respond'] as const).map((decision) => <label key={decision}><input type="checkbox" checked={allowed.includes(decision)} onChange={(event) => update('interrupt_on', { ...agent.interrupt_on, [eventName]: { ...configured, allowed_decisions: event.target.checked ? [...new Set([...allowed, decision])] : allowed.filter((item) => item !== decision) } })} />{decision}</label>)}</div></Field> : null}
                </div>
              })}
              {!Object.keys(agent.interrupt_on).length ? <p className="muted">Không yêu cầu duyệt thủ công.</p> : null}
            </div>
          </Card>
          <Card>
            <div className="card-header"><h2>Response format</h2></div>
            <Field label="Định dạng trả lời" hint="Chọn format đã đăng ký; JSON Schema tùy chỉnh vẫn có thể nhập ở Raw JSON."><Select value={agent.response_format?.registry_name ?? (agent.response_format?.json_schema ? '__custom__' : '')} onChange={(event) => update('response_format', event.target.value === '' ? null : event.target.value === '__custom__' ? { json_schema: {} } : { registry_name: event.target.value })}><option value="">Mặc định (text)</option>{capabilities.data?.response_formats.map((name) => <option key={name} value={name}>{name}</option>)}<option value="__custom__">JSON Schema tùy chỉnh (Raw JSON)</option></Select></Field>
          </Card>
          <Card>
            <div className="card-header"><h2>Seed files</h2><Button size="sm" variant="secondary" onClick={() => update('seed_files', [...agent.seed_files, { virtual_path: '/workspace/', source_path: '' }])}>Thêm file</Button></div>
            <p className="muted">Ánh xạ file asset vào filesystem ảo của agent.</p>
            <div className="stack-list">
              {agent.seed_files.map((file, index) => <div className="key-value-row" key={`seed-${index}`}><Input aria-label="Virtual path" placeholder="Virtual path" value={file.virtual_path} onChange={(event) => update('seed_files', agent.seed_files.map((item, position) => position === index ? { ...item, virtual_path: event.target.value } : item))} /><Input aria-label="Source path" placeholder="Source path" value={file.source_path} onChange={(event) => update('seed_files', agent.seed_files.map((item, position) => position === index ? { ...item, source_path: event.target.value } : item))} /><Button type="button" variant="danger" size="sm" onClick={() => update('seed_files', agent.seed_files.filter((_, position) => position !== index))}>Xóa</Button></div>)}
              {!agent.seed_files.length ? <p className="muted">Chưa có seed file.</p> : null}
            </div>
          </Card>
          <Card className="span-2">
            <div className="card-header"><h2>Backend advanced configuration</h2></div>
            <JsonEditor value={agent.backend} onChange={(value) => update('backend', value)} rows={18} />
          </Card>
        </div>
      ) : null}

      {tab === 'subagents' ? (
        <div className="editor-grid">
          <Card className="span-2">
            <div className="card-header"><div><h2>Inline subagents</h2><p className="muted">Tạo agent chuyên trách với cấu hình riêng, không cần viết JSON.</p></div><Button size="sm" variant="secondary" onClick={() => update('subagents', [...agent.subagents, emptySubagent(agent.subagents.length + 1)])}>Thêm subagent</Button></div>
            <div className="stack-list">
              {agent.subagents.map((subagent, index) => <SubagentEditor key={`${subagent.name}-${index}`} subagent={subagent} index={index} capabilities={capabilities.data!} skills={assets.data?.skills ?? []} models={managedModels.data?.models ?? []} onChange={(value) => update('subagents', agent.subagents.map((item, position) => position === index ? value : item))} onDelete={() => update('subagents', agent.subagents.filter((_, position) => position !== index))} />)}
              {!agent.subagents.length ? <p className="muted">Chưa có inline subagent. Nhấn “Thêm subagent” để bắt đầu.</p> : null}
            </div>
          </Card>
          <Card className="span-2">
            <div className="card-header"><h2>Registered subagents</h2><Badge>{agent.registered_subagent_names.length}</Badge></div>
            <p className="muted">Chọn các subagent đã đăng ký sẵn ở backend.</p>
            <TagInput value={agent.registered_subagent_names} suggestions={capabilities.data?.registered_subagents} onChange={(value) => update('registered_subagent_names', value)} />
          </Card>
        </div>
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

function emptySubagent(index: number): AgentDefinition['subagents'][number] {
  return { name: `subagent-${index}`, description: '', system_prompt: 'You are a specialized subagent.', tool_names: [], mcp: { server_names: [], tool_allowlist: [], tool_denylist: [], handle_tool_errors: true, tool_name_prefix: false }, model: null, middleware: [], skills: [], permissions: [], interrupt_on: {}, response_format: null }
}

function SubagentEditor({ subagent, index, capabilities, skills, models, onChange, onDelete }: { subagent: AgentDefinition['subagents'][number]; index: number; capabilities: Capabilities; skills: string[]; models: Array<{ registry_name: string; provider_name: string; display_name: string; ready: boolean }>; onChange: (value: AgentDefinition['subagents'][number]) => void; onDelete: () => void }) {
  const selectedModel = subagent.model?.registry_name ?? ''
  return <div className="config-row subagent-editor">
    <div className="card-header"><div><h3>{subagent.name || `Subagent ${index + 1}`}</h3><p className="muted">{subagent.description || 'Chưa có mô tả'}</p></div><Button type="button" size="sm" variant="danger" onClick={onDelete}>Xóa</Button></div>
    <div className="form-grid">
      <Field label="Tên subagent"><Input value={subagent.name} onChange={(event) => onChange({ ...subagent, name: event.target.value })} /></Field>
      <Field label="Mô tả"><Input value={subagent.description} onChange={(event) => onChange({ ...subagent, description: event.target.value })} /></Field>
      <Field className="span-2" label="System prompt"><Textarea rows={6} value={subagent.system_prompt} onChange={(event) => onChange({ ...subagent, system_prompt: event.target.value })} /></Field>
      <Field className="span-2" label="LLM model"><Select value={selectedModel} onChange={(event) => onChange({ ...subagent, model: event.target.value ? { ...emptyModel(), registry_name: event.target.value, model_name: null, base_url: null, api_key_secret: null } : null })}><option value="">Dùng model của parent agent</option>{models.filter((model) => model.ready || model.registry_name === selectedModel).map((model) => <option key={model.registry_name} value={model.registry_name}>{model.provider_name} · {model.display_name}{model.ready ? '' : ' (chưa sẵn sàng)'}</option>)}</Select></Field>
    </div>
    <div className="subagent-section"><strong>Tools</strong><div className="choice-grid compact">{capabilities.tools.map((name) => <label key={name} className={subagent.tool_names.includes(name) ? 'selected' : ''}><input type="checkbox" checked={subagent.tool_names.includes(name)} onChange={(event) => onChange({ ...subagent, tool_names: event.target.checked ? [...subagent.tool_names, name] : subagent.tool_names.filter((item) => item !== name) })} /><span>{name}</span></label>)}</div></div>
    <div className="subagent-section"><strong>MCP servers</strong><div className="choice-grid compact">{capabilities.mcp_servers.map((name) => <label key={name} className={subagent.mcp.server_names.includes(name) ? 'selected' : ''}><input type="checkbox" checked={subagent.mcp.server_names.includes(name)} onChange={(event) => onChange({ ...subagent, mcp: { ...subagent.mcp, server_names: event.target.checked ? [...subagent.mcp.server_names, name] : subagent.mcp.server_names.filter((item) => item !== name) } })} /><span>{name}</span></label>)}</div><Field label="Tool allowlist"><TagInput value={subagent.mcp.tool_allowlist} onChange={(tool_allowlist) => onChange({ ...subagent, mcp: { ...subagent.mcp, tool_allowlist } })} /></Field></div>
    <Field label="Skills"><div className="choice-grid compact">{skills.map((skill) => <label key={skill} className={subagent.skills.includes(skill) ? 'selected' : ''}><input type="checkbox" checked={subagent.skills.includes(skill)} onChange={(event) => onChange({ ...subagent, skills: event.target.checked ? [...subagent.skills, skill] : subagent.skills.filter((item) => item !== skill) })} /><span><strong>{skill.split('/').filter(Boolean).at(-1) ?? skill}</strong><small>{skill}</small></span></label>)}</div></Field>
    <details className="advanced-panel"><summary>Advanced subagent settings</summary><p className="muted">Middleware, filesystem permissions, interrupt và response format nâng cao có thể chỉnh trong Raw JSON.</p><JsonEditor value={{ middleware: subagent.middleware, permissions: subagent.permissions, interrupt_on: subagent.interrupt_on, response_format: subagent.response_format }} onChange={(value) => onChange({ ...subagent, ...value as Pick<typeof subagent, 'middleware' | 'permissions' | 'interrupt_on' | 'response_format'> })} rows={10} /></details>
  </div>
}
