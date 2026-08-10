export type PlatformRole = string

export interface PlatformRoleDefinition {
  slug: string
  name: string
  description: string
  permissions: string[]
  is_system: boolean
  user_count: number
  created_at: string
  updated_at: string
}

export interface RBACPermission {
  value: string
  group: string
  action: string
}

export interface AuthUser {
  id: string
  username: string
  email: string | null
  display_name: string
  role: PlatformRole
  permissions: string[]
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface TokenResponse {
  access_token: string
  token_type: string
  expires_in: number
  user: AuthUser
}

export interface AuditLog {
  id: number
  actor_user_id: string | null
  actor_username: string
  actor_role: string
  action: string
  resource_type: string
  resource_id: string
  outcome: string
  request_id: string | null
  ip_address: string | null
  before_data: Record<string, unknown> | null
  after_data: Record<string, unknown> | null
  metadata_data: Record<string, unknown> | null
  error_code: string | null
  error_message: string | null
  created_at: string
}

export interface PlatformUser {
  id: string
  username: string
  email: string | null
  display_name: string
  role: PlatformRole
  is_active: boolean
  permissions: string[]
  created_at: string
  updated_at: string
}

export type MessageMode = 'auto' | 'merge_current' | 'answer_separately' | 'latest_only'

export interface HealthResponse {
  status: string
  protocols: { a2a: boolean; ag_ui: boolean; a2ui: boolean }
}

export interface AdminOverview {
  application: string
  config_revision: number
  agents: { definitions: number; enabled: number; identities: number }
  capabilities: {
    tools: number
    middleware: number
    mcp_servers: number
    models: number
    registered_subagents: number
  }
  protocols: { a2a: boolean; ag_ui: boolean; a2ui: boolean }
}

export interface NamedComponentDefinition {
  name: string
  config: Record<string, unknown>
}

export interface ModelDefinition {
  registry_name?: string | null
  adapter: 'openai_compatible' | 'ollama_native'
  model_name?: string | null
  base_url?: string | null
  api_path: string
  api_key_secret?: string | null
  api_key_header: string
  api_key_prefix: string
  headers: Record<string, string>
  headers_from_secrets: Record<string, string>
  enable_thinking: boolean
  timeout_seconds: number
  max_retries: number
  temperature?: number | null
  extra: Record<string, unknown>
}

export interface MCPDefinition {
  server_names: string[]
  tool_allowlist: string[]
  tool_denylist: string[]
  handle_tool_errors: boolean
  tool_name_prefix: boolean
}

export interface PermissionDefinition {
  operations: Array<'read' | 'write'>
  paths: string[]
  mode: 'allow' | 'deny' | 'interrupt'
}

export interface BackendDefinition {
  kind: 'state' | 'filesystem' | 'local_shell' | 'store' | 'composite' | 'registry'
  root_dir?: string | null
  virtual_mode: boolean
  env: Record<string, string>
  env_from_secrets: Record<string, string>
  namespace: string[]
  namespace_context_keys: string[]
  registry_name?: string | null
  default?: BackendDefinition | null
  routes: Record<string, BackendDefinition>
}

export interface ResponseFormatDefinition {
  registry_name?: string | null
  json_schema?: Record<string, unknown> | null
}

export interface SubagentDefinition {
  name: string
  description: string
  system_prompt: string
  tool_names: string[]
  mcp: MCPDefinition
  model?: ModelDefinition | null
  middleware: NamedComponentDefinition[]
  skills: string[]
  permissions: PermissionDefinition[]
  interrupt_on: Record<string, boolean | Record<string, unknown>>
  response_format?: ResponseFormatDefinition | null
}

export interface AgentDefinition {
  agent_id: string
  version: number
  name: string
  description: string
  system_prompt: string
  model: ModelDefinition
  tool_names: string[]
  mcp: MCPDefinition
  middleware: NamedComponentDefinition[]
  subagents: SubagentDefinition[]
  registered_subagent_names: string[]
  skills: string[]
  memory: string[]
  permissions: PermissionDefinition[]
  backend: BackendDefinition
  interrupt_on: Record<string, boolean | Record<string, unknown>>
  response_format?: ResponseFormatDefinition | null
  state_schema_name?: string | null
  context_schema_name?: string | null
  checkpointer_name?: string | null
  store_name?: string | null
  debug: boolean
  graph_name?: string | null
  cache_name?: string | null
  seed_files: Array<{ virtual_path: string; source_path: string }>
  enabled: boolean
  tags: string[]
}

export interface Capabilities {
  tools: string[]
  middleware: string[]
  mcp_servers: string[]
  models: string[]
  response_formats: string[]
  state_schemas: string[]
  context_schemas: string[]
  checkpointers: string[]
  registered_subagents: string[]
  stores: string[]
  caches: string[]
  registered_backends: string[]
}

export interface MCPServerDefinition {
  name: string
  transport: 'http' | 'streamable_http' | 'sse' | 'stdio'
  enabled: boolean
  url?: string | null
  command?: string | null
  args: string[]
  cwd?: string | null
  env: Record<string, string>
  env_from_secrets: Record<string, string>
  headers: Record<string, string>
  headers_from_secrets: Record<string, { secret_name: string; prefix: string }>
}

export type LLMProviderType = 'openai_compatible' | 'anthropic' | 'google_genai' | 'ollama_native'

export interface LLMProvider {
  id: string
  slug: string
  name: string
  provider_type: LLMProviderType
  base_url: string | null
  has_api_key: boolean
  api_key_hint: string | null
  headers: Record<string, string>
  enabled: boolean
  model_count: number
  ready_model_count: number
  created_at: string
  updated_at: string
}

export interface LLMProviderWrite {
  slug: string
  name: string
  provider_type: LLMProviderType
  base_url: string | null
  api_key?: string | null
  clear_api_key: boolean
  headers: Record<string, string>
  enabled: boolean
}

export interface LLMModel {
  id: string
  provider_id: string
  provider_slug: string
  provider_name: string
  provider_type: LLMProviderType
  registry_name: string
  display_name: string
  model_id: string
  temperature: number | null
  timeout_seconds: number
  max_retries: number
  enable_thinking: boolean
  extra: Record<string, unknown>
  enabled: boolean
  ready: boolean
  created_at: string
  updated_at: string
}

export type LLMModelWrite = Omit<LLMModel, 'id' | 'provider_slug' | 'provider_name' | 'provider_type' | 'ready' | 'created_at' | 'updated_at'>

export interface ManagedTool {
  id: string
  name: string
  display_name: string
  description: string
  tool_type: 'http_json' | 'python'
  code: string | null
  url: string | null
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  headers: Record<string, string>
  auth_header: string
  auth_prefix: string
  has_api_key: boolean
  api_key_hint: string | null
  input_schema: Record<string, unknown>
  response_mode: 'json' | 'text'
  timeout_seconds: number
  allow_private_network: boolean
  enabled: boolean
  created_at: string
  updated_at: string
}

export type ManagedToolWrite = Omit<ManagedTool, 'id' | 'has_api_key' | 'api_key_hint' | 'created_at' | 'updated_at'> & {
  api_key?: string | null
  clear_api_key: boolean
}

export interface RemoteA2AAgent {
  remote_agent_id: string
  base_url: string
  enabled: boolean
  description: string
}

export interface AgentEvent {
  event_id: string
  thread_id: string
  run_id: string | null
  event_type: string
  payload: Record<string, any>
  created_at: string
}

export interface TokenUsage {
  input_tokens: number
  output_tokens: number
  total_tokens: number
}

export interface ThreadSummary {
  thread_id: string
  latest_event_id: string
  updated_at: string
}

export interface A2UIComponent {
  id: string
  component: 'Column' | 'Row' | 'Card' | 'Text' | 'Input' | 'Button' | 'Progress' | string
  children?: string[]
  [key: string]: unknown
}

export interface A2UISurface {
  surfaceId: string
  catalogId: string
  components: Record<string, A2UIComponent>
  dataModel: unknown
  theme?: Record<string, unknown>
}
