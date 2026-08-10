import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { KeyRound, Plus, Save, ShieldCheck, Trash2, UserCog, Users } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { api, ApiError } from '@/lib/api'
import type { PlatformRoleDefinition, PlatformUser, RBACPermission } from '@/types'
import { Badge, Button, Card, Field, Input, LoadingBlock, PageHeader, Select, Textarea } from '@/components/ui'
import { useAuthStore } from '@/store/auth'

type RoleDraft = Pick<PlatformRoleDefinition, 'slug' | 'name' | 'description' | 'permissions' | 'is_system' | 'user_count'>
const blankRole = (): RoleDraft => ({ slug: 'custom-role', name: 'Custom role', description: '', permissions: [], is_system: false, user_count: 0 })

export function UsersPage() {
  const client = useQueryClient()
  const setUser = useAuthStore((state) => state.setUser)
  const canWriteUsers = useAuthStore((state) => state.hasPermission('users:write'))
  const canWriteRoles = useAuthStore((state) => state.hasPermission('roles:write'))
  const users = useQuery({ queryKey: ['users'], queryFn: api.users })
  const roles = useQuery({ queryKey: ['roles'], queryFn: api.roles })
  const permissions = useQuery({ queryKey: ['permissions'], queryFn: api.permissions })
  const [tab, setTab] = useState<'users' | 'roles'>('users')
  const [selected, setSelected] = useState<PlatformUser | null>(null)
  const [selectedRole, setSelectedRole] = useState<RoleDraft | null>(null)
  const [creatingRole, setCreatingRole] = useState(false)
  const [newPassword, setNewPassword] = useState('')
  const [message, setMessage] = useState('')
  const [draft, setDraft] = useState({
    username: '', password: '', email: '', display_name: '', role: 'viewer',
  })

  // Refresh the current principal so a long-lived browser session picks up
  // the dynamic role permissions added by the backend without requiring a
  // manual logout/login cycle.
  useEffect(() => {
    void api.me().then(setUser).catch(() => undefined)
  }, [setUser])

  const refresh = async () => Promise.all([
    client.invalidateQueries({ queryKey: ['users'] }),
    client.invalidateQueries({ queryKey: ['roles'] }),
  ])
  const createUser = useMutation({
    mutationFn: () => api.createUser({ ...draft, email: draft.email || null }),
    onSuccess: async () => {
      setMessage('Đã tạo người dùng và gán role.')
      setDraft({ username: '', password: '', email: '', display_name: '', role: 'viewer' })
      await refresh()
    },
    onError: (error) => setMessage(errorText(error)),
  })
  const updateUser = useMutation({
    mutationFn: (user: PlatformUser) => api.updateUser(user.id, {
      display_name: user.display_name, email: user.email, role: user.role,
      is_active: user.is_active, ...(newPassword ? { password: newPassword } : {}),
    }),
    onSuccess: async (saved) => {
      setSelected(saved); setNewPassword(''); setMessage('Đã cập nhật user. Quyền mới có hiệu lực ngay.'); await refresh()
    },
    onError: (error) => setMessage(errorText(error)),
  })
  const saveRole = useMutation({
    mutationFn: () => creatingRole
      ? api.createRole(selectedRole!)
      : api.updateRole(selectedRole!.slug, selectedRole!),
    onSuccess: async (saved) => {
      setSelectedRole(saved)
      setSelected((current) => current?.role === saved.slug ? { ...current, permissions: saved.permissions } : current)
      setCreatingRole(false); setMessage('Đã lưu role và cập nhật quyền tức thời.'); await refresh()
    },
    onError: (error) => setMessage(errorText(error)),
  })
  const deleteRole = useMutation({
    mutationFn: () => api.deleteRole(selectedRole!.slug),
    onSuccess: async () => { setSelectedRole(null); setMessage('Đã xóa role.'); await refresh() },
    onError: (error) => setMessage(errorText(error)),
  })

  const grouped = useMemo(() => groupPermissions(permissions.data?.permissions ?? []), [permissions.data])
  if (users.isLoading || roles.isLoading || permissions.isLoading) return <LoadingBlock />
  if (users.error || roles.error || permissions.error) return <div className="alert alert-danger">Không thể tải dữ liệu RBAC.</div>
  const roleList = roles.data ?? []

  return <>
    <PageHeader title="Người dùng & RBAC" description="Quản lý tài khoản, custom role và permission theo nguyên tắc least privilege." />
    {message ? <div className="alert alert-info">{message}</div> : null}
    <div className="metric-grid rbac-metrics">
      <Card className="metric-card"><span className="metric-icon"><Users size={20} /></span><div><span>Người dùng</span><strong>{users.data?.length ?? 0}</strong><small>{users.data?.filter((item) => item.is_active).length ?? 0} đang hoạt động</small></div></Card>
      <Card className="metric-card"><span className="metric-icon"><ShieldCheck size={20} /></span><div><span>Roles</span><strong>{roleList.length}</strong><small>{roleList.filter((item) => !item.is_system).length} tùy chỉnh</small></div></Card>
      <Card className="metric-card"><span className="metric-icon"><KeyRound size={20} /></span><div><span>Permissions</span><strong>{permissions.data?.permissions.length ?? 0}</strong><small>{Object.keys(grouped).length} nhóm tài nguyên</small></div></Card>
    </div>
    <div className="tabs"><button className={tab === 'users' ? 'active' : ''} onClick={() => setTab('users')}>Users</button><button className={tab === 'roles' ? 'active' : ''} onClick={() => setTab('roles')}>Roles & permissions</button></div>

    {tab === 'users' ? <>
      <div className="two-column">
        <Card>
          <div className="card-header"><h2>Tạo tài khoản</h2><Plus size={18} /></div>
          <div className="form-grid">
            <Field label="Username"><Input disabled={!canWriteUsers} value={draft.username} onChange={(e) => setDraft({ ...draft, username: e.target.value })} /></Field>
            <Field label="Display name"><Input disabled={!canWriteUsers} value={draft.display_name} onChange={(e) => setDraft({ ...draft, display_name: e.target.value })} /></Field>
            <Field label="Email"><Input disabled={!canWriteUsers} value={draft.email} onChange={(e) => setDraft({ ...draft, email: e.target.value })} /></Field>
            <Field label="Role"><RoleSelect disabled={!canWriteUsers} roles={roleList} value={draft.role} onChange={(role) => setDraft({ ...draft, role })} /></Field>
            <Field label="Password" className="span-2" hint="Tối thiểu 6 ký tự."><Input disabled={!canWriteUsers} type="password" autoComplete="new-password" value={draft.password} onChange={(e) => setDraft({ ...draft, password: e.target.value })} /></Field>
          </div>
          {canWriteUsers ? <Button disabled={createUser.isPending || draft.password.length < 6 || !draft.username || !draft.display_name} onClick={() => createUser.mutate()}><Plus size={16} />Tạo user</Button> : null}
        </Card>
        <Card>
          <div className="card-header"><h2>Danh sách</h2><Badge>{users.data?.length ?? 0}</Badge></div>
          <div className="management-list flat-list rbac-user-list">{(users.data ?? []).map((user) => <button key={user.id} className={selected?.id === user.id ? 'selected' : ''} onClick={() => { setSelected({ ...user }); setNewPassword('') }}>
            <span className="list-icon"><UserCog size={17} /></span><span><strong>{user.display_name}</strong><small>{user.username} · {user.permissions.length} quyền</small></span><Badge tone={user.is_active ? 'success' : 'neutral'}>{user.role}</Badge>
          </button>)}</div>
        </Card>
      </div>
      {selected ? <Card>
        <div className="card-header"><h2>Chỉnh sửa {selected.username}</h2><Badge tone={selected.is_active ? 'success' : 'neutral'}>{selected.is_active ? 'Active' : 'Disabled'}</Badge></div>
        <div className="form-grid">
          <Field label="Display name"><Input disabled={!canWriteUsers} value={selected.display_name} onChange={(e) => setSelected({ ...selected, display_name: e.target.value })} /></Field>
          <Field label="Email"><Input disabled={!canWriteUsers} value={selected.email ?? ''} onChange={(e) => setSelected({ ...selected, email: e.target.value || null })} /></Field>
          <Field label="Role"><RoleSelect disabled={!canWriteUsers} roles={roleList} value={selected.role} onChange={(role) => setSelected({ ...selected, role, permissions: roleList.find((item) => item.slug === role)?.permissions ?? [] })} /></Field>
          <label className="switch-row"><input disabled={!canWriteUsers} type="checkbox" checked={selected.is_active} onChange={(e) => setSelected({ ...selected, is_active: e.target.checked })} /><span>Tài khoản hoạt động</span></label>
          <Field className="span-2" label="Đặt mật khẩu mới" hint="Tối thiểu 6 ký tự. Để trống nếu không đổi. Khi đổi, mọi refresh session hiện tại của user sẽ bị thu hồi."><Input disabled={!canWriteUsers} type="password" autoComplete="new-password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} /></Field>
        </div>
        <div className="permission-preview"><strong>Quyền hiệu lực ({selected.permissions.length})</strong><div className="chip-row">{selected.permissions.map((item) => <Badge key={item}>{item}</Badge>)}</div></div>
        {canWriteUsers ? <Button disabled={updateUser.isPending || Boolean(newPassword && newPassword.length < 6)} onClick={() => updateUser.mutate(selected)}><Save size={16} />Lưu user</Button> : null}
      </Card> : null}
    </> : <div className="management-layout rbac-role-layout">
      <Card className="management-list">
        {roleList.map((role) => <button key={role.slug} className={!creatingRole && selectedRole?.slug === role.slug ? 'selected' : ''} onClick={() => { setCreatingRole(false); setSelectedRole({ ...role, permissions: [...role.permissions] }) }}>
          <span className="list-icon"><ShieldCheck size={17} /></span><span><strong>{role.name}</strong><small>{role.slug} · {role.user_count} user</small></span><Badge tone={role.is_system ? 'info' : 'neutral'}>{role.permissions.length}</Badge>
        </button>)}
        {canWriteRoles ? <Button variant="secondary" onClick={() => { setCreatingRole(true); setSelectedRole(blankRole()) }}><Plus size={15} />Role mới</Button> : null}
      </Card>
      {selectedRole ? <Card>
        <div className="card-header"><div><h2>{creatingRole ? 'Tạo role' : selectedRole.name}</h2><p className="muted role-subtitle">{selectedRole.user_count} user · {selectedRole.permissions.length}/{permissions.data?.permissions.length} permissions</p></div><div className="button-row">
          {!creatingRole && !selectedRole.is_system && canWriteRoles ? <Button size="sm" variant="danger" disabled={selectedRole.user_count > 0} onClick={() => confirm('Xóa role này?') && deleteRole.mutate()}><Trash2 size={14} />Xóa</Button> : null}
          {canWriteRoles && selectedRole.slug !== 'admin' ? <Button size="sm" disabled={saveRole.isPending} onClick={() => saveRole.mutate()}><Save size={14} />Lưu role</Button> : null}
        </div></div>
        {selectedRole.slug === 'admin' ? <div className="alert alert-info">Administrator là role hệ thống bất biến và luôn có toàn bộ permission để tránh khóa quản trị.</div> : null}
        <div className="form-grid">
          <Field label="Tên role"><Input disabled={!canWriteRoles || selectedRole.slug === 'admin'} value={selectedRole.name} onChange={(e) => setSelectedRole({ ...selectedRole, name: e.target.value })} /></Field>
          <Field label="Slug" hint="Không thể đổi sau khi tạo."><Input disabled={!creatingRole || !canWriteRoles} value={selectedRole.slug} onChange={(e) => setSelectedRole({ ...selectedRole, slug: e.target.value })} /></Field>
          <Field className="span-2" label="Mô tả"><Textarea disabled={!canWriteRoles || selectedRole.slug === 'admin'} rows={2} value={selectedRole.description} onChange={(e) => setSelectedRole({ ...selectedRole, description: e.target.value })} /></Field>
        </div>
        <div className="permission-matrix">{Object.entries(grouped).map(([group, items]) => <PermissionGroup key={group} group={group} items={items} selected={selectedRole.permissions} disabled={!canWriteRoles || selectedRole.slug === 'admin'} onChange={(next) => setSelectedRole({ ...selectedRole, permissions: next })} />)}</div>
      </Card> : <Card><p className="muted">Chọn một role để xem permission matrix.</p></Card>}
    </div>}
  </>
}

