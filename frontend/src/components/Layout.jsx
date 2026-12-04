import { useEffect, useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import {
  ArrowDownToLine, ArrowLeftRight, ArrowUpFromLine, Bell, Bot, Database, FileText, Gauge, LayoutDashboard,
  LogOut, Menu, PlusCircle, Receipt, ScrollText, ShieldAlert, User, Users, Wallet, X, Coins,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import api from '../api/client'

const CUSTOMER_NAV = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/accounts', label: 'My accounts', icon: Wallet },
  { to: '/accounts/open', label: 'Open account', icon: PlusCircle },
  { to: '/deposit', label: 'Deposit', icon: ArrowDownToLine },
  { to: '/withdraw', label: 'Withdraw', icon: ArrowUpFromLine },
  { to: '/transfer', label: 'Transfer', icon: ArrowLeftRight },
  { to: '/transactions', label: 'Transactions', icon: Receipt },
  { to: '/statement', label: 'Statement', icon: ScrollText },
  { to: '/notifications', label: 'Notifications', icon: Bell, badge: true },
  { to: '/assistant', label: 'AI Assistant', icon: Bot },
  { to: '/profile', label: 'My profile', icon: User },
]
const ADMIN_NAV = [
  { to: '/admin', label: 'Admin dashboard', icon: Gauge, end: true },
  { to: '/admin/customers', label: 'Customers', icon: Users },
  { to: '/admin/documents', label: 'Policy documents', icon: FileText },
  { to: '/admin/vectors', label: 'Vector index', icon: Database },
  { to: '/admin/audit', label: 'AI audit logs', icon: ScrollText },
  { to: '/admin/usage', label: 'Token usage', icon: Coins },
  { to: '/admin/guardrails', label: 'Guardrail events', icon: ShieldAlert },
  { to: '/assistant', label: 'AI Assistant', icon: Bot },
]

export default function Layout() {
  const { user, logout, isAdmin } = useAuth()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [unread, setUnread] = useState(0)
  const nav = isAdmin ? ADMIN_NAV : CUSTOMER_NAV

  useEffect(() => {
    if (isAdmin) return
    const load = () => api.get('/notifications/unread-count').then((r) => setUnread(r.data.unread)).catch(() => {})
    load()
    const t = setInterval(load, 15000)
    return () => clearInterval(t)
  }, [isAdmin])

  const doLogout = async () => { await logout(); navigate('/login') }

  const sidebar = (
    <nav className="flex h-full flex-col bg-navy-800 text-navy-100">
      <div className="flex items-center gap-3 px-5 py-5">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-teal-500 font-bold text-navy-900">A</div>
        <div>
          <p className="font-bold text-white">Aria Bank</p>
          <p className="text-xs text-navy-100/70">{isAdmin ? 'Admin console' : 'Digital banking'}</p>
        </div>
      </div>
      <div className="flex-1 space-y-1 overflow-y-auto px-3">
        {nav.map(({ to, label, icon: Icon, badge, end }) => (
          <NavLink key={to} to={to} end={end ?? to === '/accounts'} onClick={() => setOpen(false)}
            className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition ${isActive ? 'bg-white/10 font-semibold text-white' : 'hover:bg-white/5 hover:text-white'}`}>
            <Icon className="h-4 w-4" /> <span className="flex-1">{label}</span>
            {badge && unread > 0 && <span className="rounded-full bg-teal-500 px-2 text-xs font-bold text-navy-900">{unread}</span>}
          </NavLink>
        ))}
      </div>
      <div className="border-t border-white/10 p-4">
        <p className="truncate text-sm font-medium text-white">{user?.name || user?.email}</p>
        <p className="truncate text-xs text-navy-100/60">{user?.email} · {user?.role}</p>
        <button onClick={doLogout} className="mt-3 flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm hover:bg-white/5">
          <LogOut className="h-4 w-4" /> Sign out
        </button>
      </div>
    </nav>
  )

  return (
    <div className="flex min-h-screen">
      <aside className="hidden w-64 shrink-0 lg:block"><div className="fixed inset-y-0 w-64">{sidebar}</div></aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/40" onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-64">{sidebar}</div>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-200 bg-white/90 px-4 py-3 backdrop-blur lg:hidden">
          <button onClick={() => setOpen(true)} aria-label="Open menu"><Menu className="h-6 w-6 text-navy-800" /></button>
          <span className="font-bold text-navy-800">Aria Bank</span>
          {open ? <X className="h-6 w-6" /> : <span className="w-6" />}
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6 lg:p-8"><Outlet /></main>
      </div>
    </div>
  )
}
