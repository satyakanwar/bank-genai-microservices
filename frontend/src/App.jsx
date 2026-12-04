import { Navigate, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import { useAuth } from './context/AuthContext'
import Login from './pages/Login'
import Register from './pages/Register'
import Dashboard from './pages/Dashboard'
import Profile from './pages/Profile'
import Accounts from './pages/Accounts'
import OpenAccount from './pages/OpenAccount'
import MoneyMovement from './pages/MoneyMovement'
import Transfer from './pages/Transfer'
import Transactions from './pages/Transactions'
import Statement from './pages/Statement'
import Notifications from './pages/Notifications'
import Assistant from './pages/Assistant'
import AdminDashboard from './pages/admin/AdminDashboard'
import Customers from './pages/admin/Customers'
import Documents from './pages/admin/Documents'
import VectorStats from './pages/admin/VectorStats'
import AuditLogs from './pages/admin/AuditLogs'
import TokenUsage from './pages/admin/TokenUsage'
import Guardrails from './pages/admin/Guardrails'

function Protected({ role, children }) {
  const { user } = useAuth()
  if (!user) return <Navigate to={role === 'ADMIN' ? '/admin/login' : '/login'} replace />
  if (role && user.role !== role) return <Navigate to={user.role === 'ADMIN' ? '/admin' : '/dashboard'} replace />
  return children
}

export default function App() {
  const { user } = useAuth()
  const home = user ? (user.role === 'ADMIN' ? '/admin' : '/dashboard') : '/login'
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/admin/login" element={<Login admin />} />
      <Route path="/register" element={<Register />} />
      <Route element={<Protected><Layout /></Protected>}>
        <Route path="/assistant" element={<Assistant />} />
      </Route>
      <Route element={<Protected role="CUSTOMER"><Layout /></Protected>}>
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/profile" element={<Profile />} />
        <Route path="/accounts" element={<Accounts />} />
        <Route path="/accounts/open" element={<OpenAccount />} />
        <Route path="/deposit" element={<MoneyMovement kind="deposit" />} />
        <Route path="/withdraw" element={<MoneyMovement kind="withdraw" />} />
        <Route path="/transfer" element={<Transfer />} />
        <Route path="/transactions" element={<Transactions />} />
        <Route path="/statement" element={<Statement />} />
        <Route path="/notifications" element={<Notifications />} />
      </Route>
      <Route element={<Protected role="ADMIN"><Layout /></Protected>}>
        <Route path="/admin" element={<AdminDashboard />} />
        <Route path="/admin/customers" element={<Customers />} />
        <Route path="/admin/documents" element={<Documents />} />
        <Route path="/admin/vectors" element={<VectorStats />} />
        <Route path="/admin/audit" element={<AuditLogs />} />
        <Route path="/admin/usage" element={<TokenUsage />} />
        <Route path="/admin/guardrails" element={<Guardrails />} />
      </Route>
      <Route path="*" element={<Navigate to={home} replace />} />
    </Routes>
  )
}
