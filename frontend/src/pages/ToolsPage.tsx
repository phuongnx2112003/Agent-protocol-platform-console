import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { KeyRound, Play, Plus, Save, Trash2, Wrench } from 'lucide-react'
import { useEffect, useState } from 'react'
import { JsonEditor } from '@/components/JsonEditor'
import { KeyValueEditor } from '@/components/KeyValueEditor'
import { Badge, Button, Card, Field, Input, LoadingBlock, PageHeader, Select, Textarea } from '@/components/ui'
import { api, ApiError } from '@/lib/api'
import { useAuthStore } from '@/store/auth'
import type { ManagedTool, ManagedToolWrite } from '@/types'

const emptySchema = {
  type: 'object',
  properties: { name: { type: 'string', description: 'Tên cần chào' } },
  additionalProperties: false,
}
const draft = (tool?: ManagedTool): ManagedToolWrite => ({
  name: tool?.name ?? 'company_api',
  display_name: tool?.display_name ?? 'Company API',
  description: tool?.description ?? 'Tra cứu dữ liệu từ API nội bộ của công ty.',
  tool_type: tool?.tool_type ?? 'python',
  code: tool?.code ?? `def run(arguments):
    """Nhận arguments đúng theo Input Schema và trả về dữ liệu JSON-serializable."""
    name = arguments.get("name", "bạn")
    return {"message": f"Xin chào {name}"}
`,
  url: tool?.url ?? null,
  method: tool?.method ?? 'POST',
  headers: tool?.headers ?? {},
  auth_header: tool?.auth_header ?? 'Authorization',
  auth_prefix: tool?.auth_prefix ?? 'Bearer',
  api_key: '', clear_api_key: false,
  input_schema: tool?.input_schema ?? emptySchema,
  response_mode: tool?.response_mode ?? 'json',
  timeout_seconds: tool?.timeout_seconds ?? 30,
  allow_private_network: tool?.allow_private_network ?? false,
  enabled: tool?.enabled ?? true,
})

