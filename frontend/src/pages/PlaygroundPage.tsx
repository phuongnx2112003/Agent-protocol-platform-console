import { useQuery } from '@tanstack/react-query'
import { Bot, BrainCircuit, CircleStop, RotateCcw, Send, TerminalSquare } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { A2UIRenderer } from '@/components/A2UIRenderer'
import { Badge, Button, Card, Field, Input, LoadingBlock, PageHeader, Select, Textarea } from '@/components/ui'
import { applyA2UIMessage, contentToText } from '@/lib/a2ui'
import { API_BASE_URL, api, ApiError } from '@/lib/api'
import type { A2UIComponent, A2UISurface, AgentEvent, MessageMode } from '@/types'

const eventTypes = [
  'run_started', 'reasoning_chunk', 'message_chunk', 'graph_update', 'run_completed', 'run_failed',
  'run_cancelled', 'drain_requested', 'run_drained', 'command_applied',
  'command_accepted', 'message_queued', 'thread_idle', 'a2ui_message',
  'a2ui_action_received', 'command_rejected', 'run_orphaned',
]

export function PlaygroundPage() {
  const agentsQuery = useQuery({ queryKey: ['agents'], queryFn: api.agents })
  const agents = useMemo(() => (agentsQuery.data ?? []).filter((item) => item.enabled), [agentsQuery.data])
  const [agentKey, setAgentKey] = useState('')
  const [threadId, setThreadId] = useState(() => `console-${crypto.randomUUID().slice(0, 8)}`)
  const [mode, setMode] = useState<MessageMode>('auto')
  const [content, setContent] = useState('Hãy giới thiệu khả năng của bạn và trả về một giao diện A2UI đơn giản nếu phù hợp.')
  const [contextText, setContextText] = useState('{\n  "user_id": "console-user",\n  "tenant_id": "local"\n}')
  const [events, setEvents] = useState<AgentEvent[]>([])
  const [assistantText, setAssistantText] = useState('')
  const [reasoningText, setReasoningText] = useState('')
  const [activeRunId, setActiveRunId] = useState<string | null>(null)
  const [status, setStatus] = useState('idle')
  const [error, setError] = useState('')
  const [surfaces, setSurfaces] = useState<Record<string, A2UISurface>>({})
  const sourceRef = useRef<EventSource | null>(null)

  useEffect(() => {
    if (!agentKey && agents.length) setAgentKey(`${agents[0].agent_id}:${agents[0].version}`)
  }, [agentKey, agents])

  useEffect(() => {
    setEvents([])
    setAssistantText('')
    setReasoningText('')
    setSurfaces({})
    sourceRef.current?.close()
    const source = new EventSource(`${API_BASE_URL}/api/v1/threads/${encodeURIComponent(threadId)}/events`)
    sourceRef.current = source

    const listener = (raw: Event) => {
      const message = raw as MessageEvent<string>
      try {
        const event = JSON.parse(message.data) as AgentEvent
        setEvents((items) => [...items.slice(-299), event])
        handleAgentEvent(event)
      } catch {
        // Heartbeats and malformed diagnostic events are ignored.
      }
    }
    eventTypes.forEach((name) => source.addEventListener(name, listener))
    source.onerror = () => setStatus((current) => current === 'idle' ? 'stream reconnecting' : current)
    return () => source.close()
  }, [threadId])

  const handleAgentEvent = (event: AgentEvent) => {
    if (event.event_type === 'run_started') {
      setStatus('running')
      setActiveRunId(event.run_id)
    }
    if (event.event_type === 'reasoning_chunk') {
      const chunk = contentToText(event.payload.content)
      if (chunk) setReasoningText((value) => value + chunk)
    }
    if (event.event_type === 'message_chunk') {
      const chunk = contentToText(event.payload.content)
      if (chunk) setAssistantText((value) => value + chunk)
    }
    if (event.event_type === 'run_completed') setStatus('completed')
    if (event.event_type === 'run_failed') setStatus('failed')
    if (event.event_type === 'run_cancelled') setStatus('cancelled')
    if (event.event_type === 'drain_requested') setStatus('draining')
    if (event.event_type === 'run_drained') setStatus('drained')
    if (event.event_type === 'a2ui_message') {
      setSurfaces((current) => applyA2UIMessage(current, event.payload.message as Record<string, any>))
    }
  }

  const selectedAgent = agents.find((item) => `${item.agent_id}:${item.version}` === agentKey)

  const send = async () => {
    if (!selectedAgent || !content.trim()) return
    setError('')
    if (status !== 'running' && status !== 'draining') {
      setAssistantText('')
      setReasoningText('')
    }
    try {
      const context = JSON.parse(contextText) as Record<string, unknown>
      const response = await api.submitMessage(threadId, {
        content: content.trim(),
        mode,
        agent_id: selectedAgent.agent_id,
        agent_version: selectedAgent.version,
        target_run_id: activeRunId,
        context,
      })
      setActiveRunId(response.active_run_id ?? activeRunId)
      setStatus(response.action ?? 'accepted')
    } catch (exception) {
      setError(exception instanceof ApiError ? exception.message : 'Không thể gửi message')
    }
  }

  const submitAction = async (surface: A2UISurface, component: A2UIComponent, action: Record<string, unknown>) => {
    if (!selectedAgent) return
    const actionName = String(action.name ?? 'submit')
    await api.a2uiAction(threadId, {
      message: {
        version: 'v0.9.1',
        action: {
          name: actionName,
          surfaceId: surface.surfaceId,
          sourceComponentId: component.id,
          timestamp: new Date().toISOString(),
          context: (action.context as Record<string, unknown> | undefined) ?? {},
        },
      },
      data_model: surface.dataModel,
      agent_id: selectedAgent.agent_id,
      agent_version: selectedAgent.version,
      target_run_id: activeRunId,
    })
  }

  if (agentsQuery.isLoading) return <LoadingBlock />

  return (
    <>
      <PageHeader title="Agent Playground" description="Test chat streaming, message steering, RunControl và A2UI renderer." actions={<Button variant="ghost" onClick={() => setThreadId(`console-${crypto.randomUUID().slice(0, 8)}`)}><RotateCcw size={16} />Thread mới</Button>} />
      {error ? <div className="alert alert-danger">{error}</div> : null}
      <div className="playground-layout">
        <Card className="playground-controls">
          <div className="card-header"><h2>Run configuration</h2><Badge tone={status === 'running' ? 'success' : 'neutral'}>{status}</Badge></div>
          <Field label="Agent"><Select value={agentKey} onChange={(event) => setAgentKey(event.target.value)}>{agents.map((agent) => <option key={`${agent.agent_id}:${agent.version}`} value={`${agent.agent_id}:${agent.version}`}>{agent.name} · v{agent.version}</option>)}</Select></Field>
          <Field label="Thread ID"><Input value={threadId} onChange={(event) => setThreadId(event.target.value)} /></Field>
          <Field label="Input policy"><Select value={mode} onChange={(event) => setMode(event.target.value as MessageMode)}>{['auto', 'merge_current', 'answer_separately', 'latest_only'].map((value) => <option key={value}>{value}</option>)}</Select></Field>
          <Field label="Runtime context"><Textarea className="code-textarea" rows={6} value={contextText} onChange={(event) => setContextText(event.target.value)} /></Field>
          <Field label="User message"><Textarea rows={9} value={content} onChange={(event) => setContent(event.target.value)} /></Field>
          <div className="button-row">
            <Button onClick={() => void send()}><Send size={16} />Gửi message</Button>
            <Button variant="danger" onClick={() => void api.cancelThread(threadId)}><CircleStop size={16} />Cancel</Button>
          </div>
          <div className="run-meta"><span>Active run</span><code>{activeRunId ?? 'none'}</code></div>
        </Card>

        <div className="playground-output">
          <Card className="reasoning-output">
            <details open={Boolean(reasoningText)}>
              <summary><span><BrainCircuit size={18} />Model reasoning</span><Badge>{reasoningText.length} chars</Badge></summary>
              <div className="reasoning-message">{reasoningText || <span className="muted">Provider chưa trả reasoning, hoặc model không hỗ trợ xuất reasoning.</span>}</div>
            </details>
          </Card>
          <Card className="chat-output">
            <div className="card-header"><h2><Bot size={18} />Assistant output</h2><Badge>{assistantText.length} chars</Badge></div>
            <div className="assistant-message">{assistantText || <span className="muted">Answer token stream sẽ hiển thị tại đây.</span>}</div>
          </Card>
          {Object.values(surfaces).map((surface) => <A2UIRenderer key={surface.surfaceId} surface={surface} onAction={(component, action) => void submitAction(surface, component, action)} />)}
          <Card>
            <div className="card-header"><h2><TerminalSquare size={18} />Event stream</h2><Badge>{events.length}</Badge></div>
            <div className="event-log">
              {[...events].reverse().map((event) => (
                <details key={event.event_id}>
                  <summary><Badge tone={event.event_type.includes('failed') ? 'danger' : event.event_type.includes('completed') ? 'success' : 'neutral'}>{event.event_type}</Badge><code>{event.run_id ?? 'thread'}</code><time>{new Date(event.created_at).toLocaleTimeString()}</time></summary>
                  <pre>{JSON.stringify(event.payload, null, 2)}</pre>
                </details>
              ))}
            </div>
          </Card>
        </div>
      </div>
    </>
  )
}

