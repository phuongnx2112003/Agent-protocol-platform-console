import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Save, UserCog } from 'lucide-react'
import { useState } from 'react'
import { api, ApiError } from '@/lib/api'
import type { PlatformRole, PlatformUser } from '@/types'
import { Badge, Button, Card, Field, Input, LoadingBlock, PageHeader, Select } from '@/components/ui'

const roles: PlatformRole[] = ['viewer', 'editor', 'admin']

export function UsersPage() {
  const client = useQueryClient()
  const users = useQuery({ queryKey: ['users'], queryFn: api.users })
  const [selected, setSelected] = useState<PlatformUser | null>(null)
  const [message, setMessage] = useState('')
  const [draft, setDraft] = useState({
    username: '', password: '', email: '', display_name: '', role: 'viewer' as PlatformRole,
  })
  const create = useMutation({
    mutationFn: () => api.createUser({ ...draft, email: draft.email || null }),
    onSuccess: async () => {
      setMessage('Đã tạo người dùng.')
      setDraft({ username: '', password: '', email: '', display_name: '', role: 'viewer' })
      await client.invalidateQueries({ queryKey: ['users'] })
    },
    onError: (error) => setMessage(error instanceof ApiError ? `${error.code}: ${error.message}` : 'Không thể tạo user'),
  })
  const update = useMutation({
    mutationFn: (user: PlatformUser) => api.updateUser(user.id, {
      display_name: user.display_name,
      email: user.email,
      role: user.role,
      is_active: user.is_active,
    }),
    onMutate: async (nextUser) => {
      await client.cancelQueries({ queryKey: ['users'] })
      const previous = client.getQueryData<PlatformUser[]>(['users'])
      client.setQueryData<PlatformUser[]>(['users'], (items = []) =>
        items.map((item) => item.id === nextUser.id ? nextUser : item),
      )
      return { previous }
    },
    onSuccess: async (saved) => {
      setSelected(saved)
      setMessage('Đã cập nhật người dùng.')
      client.setQueryData<PlatformUser[]>(['users'], (items = []) =>
        items.map((item) => item.id === saved.id ? saved : item),
      )
    },
    onError: (error, _user, context) => {
      if (context?.previous) client.setQueryData(['users'], context.previous)
      setMessage(error instanceof ApiError ? `${error.code}: ${error.message}` : 'Không thể cập nhật user')
    },
    onSettled: async () => {
      await client.invalidateQueries({ queryKey: ['users'] })
    },
  })

  if (users.isLoading) return <LoadingBlock />
  if (users.error) return <div className="alert alert-danger">Không thể tải danh sách người dùng.</div>

  return (
    <>
      <PageHeader title="Người dùng & RBAC" description="Quản lý viewer, editor và administrator." />
      {message ? <div className="alert alert-info">{message}</div> : null}
      <div className="two-column">
        <Card>
          <div className="card-header"><h2>Tạo tài khoản</h2><Plus size={18} /></div>
          <div className="form-grid">
            <Field label="Username"><Input value={draft.username} onChange={(event) => setDraft({ ...draft, username: event.target.value })} /></Field>
            <Field label="Display name"><Input value={draft.display_name} onChange={(event) => setDraft({ ...draft, display_name: event.target.value })} /></Field>
            <Field label="Email"><Input value={draft.email} onChange={(event) => setDraft({ ...draft, email: event.target.value })} /></Field>
            <Field label="Role"><Select value={draft.role} onChange={(event) => setDraft({ ...draft, role: event.target.value as PlatformRole })}>{roles.map((role) => <option key={role}>{role}</option>)}</Select></Field>
            <Field label="Password" className="span-2"><Input type="password" value={draft.password} onChange={(event) => setDraft({ ...draft, password: event.target.value })} /></Field>
          </div>
          <Button disabled={create.isPending || draft.password.length < 12 || !draft.username || !draft.display_name} onClick={() => create.mutate()}><Plus size={16} />Tạo user</Button>
        </Card>
        <Card>
          <div className="card-header"><h2>Danh sách</h2><Badge>{users.data?.length ?? 0}</Badge></div>
          <div className="management-list flat-list">
            {(users.data ?? []).map((user) => (
              <button key={user.id} className={selected?.id === user.id ? 'selected' : ''} onClick={() => setSelected({ ...user })}>
                <span className="list-icon"><UserCog size={17} /></span>
                <span><strong>{user.display_name}</strong><small>{user.username}</small></span>
                <Badge tone={user.is_active ? 'success' : 'neutral'}>{user.role}</Badge>
              </button>
            ))}
          </div>
        </Card>
      </div>
      {selected ? <Card>
        <div className="card-header"><h2>Chỉnh sửa {selected.username}</h2></div>
        <div className="form-grid">
          <Field label="Display name"><Input value={selected.display_name} onChange={(event) => setSelected({ ...selected, display_name: event.target.value })} /></Field>
          <Field label="Email"><Input value={selected.email ?? ''} onChange={(event) => setSelected({ ...selected, email: event.target.value || null })} /></Field>
          <Field label="Role"><Select value={selected.role} onChange={(event) => setSelected({ ...selected, role: event.target.value as PlatformRole })}>{roles.map((role) => <option key={role}>{role}</option>)}</Select></Field>
          <label className="switch-row"><input type="checkbox" checked={selected.is_active} onChange={(event) => setSelected({ ...selected, is_active: event.target.checked })} /><span>Active</span></label>
        </div>
        <Button disabled={update.isPending} onClick={() => update.mutate(selected)}><Save size={16} />Lưu user</Button>
      </Card> : null}
    </>
  )
}
