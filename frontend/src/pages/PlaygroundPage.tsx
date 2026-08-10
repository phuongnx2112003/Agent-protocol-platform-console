import { useQuery } from '@tanstack/react-query'
import { Bot, CircleStop, RotateCcw, Send, TerminalSquare, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { A2UIRenderer } from '@/components/A2UIRenderer'
import { Badge, Button, Card, Field, Input, LoadingBlock, PageHeader, Select, Textarea } from '@/components/ui'
import { applyA2UIMessage, contentToText, setJsonPath } from '@/lib/a2ui'
import { api, ApiError, streamAuthenticated } from '@/lib/api'
import type { A2UIComponent, A2UISurface, AgentEvent, MessageMode, TokenUsage } from '@/types'

type TranscriptItem =
  | { kind: 'user' | 'assistant'; content: string; runId: string | null }
  | { kind: 'thinking' | 'plan' | 'tool'; content: string; runId: string | null; label: string }
  | { kind: 'a2ui'; surfaceId: string; runId: string | null }

export function PlaygroundPage() {
  const agentsQuery = useQuery({ queryKey: ['agents'], queryFn: api.agents })
  const threadsQuery = useQuery({ queryKey: ['threads'], queryFn: api.threads, staleTime: 5_000 })
  const agents = useMemo(() => (agentsQuery.data ?? []).filter((item) => item.enabled), [agentsQuery.data])
  const [agentKey, setAgentKey] = useState('')
  const [threadId, setThreadId] = useState('')
  const [mode, setMode] = useState<MessageMode>('auto')
  const [content, setContent] = useState('Hãy giới thiệu khả năng của bạn và trả về một giao diện A2UI đơn giản nếu phù hợp.')
  const [contextText, setContextText] = useState('{\n  "user_id": "console-user",\n  "tenant_id": "local"\n}')
  const [events, setEvents] = useState<AgentEvent[]>([])
  const [activeRunId, setActiveRunId] = useState<string | null>(null)
  const [status, setStatus] = useState('idle')
  const [error, setError] = useState('')
  const [surfaces, setSurfaces] = useState<Record<string, A2UISurface>>({})
  const [usageByRun, setUsageByRun] = useState<Record<string, TokenUsage>>({})
  const streamAbortRef = useRef<AbortController | null>(null)
  const transcriptRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!agentKey && agents.length) setAgentKey(`${agents[0].agent_id}:${agents[0].version}`)
  }, [agentKey, agents])

  useEffect(() => {
    setEvents([])
    setSurfaces({})
    setUsageByRun({})
    streamAbortRef.current?.abort()
    const controller = new AbortController()
    streamAbortRef.current = controller
    const consumeThread = async () => {
      try {
        if (!threadId) {
          const created = await api.createThread({})
          if (!controller.signal.aborted) setThreadId(created.thread_id)
          return
        }
        const history = await api.threadHistory(threadId)
        if (controller.signal.aborted) return
        setEvents(history)
        history.forEach((event) => handleAgentEvent(event))
        const latestEventId = history.at(-1)?.event_id
        const eventPath = latestEventId
          ? `/api/v1/threads/${encodeURIComponent(threadId)}/events?last_event_id=${encodeURIComponent(latestEventId)}`
          : `/api/v1/threads/${encodeURIComponent(threadId)}/events`
        await streamAuthenticated(
          eventPath,
          controller.signal,
          ({ data, id }) => {
            try {
              const event = JSON.parse(data) as AgentEvent
              setEvents((items) => {
                if (id && items.some((item) => item.event_id === id)) return items
                return [...items.slice(-1999), { ...event, event_id: id || event.event_id }]
              })
              handleAgentEvent(event)
            } catch {
              // Heartbeats and malformed diagnostic events are ignored.
            }
          },
        )
      } catch (exception) {
        if (!controller.signal.aborted) {
          setError(exception instanceof ApiError ? `${exception.code}: ${exception.message}` : 'Không thể tải lịch sử thread')
          setStatus('stream disconnected')
        }
      }
    }
    void consumeThread()
    return () => controller.abort()
  }, [threadId])

  const handleAgentEvent = (event: AgentEvent) => {
    if (event.event_type === 'run_started') {
      setStatus('running')
      setActiveRunId(event.run_id)
    }
    if (event.event_type === 'run_completed') {
      setStatus('completed')
      void threadsQuery.refetch()
    }
    if (event.event_type === 'run_failed') setStatus('failed')
    if (event.event_type === 'run_cancelled') setStatus('cancelled')
    if (event.event_type === 'user_input_requested') {
      setStatus('waiting for input')
      setActiveRunId(event.run_id)
    }
    if (event.event_type === 'drain_requested') setStatus('draining')
    if (event.event_type === 'run_drained') setStatus('drained')
    if (event.event_type === 'a2ui_message') {
      setSurfaces((current) => applyA2UIMessage(current, event.payload.message as Record<string, any>))
    }
    if (event.event_type === 'token_usage' && event.run_id) {
      const usage = event.payload as Partial<TokenUsage>
      setUsageByRun((current) => ({
        ...current,
        [event.run_id as string]: {
          input_tokens: Number(usage.input_tokens ?? 0),
          output_tokens: Number(usage.output_tokens ?? 0),
          total_tokens: Number(usage.total_tokens ?? (Number(usage.input_tokens ?? 0) + Number(usage.output_tokens ?? 0))),
        },
      }))
    }
  }

  const selectedAgent = agents.find((item) => `${item.agent_id}:${item.version}` === agentKey)
  const selectedModel = selectedAgent?.model.registry_name || selectedAgent?.model.model_name || 'Chưa cấu hình'
  const threadOptions = useMemo(() => {
    const known = threadsQuery.data ?? []
    if (known.some((item) => item.thread_id === threadId)) return known
    return [{ thread_id: threadId, latest_event_id: '', updated_at: '' }, ...known]
  }, [threadId, threadsQuery.data])
  const threadUsage = Object.values(usageByRun).reduce((total, usage) => ({
    input_tokens: total.input_tokens + usage.input_tokens,
    output_tokens: total.output_tokens + usage.output_tokens,
    total_tokens: total.total_tokens + usage.total_tokens,
  }), { input_tokens: 0, output_tokens: 0, total_tokens: 0 })
  const currentUsage = activeRunId ? usageByRun[activeRunId] : undefined
  const questionByRun = useMemo(() => {
    const result: Record<string, string> = {}
    const pendingByClientId: Record<string, string> = {}
    for (const event of events) {
      if (event.event_type === 'user_message') {
        const content = String(event.payload.content ?? '').trim()
        if (!content) continue
        const clientMessageId = String(event.payload.client_message_id ?? '')
        if (event.run_id) result[event.run_id] = content
        else if (clientMessageId) pendingByClientId[clientMessageId] = content
      }
      if (event.event_type === 'run_started' && event.run_id) {
        const clientMessageId = String(event.payload.client_message_id ?? '')
        result[event.run_id] = pendingByClientId[clientMessageId] ?? String(event.payload.content ?? '').trim()
      }
    }
    return result
  }, [events])
  const transcriptItems = useMemo<TranscriptItem[]>(() => {
    const messages: TranscriptItem[] = []
    const userMessageIds = new Set<string>()
    for (const event of events) {
      if (event.event_type === 'user_message') {
        const content = String(event.payload.content ?? '').trim()
        if (content) {
          const clientMessageId = String(event.payload.client_message_id ?? '')
          if (clientMessageId) userMessageIds.add(clientMessageId)
          messages.push({ kind: 'user', content, runId: event.run_id })
        }
      }
      if (event.event_type === 'run_started') {
        const content = String(event.payload.content ?? '').trim()
        const clientMessageId = String(event.payload.client_message_id ?? '')
        if (content && (!clientMessageId || !userMessageIds.has(clientMessageId))) {
          messages.push({ kind: 'user', content, runId: event.run_id })
        }
      }
      if (event.event_type === 'reasoning_chunk') {
        const content = contentToText(event.payload.content)
        if (!content) continue
        const previous = messages[messages.length - 1]
        if (previous?.kind === 'thinking' && previous.runId === event.run_id) previous.content += content
        else messages.push({ kind: 'thinking', label: 'Thinking / reasoning', content, runId: event.run_id })
      }
      if (event.event_type === 'graph_update') {
        const data = event.payload.data
        const content = typeof data === 'string' ? data : JSON.stringify(data, null, 2)
        if (content && content !== '{}') {
          const existingIndex = messages.findIndex((item) => item.kind === 'plan' && item.runId === event.run_id)
          const existing = existingIndex >= 0 ? messages[existingIndex] : undefined
          if (existing?.kind === 'plan') existing.content = content
          else messages.push({ kind: 'plan', label: 'Plan / progress', content, runId: event.run_id })
        }
      }
      if (event.event_type === 'message_chunk') {
        const content = contentToText(event.payload.content)
        const toolChunks = Array.isArray(event.payload.tool_call_chunks) ? event.payload.tool_call_chunks : []
        for (const tool of toolChunks) {
          if (tool && typeof tool === 'object') {
            const value = tool as Record<string, unknown>
            messages.push({ kind: 'tool', label: `Tool: ${String(value.name ?? 'calling tool')}`, content: String(value.args ?? ''), runId: event.run_id })
          }
        }
        if (!content) continue
        const existingIndex = messages.findIndex((item) => item.kind === 'assistant' && item.runId === event.run_id)
        const existing = existingIndex >= 0 ? messages[existingIndex] : undefined
        if (existing?.kind === 'assistant') existing.content += content
        else messages.push({ kind: 'assistant', content, runId: event.run_id })
      }
      if (event.event_type === 'a2ui_message') {
        const message = event.payload.message as Record<string, unknown> | undefined
        const createSurface = message?.createSurface as Record<string, unknown> | undefined
        const surfaceId = typeof createSurface?.surfaceId === 'string' ? createSurface.surfaceId : ''
        if (surfaceId && !messages.some((item) => item.kind === 'a2ui' && item.surfaceId === surfaceId)) {
          messages.push({ kind: 'a2ui', surfaceId, runId: event.run_id })
        }
      }
    }
    return messages
  }, [events])

  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      const transcript = transcriptRef.current
      if (transcript) transcript.scrollTop = transcript.scrollHeight
    })
    return () => cancelAnimationFrame(frame)
  }, [transcriptItems, status])

  const changeAgent = (nextAgentKey: string) => {
    setAgentKey(nextAgentKey)
    setThreadId('')
    setActiveRunId(null)
    setStatus('idle')
    setError('')
  }

  const deleteCurrentThread = async () => {
    if (!window.confirm(`Xóa toàn bộ lịch sử thread "${threadId}"?`)) return
    setError('')
    try {
      streamAbortRef.current?.abort()
      await api.deleteThread(threadId)
      await threadsQuery.refetch()
      setThreadId('')
      setActiveRunId(null)
      setStatus('idle')
      setEvents([])
      setSurfaces({})
      setUsageByRun({})
    } catch (exception) {
      setError(exception instanceof ApiError ? exception.message : 'Không thể xóa thread')
    }
  }

  const send = async () => {
    if (!selectedAgent || !content.trim()) return
    setError('')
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
      setContent('')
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
      <PageHeader title="Agent Playground" description="Test chat streaming, message steering, RunControl và A2UI renderer." actions={<Button variant="ghost" onClick={() => setThreadId('')}><RotateCcw size={16} />Thread mới</Button>} />
      {error ? <div className="alert alert-danger">{error}</div> : null}
      <div className="playground-layout">
        <aside className="playground-sidebar">
          <Card className="playground-controls">
          <div className="card-header"><h2>Run configuration</h2><Badge tone={status === 'running' ? 'success' : 'neutral'}>{status}</Badge></div>
          <Field label="Agent" hint="Đổi agent sẽ tự tạo thread mới vì mỗi thread được khóa vào một phiên bản agent."><Select value={agentKey} onChange={(event) => changeAgent(event.target.value)}>{agents.map((agent) => <option key={`${agent.agent_id}:${agent.version}`} value={`${agent.agent_id}:${agent.version}`}>{agent.name} · v{agent.version} · {agent.model.registry_name || agent.model.model_name}</option>)}</Select></Field>
          <div className="run-meta"><span>Model đang dùng</span><code>{selectedModel}</code></div>
          <Field label="Thread cũ"><Select value={threadId} onChange={(event) => setThreadId(event.target.value)}>
            {threadOptions.map((thread) => <option key={thread.thread_id} value={thread.thread_id}>{thread.thread_id}{thread.updated_at ? ` · ${new Date(thread.updated_at).toLocaleString()}` : ' · hiện tại'}</option>)}
          </Select></Field>
          <Button variant="danger" size="sm" onClick={() => void deleteCurrentThread()} disabled={status === 'running' || status === 'draining' || status === 'waiting for input'}><Trash2 size={15} /> Xóa thread hiện tại</Button>
          <Field label="Thread ID"><Input value={threadId} onChange={(event) => setThreadId(event.target.value)} /></Field>
          <Field label="Input policy"><Select value={mode} onChange={(event) => setMode(event.target.value as MessageMode)}>{['auto', 'merge_current', 'answer_separately', 'latest_only'].map((value) => <option key={value}>{value}</option>)}</Select></Field>
          <Field label="Runtime context"><Textarea className="code-textarea" rows={6} value={contextText} onChange={(event) => setContextText(event.target.value)} /></Field>
          <div className="run-meta"><span>Active run</span><code>{activeRunId ?? 'none'}</code></div>
          </Card>

          <div className="playground-sidebar-extra">
          <Card className="token-usage-output">
            <div className="card-header"><h2>Token usage</h2><Badge>{threadUsage.total_tokens.toLocaleString()} tokens / thread</Badge></div>
            <div className="run-meta">
              <span>Lượt hiện tại: {(currentUsage?.total_tokens ?? 0).toLocaleString()} tokens</span>
              <span>Input: {(currentUsage?.input_tokens ?? 0).toLocaleString()}</span>
              <span>Output: {(currentUsage?.output_tokens ?? 0).toLocaleString()}</span>
            </div>
          </Card>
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
        </aside>

        <main className="playground-main">
          <div className="playground-output">
            <Card className="chat-output">
            <div className="card-header"><h2><Bot size={18} />Conversation</h2><Badge>{transcriptItems.length} items</Badge></div>
            <div className="chat-transcript" ref={transcriptRef}>
              {transcriptItems.length ? transcriptItems.map((item, index) => {
                const key = `${item.runId ?? 'thread'}-${item.kind}-${index}`
                if (item.kind === 'a2ui') {
                  const surface = surfaces[item.surfaceId]
                  return surface ? <div className="chat-a2ui" key={key}><div className="chat-a2ui-label">A2UI · Agent form</div><A2UIRenderer
                    surface={surface}
                    onAction={(component, action) => void submitAction(surface, component, action)}
                    onDataChange={(path, value) => setSurfaces((current) => ({
                      ...current,
                      [surface.surfaceId]: {
                        ...current[surface.surfaceId],
                        dataModel: setJsonPath(current[surface.surfaceId]?.dataModel, path, value),
                      },
                    }))}
                  /></div> : null
                }
                if (item.kind === 'user' || item.kind === 'assistant') {
                  return <div className={`chat-bubble chat-bubble-${item.kind}`} key={key}><span className="chat-role">{item.kind === 'user' ? 'Bạn' : 'Agent'}</span>{item.kind === 'assistant' && item.runId && questionByRun[item.runId] ? <div className="chat-answer-context">Trả lời cho: {questionByRun[item.runId]}</div> : null}<div className="chat-content">{item.content}</div></div>
                }
                if ('label' in item) return <details className={`chat-activity chat-activity-${item.kind}`} key={key} open={status === 'running'}><summary>{item.label}</summary><pre>{item.content}</pre></details>
                return null
              }) : <span className="muted">Chưa có lịch sử hội thoại trong thread này.</span>}
            </div>
          </Card>
          </div>
          <Card className="chat-composer">
            <Field label="Tin nhắn"><Textarea rows={3} value={content} onChange={(event) => setContent(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) void send() }} /></Field>
            <div className="composer-footer"><span className="muted">Ctrl/Cmd + Enter để gửi</span><div className="button-row"><Button onClick={() => void send()}><Send size={16} />Gửi message</Button><Button variant="danger" onClick={() => void api.cancelThread(threadId)}><CircleStop size={16} />Cancel</Button></div></div>
          </Card>
        </main>
      </div>
    </>
  )
}