export function ToolsPage() {
  const canWrite = useAuthStore((state) => state.hasPermission('tools:write'))
  const queryClient = useQueryClient()
  const toolsQuery = useQuery({ queryKey: ['managed-tools'], queryFn: api.managedTools })
  const [selectedId, setSelectedId] = useState('')
  const [form, setForm] = useState<ManagedToolWrite | null>(null)
  const [testInput, setTestInput] = useState<Record<string, unknown>>({})
  const [message, setMessage] = useState('')
  const tools = toolsQuery.data?.tools ?? []
  const selected = tools.find((item) => item.id === selectedId)

  useEffect(() => { if (!selectedId && tools[0]) setSelectedId(tools[0].id) }, [selectedId, tools])
  useEffect(() => { if (selected) { setForm(draft(selected)); setTestInput({}) } }, [selected])
  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['managed-tools'] }),
      queryClient.invalidateQueries({ queryKey: ['capabilities'] }),
    ])
  }
  const save = useMutation({
    mutationFn: () => selected ? api.updateManagedTool(selected.id, form!) : api.createManagedTool(form!),
    onSuccess: async (result) => { setSelectedId(result.id); setMessage('Đã lưu tool. Tool đang bật sẽ xuất hiện ngay trong Agent Editor.'); await refresh() },
    onError: (error) => setMessage(errorText(error)),
  })
  const remove = useMutation({
    mutationFn: () => api.deleteManagedTool(selected!.id),
    onSuccess: async () => { setSelectedId(''); setForm(null); setMessage('Đã xóa tool.'); await refresh() },
    onError: (error) => setMessage(errorText(error)),
  })
  const test = useMutation({
    mutationFn: () => api.testManagedTool(selected!.id, testInput),
    onSuccess: (result) => setMessage(`Gọi thành công trong ${result.duration_ms} ms. Kết quả: ${result.result.slice(0, 500)}`),
    onError: (error) => setMessage(errorText(error)),
  })

  if (toolsQuery.isLoading) return <LoadingBlock />
  const add = () => { setSelectedId(''); setForm(draft()); setTestInput({}); setMessage('') }
  return <>
    <PageHeader title="Tools" description="Tạo HTTP tool có schema để model gọi, lưu API key mã hóa và gán vào agent." actions={canWrite ? <Button variant="secondary" onClick={add}><Plus size={16} />Thêm tool</Button> : undefined} />
    {!canWrite ? <div className="alert alert-info">Bạn chỉ có quyền xem. Cần quyền tools:write để thay đổi tool.</div> : null}
    {message ? <div className="alert alert-info">{message}</div> : null}
    <div className="management-layout">
      <Card className="management-list">
        {tools.map((tool) => <button key={tool.id} className={selectedId === tool.id ? 'selected' : ''} onClick={() => setSelectedId(tool.id)}>
          <span className="list-icon"><Wrench size={16} /></span><span><strong>{tool.display_name}</strong><small>{tool.tool_type === 'python' ? 'Python' : tool.method} · {tool.name}</small></span><Badge tone={tool.enabled ? 'success' : 'neutral'}>{tool.enabled ? 'On' : 'Off'}</Badge>
        </button>)}
        {!tools.length ? <p className="muted tool-empty">Chưa có managed tool. Hai tool A2UI/A2A hệ thống vẫn được giữ trong backend.</p> : null}
      </Card>
      {form ? <div className="stack-list">
        <Card>
          <div className="card-header"><h2>Tool configuration</h2><div className="button-row">
            {selected && canWrite ? <Button size="sm" variant="secondary" onClick={() => test.mutate()} disabled={test.isPending}><Play size={14} />Test</Button> : null}
            {selected && canWrite ? <Button size="sm" variant="danger" onClick={() => confirm('Xóa tool này?') && remove.mutate()}><Trash2 size={14} />Xóa</Button> : null}
            {canWrite ? <Button size="sm" onClick={() => save.mutate()} disabled={save.isPending}><Save size={14} />Lưu tool</Button> : null}
          </div></div>
          <div className="form-grid">
            <Field label="Tên hiển thị"><Input disabled={!canWrite} value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} /></Field>
            <Field label="Tool name" hint="Tên model nhìn thấy; chữ, số, _ hoặc -. Không đổi khi agent đang dùng."><Input disabled={!canWrite} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field className="span-2" label="Mô tả cho model" hint="Nêu rõ khi nào nên gọi tool và dữ liệu trả về."><Textarea disabled={!canWrite} rows={3} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
            <Field label="Loại tool"><Select disabled={!canWrite || Boolean(selected)} value={form.tool_type} onChange={(e) => setForm({ ...form, tool_type: e.target.value as 'python' | 'http_json' })}><option value="python">Python code</option><option value="http_json">HTTP API</option></Select></Field>
            <Field label="Timeout (giây)"><Input disabled={!canWrite} type="number" min={1} max={120} value={form.timeout_seconds} onChange={(e) => setForm({ ...form, timeout_seconds: Number(e.target.value) })} /></Field>
            {form.tool_type === 'http_json' ? <>
              <Field label="HTTP method"><Select disabled={!canWrite} value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value as ManagedToolWrite['method'] })}>{['GET','POST','PUT','PATCH','DELETE'].map((method) => <option key={method}>{method}</option>)}</Select></Field>
              <Field label="Endpoint URL"><Input disabled={!canWrite} value={form.url ?? ''} onChange={(e) => setForm({ ...form, url: e.target.value || null })} /></Field>
              <Field label="Response"><Select disabled={!canWrite} value={form.response_mode} onChange={(e) => setForm({ ...form, response_mode: e.target.value as 'json' | 'text' })}><option value="json">JSON</option><option value="text">Text</option></Select></Field>
              <Field className="span-2" label="Headers không bí mật"><KeyValueEditor disabled={!canWrite} value={form.headers} onChange={(headers) => setForm({ ...form, headers })} keyPlaceholder="Header" /></Field>
              <Field label="API key" hint={selected?.has_api_key ? `Đã lưu ${selected.api_key_hint}; để trống nếu không đổi.` : 'Được mã hóa trước khi ghi database.'}><div className="secret-input"><KeyRound size={16} /><Input disabled={!canWrite} type="password" value={form.api_key ?? ''} onChange={(e) => setForm({ ...form, api_key: e.target.value, clear_api_key: false })} /></div></Field>
              <Field label="Auth header / prefix"><div className="inline-fields"><Input disabled={!canWrite} value={form.auth_header} onChange={(e) => setForm({ ...form, auth_header: e.target.value })} /><Input disabled={!canWrite} value={form.auth_prefix} onChange={(e) => setForm({ ...form, auth_prefix: e.target.value })} /></div></Field>
            </> : null}
            <label className="switch-row"><input disabled={!canWrite} type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} /><span>Bật tool trong registry</span></label>
            {form.tool_type === 'http_json' ? <label className="switch-row"><input disabled={!canWrite} type="checkbox" checked={form.allow_private_network} onChange={(e) => setForm({ ...form, allow_private_network: e.target.checked })} /><span>Cho phép gọi mạng private/internal</span></label> : null}
            {form.tool_type === 'http_json' && selected?.has_api_key ? <label className="switch-row"><input disabled={!canWrite} type="checkbox" checked={form.clear_api_key} onChange={(e) => setForm({ ...form, clear_api_key: e.target.checked, api_key: '' })} /><span>Xóa API key đang lưu</span></label> : null}
          </div>
          {form.tool_type === 'python' ? <Field className="python-code-field" label="Python code" hint="Bắt buộc định nghĩa def run(arguments) hoặc async def run(arguments). Runner không có network và không nhận secret của API."><Textarea disabled={!canWrite} className="code-textarea python-code-editor" rows={18} spellCheck={false} value={form.code ?? ''} onChange={(e) => setForm({ ...form, code: e.target.value })} /></Field> : null}
          {form.tool_type === 'http_json' && form.allow_private_network ? <div className="alert alert-danger tool-warning">Chỉ bật với endpoint nội bộ đáng tin cậy. Tool có thể truy cập dịch vụ trong Docker/VPC.</div> : null}
        </Card>
        <Card><div className="card-header"><h2>Input schema & test payload</h2></div><div className="two-column">
          <Field label="JSON Schema" hint="Model dùng schema này để tạo tham số gọi tool."><JsonEditor readOnly={!canWrite} rows={13} value={form.input_schema} onChange={(input_schema) => setForm({ ...form, input_schema })} /></Field>
          <Field label="Payload test" hint="Test có thể tạo thay đổi thật với POST/PUT/PATCH/DELETE."><JsonEditor readOnly={!canWrite} rows={13} value={testInput} onChange={setTestInput} /></Field>
        </div></Card>
      </div> : <Card><p className="muted">Chọn một tool hoặc bấm “Thêm tool”.</p></Card>}
    </div>
  </>
}

function errorText(error: unknown) {
  if (error instanceof ApiError) return error.message
  return error instanceof Error ? error.message : 'Có lỗi xảy ra.'
}
