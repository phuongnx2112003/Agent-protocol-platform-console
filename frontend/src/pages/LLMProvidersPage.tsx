import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, KeyRound, PlugZap, Plus, Save, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { JsonEditor } from '@/components/JsonEditor'
import { KeyValueEditor } from '@/components/KeyValueEditor'
import { Badge, Button, Card, Field, Input, LoadingBlock, PageHeader, Select } from '@/components/ui'
import { api, ApiError } from '@/lib/api'
import type { LLMModel, LLMModelWrite, LLMProvider, LLMProviderType, LLMProviderWrite } from '@/types'
import { useAuthStore } from '@/store/auth'

const providerDraft = (provider?: LLMProvider): LLMProviderWrite => ({
  slug: provider?.slug ?? 'custom-provider',
  name: provider?.name ?? 'Custom Provider',
  provider_type: provider?.provider_type ?? 'openai_compatible',
  base_url: provider?.base_url ?? 'https://api.example.com/v1',
  api_key: '',
  clear_api_key: false,
  headers: provider?.headers ?? {},
  enabled: provider?.enabled ?? false,
})

const modelDraft = (provider: LLMProvider, model?: LLMModel): LLMModelWrite => ({
  provider_id: provider.id,
  registry_name: model?.registry_name ?? `${provider.slug}/model-name`,
  display_name: model?.display_name ?? 'New model',
  model_id: model?.model_id ?? '',
  temperature: model?.temperature ?? 0.2,
  timeout_seconds: model?.timeout_seconds ?? 120,
  max_retries: model?.max_retries ?? 2,
  enable_thinking: model?.enable_thinking ?? false,
  extra: model?.extra ?? {},
  enabled: model?.enabled ?? true,
})

