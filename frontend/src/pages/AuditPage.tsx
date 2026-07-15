import { useQuery } from '@tanstack/react-query'
import { FileClock, Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import { api } from '@/lib/api'
import { Badge, Card, Input, LoadingBlock, PageHeader } from '@/components/ui'

export function AuditPage() {
  const [search, setSearch] = useState('')
  const query = useQuery({ queryKey: ['audit-logs'], queryFn: () => api.auditLogs() })
  const rows = useMemo(() => {
    const value = search.trim().toLowerCase()
    return (query.data ?? []).filter((item) => !value || [item.actor_username, item.action, item.resource_type, item.resource_id, item.error_code].join(' ').toLowerCase().includes(value))
  }, [query.data, search])
  if (query.isLoading) return <LoadingBlock />
  if (query.error) return <div className="alert alert-danger">Không thể tải audit log.</div>
  return (
    <>
      <PageHeader title="Audit trail" description="Lịch sử bất biến của thay đổi cấu hình, user và đăng nhập." />
      <Card className="toolbar-card"><div className="search-box"><Search size={17} /><Input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Actor, action, resource, error code…" /></div><Badge>{rows.length} records</Badge></Card>
      <Card>
        <div className="audit-table">
          <div className="audit-row audit-head"><span>Time</span><span>Actor</span><span>Action</span><span>Resource</span><span>Outcome</span></div>
          {rows.map((item) => <details key={item.id} className="audit-entry">
            <summary className="audit-row"><span>{new Date(item.created_at).toLocaleString()}</span><span>{item.actor_username}<small>{item.actor_role}</small></span><span>{item.action}</span><span>{item.resource_type}<small>{item.resource_id}</small></span><Badge tone={item.outcome === 'success' ? 'success' : 'danger'}>{item.outcome}</Badge></summary>
            <div className="audit-detail"><FileClock size={17} /><pre>{JSON.stringify({ request_id: item.request_id, error_code: item.error_code, error_message: item.error_message, before: item.before_data, after: item.after_data, metadata: item.metadata_data }, null, 2)}</pre></div>
          </details>)}
        </div>
      </Card>
    </>
  )
}
