import {
  Activity,
  Bot,
  BrainCircuit,
  Boxes,
  Cable,
  ChevronLeft,
  ChevronRight,
  FileClock,
  Gauge,
  LogOut,
  MessageSquareText,
  Network,
  Settings,
  Users,
  Wrench,
} from 'lucide-react'
import { NavLink, Outlet } from 'react-router-dom'
import { useState } from 'react'
import clsx from 'clsx'
import { api } from '@/lib/api'
import { useAuthStore } from '@/store/auth'

const navigation = [
  { to: '/', label: 'Tổng quan', icon: Gauge, end: true, permission: 'platform:read' },
  { to: '/agents', label: 'Agents', icon: Bot, permission: 'agents:read' },
  { to: '/llm-providers', label: 'LLM Providers', icon: BrainCircuit, permission: 'models:read' },
  { to: '/tools', label: 'Tools', icon: Wrench, permission: 'tools:read' },
  { to: '/mcp', label: 'MCP Servers', icon: Cable, permission: 'mcp:read' },
  { to: '/a2a', label: 'A2A Remotes', icon: Network, permission: 'a2a:read' },
  { to: '/playground', label: 'Playground', icon: MessageSquareText, permission: 'playground:use' },
  { to: '/audit', label: 'Audit', icon: FileClock, permission: 'audit:read' },
  { to: '/users', label: 'Users & RBAC', icon: Users, permission: 'users:read' },
  { to: '/protocols', label: 'Protocols', icon: Boxes, permission: 'platform:read' },
  { to: '/settings', label: 'Capabilities', icon: Settings, permission: 'platform:read' },
]

export function AppShell() {
  const [collapsed, setCollapsed] = useState(false)
  const clearSession = useAuthStore((state) => state.clearSession)
  const user = useAuthStore((state) => state.user)
  const hasPermission = useAuthStore((state) => state.hasPermission)

  const logout = async () => {
    try { await api.logout() } finally { clearSession() }
  }

  return (
    <div className={clsx('app-shell', collapsed && 'sidebar-collapsed')}>
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Activity size={22} /></div>
          <div className="brand-copy"><strong>Agent Console</strong><span>Protocol Platform</span></div>
        </div>
        <nav>
          {navigation.filter((item) => hasPermission(item.permission)).map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => clsx('nav-link', isActive && 'active')}>
              <Icon size={19} />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-footer">
          <div className="sidebar-user"><strong>{user?.display_name}</strong><span>{user?.role}</span></div>
          <button className="nav-link" onClick={() => void logout()}><LogOut size={19} /><span>Đăng xuất</span></button>
          <button className="collapse-button" onClick={() => setCollapsed((value) => !value)}>
            {collapsed ? <ChevronRight size={18} /> : <ChevronLeft size={18} />}
          </button>
        </div>
      </aside>
      <main className="content"><Outlet /></main>
    </div>
  )
}