export function LLMProvidersPage() {
  const canWrite = useAuthStore((state) => state.hasPermission('models:write'))
  const queryClient = useQueryClient()
  const providersQuery = useQuery({ queryKey: ['llm-providers'], queryFn: api.llmProviders })
  const modelsQuery = useQuery({ queryKey: ['llm-models'], queryFn: api.llmModels })
  const [selectedProviderId, setSelectedProviderId] = useState('')
  const [selectedModelId, setSelectedModelId] = useState<string | null>(null)
  const [providerForm, setProviderForm] = useState<LLMProviderWrite | null>(null)
  const [modelForm, setModelForm] = useState<LLMModelWrite | null>(null)
  const [message, setMessage] = useState('')

  const providers = providersQuery.data?.providers ?? []
  const selectedProvider = providers.find((item) => item.id === selectedProviderId)
  const providerModels = useMemo(
    () => (modelsQuery.data?.models ?? []).filter((item) => item.provider_id === selectedProviderId),
    [modelsQuery.data?.models, selectedProviderId],
  )

  useEffect(() => {
    if (!selectedProviderId && providers[0]) setSelectedProviderId(providers[0].id)
  }, [providers, selectedProviderId])
  useEffect(() => {
    if (selectedProvider) setProviderForm(providerDraft(selectedProvider))
    setSelectedModelId(null)
    setModelForm(null)
  }, [selectedProvider])

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['llm-providers'] }),
      queryClient.invalidateQueries({ queryKey: ['llm-models'] }),
      queryClient.invalidateQueries({ queryKey: ['capabilities'] }),
    ])
  }
  const providerMutation = useMutation({
    mutationFn: () => selectedProvider
      ? api.updateLlmProvider(selectedProvider.id, providerForm!)
      : api.createLlmProvider(providerForm!),
    onSuccess: async (result) => { setSelectedProviderId(result.id); setMessage('Đã lưu provider và bảo vệ API key trong database.'); await refresh() },
    onError: (error) => setMessage(errorText(error)),
  })
  const deleteProviderMutation = useMutation({
    mutationFn: () => api.deleteLlmProvider(selectedProvider!.id),
    onSuccess: async () => { setSelectedProviderId(''); setMessage('Đã xóa provider.'); await refresh() },
    onError: (error) => setMessage(errorText(error)),
  })
  const testProviderMutation = useMutation({
    mutationFn: () => api.testLlmProvider(selectedProvider!.id),
    onSuccess: (result) => setMessage(`Kết nối thành công tới ${result.base_url} · tìm thấy ${result.model_count} model.`),
    onError: (error) => setMessage(errorText(error)),
  })
  const modelMutation = useMutation({
    mutationFn: () => selectedModelId
      ? api.updateLlmModel(selectedModelId, modelForm!)
      : api.createLlmModel(modelForm!),
    onSuccess: async (result) => { setSelectedModelId(result.id); setMessage('Đã lưu model. Model sẵn sàng sẽ xuất hiện trong Agent Editor.'); await refresh() },
    onError: (error) => setMessage(errorText(error)),
  })
  const deleteModelMutation = useMutation({
    mutationFn: () => api.deleteLlmModel(selectedModelId!),
    onSuccess: async () => { setSelectedModelId(null); setModelForm(null); setMessage('Đã xóa model.'); await refresh() },
    onError: (error) => setMessage(errorText(error)),
  })

  if (providersQuery.isLoading || modelsQuery.isLoading) return <LoadingBlock />

  const selectModel = (model: LLMModel) => {
    setSelectedModelId(model.id)
    setModelForm(modelDraft(selectedProvider!, model))
  }
  const addProvider = () => {
    setSelectedProviderId('')
    setProviderForm(providerDraft())
    setSelectedModelId(null)
    setModelForm(null)
  }
  const addModel = () => {
    if (!selectedProvider) return
    setSelectedModelId(null)
    setModelForm(modelDraft(selectedProvider))
  }

  return (
    <>
      <PageHeader title="LLM Providers & Models" description="Quản lý provider, API key mã hóa và model dùng chung cho các agent." actions={canWrite ? <Button variant="secondary" onClick={addProvider}><Plus size={16} />Provider tùy chỉnh</Button> : undefined} />
      {!canWrite ? <div className="alert alert-info">Bạn chỉ có quyền xem. Cần quyền models:write để thay đổi provider hoặc key.</div> : null}
      {message ? <div className="alert alert-info">{message}</div> : null}
      <div className="management-layout">
        <Card className="management-list">
          {providers.map((provider) => (
            <button key={provider.id} className={provider.id === selectedProviderId ? 'selected' : ''} onClick={() => setSelectedProviderId(provider.id)}>
              <span className="list-icon"><Bot size={17} /></span>
              <span><strong>{provider.name}</strong><small>{provider.provider_type} · {provider.model_count} model</small></span>
              <Badge tone={provider.ready_model_count ? 'success' : provider.enabled ? 'warning' : 'neutral'}>{provider.ready_model_count ? 'Ready' : provider.enabled ? 'Key?' : 'Off'}</Badge>
            </button>
          ))}
        </Card>

        <div className="stack-list">
          {providerForm ? <Card>
            <div className="card-header"><h2>Provider configuration</h2><div className="button-row">{selectedProvider && canWrite ? <Button size="sm" variant="secondary" onClick={() => testProviderMutation.mutate()} disabled={testProviderMutation.isPending}><PlugZap size={14} />Kiểm tra kết nối</Button> : null}{selectedProvider && canWrite ? <Button size="sm" variant="danger" onClick={() => confirm('Xóa provider và toàn bộ model?') && deleteProviderMutation.mutate()}><Trash2 size={14} />Xóa</Button> : null}{canWrite ? <Button size="sm" onClick={() => providerMutation.mutate()} disabled={providerMutation.isPending}><Save size={14} />Lưu provider</Button> : null}</div></div>
            <div className="form-grid">
              <Field label="Tên provider"><Input disabled={!canWrite} value={providerForm.name} onChange={(event) => setProviderForm({ ...providerForm, name: event.target.value })} /></Field>
              <Field label="Slug" hint="Định danh ổn định, ví dụ openai hoặc company-gateway."><Input disabled={!canWrite || Boolean(selectedProvider)} value={providerForm.slug} onChange={(event) => setProviderForm({ ...providerForm, slug: event.target.value })} /></Field>
              <Field label="Loại adapter"><Select disabled={!canWrite} value={providerForm.provider_type} onChange={(event) => setProviderForm({ ...providerForm, provider_type: event.target.value as LLMProviderType })}><option value="openai_compatible">OpenAI-compatible</option><option value="anthropic">Anthropic native</option><option value="google_genai">Google Gemini native</option><option value="ollama_native">Ollama native</option></Select></Field>
              <Field label="Base URL" hint={providerForm.provider_type === 'ollama_native' ? 'Local qua Docker: http://host.docker.internal:11434. Ollama Cloud: https://ollama.com.' : 'Có thể để trống với Gemini.'}><Input disabled={!canWrite} value={providerForm.base_url ?? ''} onChange={(event) => setProviderForm({ ...providerForm, base_url: event.target.value || null })} /></Field>
              <Field label="API key" hint={selectedProvider?.has_api_key ? `Đã lưu ${selectedProvider.api_key_hint}. Để trống nếu không đổi.` : providerForm.provider_type === 'ollama_native' ? 'Không cần key cho Ollama local; Ollama Cloud bắt buộc có key.' : 'Key sẽ được mã hóa trước khi ghi vào DB.'}><div className="secret-input"><KeyRound size={16} /><Input disabled={!canWrite} type="password" autoComplete="new-password" value={providerForm.api_key ?? ''} placeholder={selectedProvider?.api_key_hint ?? 'Nhập API key'} onChange={(event) => setProviderForm({ ...providerForm, api_key: event.target.value, clear_api_key: false })} /></div></Field>
              <label className="switch-row"><input type="checkbox" disabled={!canWrite} checked={providerForm.enabled} onChange={(event) => setProviderForm({ ...providerForm, enabled: event.target.checked })} /><span>Bật provider</span></label>
              {selectedProvider?.has_api_key ? <label className="switch-row"><input type="checkbox" disabled={!canWrite} checked={providerForm.clear_api_key} onChange={(event) => setProviderForm({ ...providerForm, clear_api_key: event.target.checked, api_key: '' })} /><span>Xóa API key đang lưu</span></label> : null}
              <Field className="span-2" label="HTTP headers mặc định" hint="Ví dụ OpenRouter có thể thêm HTTP-Referer và X-Title."><KeyValueEditor disabled={!canWrite} value={providerForm.headers} onChange={(headers) => setProviderForm({ ...providerForm, headers })} keyPlaceholder="Header" /></Field>
            </div>
          </Card> : null}

          {selectedProvider ? <Card>
            <div className="card-header"><h2>Models của {selectedProvider.name}</h2>{canWrite ? <Button size="sm" variant="secondary" onClick={addModel}><Plus size={14} />Thêm model</Button> : null}</div>
            <div className="alert alert-info">Thêm model tại đây chỉ đưa model vào danh mục. Để sử dụng, mở menu Agents, chọn model này trong Agent Editor, lưu agent, rồi tạo Thread mới trong Playground.</div>
            <div className="model-list">
              {providerModels.map((model) => <button key={model.id} className={selectedModelId === model.id ? 'selected' : ''} onClick={() => selectModel(model)}><span><strong>{model.display_name}</strong><small>{model.model_id}</small></span><code>{model.registry_name}</code><Badge tone={model.ready ? 'success' : model.enabled ? 'warning' : 'neutral'}>{model.ready ? 'Ready' : model.enabled ? 'Provider chưa sẵn sàng' : 'Off'}</Badge></button>)}
              {!providerModels.length ? <p className="muted">Chưa có model. Hãy thêm model ID mà provider cấp.</p> : null}
            </div>
          </Card> : null}

          {modelForm && selectedProvider ? <Card>
            <div className="card-header"><h2>{selectedModelId ? 'Cập nhật model' : 'Thêm model'}</h2><div className="button-row">{selectedModelId && canWrite ? <Button size="sm" variant="danger" onClick={() => confirm('Xóa model này?') && deleteModelMutation.mutate()}><Trash2 size={14} />Xóa</Button> : null}{canWrite ? <Button size="sm" onClick={() => modelMutation.mutate()} disabled={modelMutation.isPending}><Save size={14} />Lưu model</Button> : null}</div></div>
            <div className="form-grid">
              <Field label="Tên hiển thị"><Input disabled={!canWrite} value={modelForm.display_name} onChange={(event) => setModelForm({ ...modelForm, display_name: event.target.value })} /></Field>
              <Field label="Model ID" hint="Ví dụ gpt-4.1-mini, claude-sonnet-4-5."><Input disabled={!canWrite} value={modelForm.model_id} onChange={(event) => setModelForm({ ...modelForm, model_id: event.target.value })} /></Field>
              <Field label="Registry name" hint="Agent lưu tên này để tham chiếu model."><Input disabled={!canWrite || Boolean(selectedModelId)} value={modelForm.registry_name} onChange={(event) => setModelForm({ ...modelForm, registry_name: event.target.value })} /></Field>
              <Field label="Temperature"><Input disabled={!canWrite} type="number" min={0} max={2} step={0.1} value={modelForm.temperature ?? ''} onChange={(event) => setModelForm({ ...modelForm, temperature: event.target.value === '' ? null : Number(event.target.value) })} /></Field>
              <Field label="Timeout (giây)"><Input disabled={!canWrite} type="number" min={1} value={modelForm.timeout_seconds} onChange={(event) => setModelForm({ ...modelForm, timeout_seconds: Number(event.target.value) })} /></Field>
              <Field label="Max retries"><Input disabled={!canWrite} type="number" min={0} value={modelForm.max_retries} onChange={(event) => setModelForm({ ...modelForm, max_retries: Number(event.target.value) })} /></Field>
              <label className="switch-row"><input type="checkbox" disabled={!canWrite} checked={modelForm.enabled} onChange={(event) => setModelForm({ ...modelForm, enabled: event.target.checked })} /><span>Bật model cho Agent Editor</span></label>
              {selectedProvider.provider_type === 'ollama_native' ? <label className="switch-row"><input type="checkbox" disabled={!canWrite} checked={modelForm.enable_thinking} onChange={(event) => setModelForm({ ...modelForm, enable_thinking: event.target.checked })} /><span>Bật thinking</span></label> : null}
              <Field className="span-2" label="Advanced model options"><JsonEditor readOnly={!canWrite} value={modelForm.extra} onChange={(extra) => setModelForm({ ...modelForm, extra })} rows={7} /></Field>
            </div>
          </Card> : null}
        </div>
      </div>
    </>
  )
}

function errorText(error: unknown): string {
  return error instanceof ApiError ? `${error.code}: ${error.message}` : 'Không thể lưu cấu hình LLM.'
}