function RoleSelect({ roles, value, onChange, disabled }: { roles: PlatformRoleDefinition[]; value: string; onChange: (value: string) => void; disabled?: boolean }) {
  return <Select disabled={disabled} value={value} onChange={(e) => onChange(e.target.value)}>{roles.map((role) => <option key={role.slug} value={role.slug}>{role.name} ({role.permissions.length})</option>)}</Select>
}

function PermissionGroup({ group, items, selected, disabled, onChange }: { group: string; items: RBACPermission[]; selected: string[]; disabled: boolean; onChange: (value: string[]) => void }) {
  const all = items.every((item) => selected.includes(item.value))
  const toggleAll = () => onChange(all ? selected.filter((value) => !items.some((item) => item.value === value)) : [...new Set([...selected, ...items.map((item) => item.value)])])
  return <section className="permission-group"><div><div><strong>{group}</strong><small>{items.filter((item) => selected.includes(item.value)).length}/{items.length} đã chọn</small></div><label><input type="checkbox" disabled={disabled} checked={all} onChange={toggleAll} /> Tất cả</label></div><div>{items.map((permission) => <label key={permission.value} className={selected.includes(permission.value) ? 'selected' : ''}><input type="checkbox" disabled={disabled} checked={selected.includes(permission.value)} onChange={(e) => onChange(e.target.checked ? [...selected, permission.value] : selected.filter((item) => item !== permission.value))} /><span><strong>{permission.action}</strong><small>{permission.value}</small></span></label>)}</div></section>
}

function groupPermissions(items: RBACPermission[]) {
  return items.reduce<Record<string, RBACPermission[]>>((result, item) => {
    ;(result[item.group] ??= []).push(item)
    return result
  }, {})
}

function errorText(error: unknown) {
  return error instanceof ApiError ? `${error.code}: ${error.message}` : error instanceof Error ? error.message : 'Có lỗi xảy ra.'
}
