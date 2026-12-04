import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import { Loader2, ShieldCheck } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { errorMessage } from '../api/client'
import { ErrorAlert } from '../components/ui'

export function AuthShell({ title, subtitle, children, admin }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="hidden flex-col justify-between bg-navy-800 p-12 text-white lg:flex">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-teal-500 text-lg font-bold text-navy-900">A</div>
          <span className="text-xl font-bold">Aria Bank</span>
        </div>
        <div>
          <h2 className="text-3xl font-bold leading-tight">{admin ? 'Operations & AI governance console' : 'Banking that explains itself.'}</h2>
          <p className="mt-4 max-w-md text-navy-100/80">
            {admin ? 'Manage policy documents, monitor the AI assistant, review audit logs, token usage and guardrail events.'
              : 'Open accounts, move money securely, and ask our AI assistant about fees, policies and your own transactions — with sources.'}
          </p>
        </div>
        <p className="flex items-center gap-2 text-sm text-navy-100/60"><ShieldCheck className="h-4 w-4" /> Protected by JWT authentication and role-based access</p>
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-md">
          <h1 className="text-2xl font-bold text-navy-800">{title}</h1>
          <p className="mb-6 mt-1 text-sm text-slate-500">{subtitle}</p>
          {children}
        </div>
      </div>
    </div>
  )
}

export default function Login({ admin = false }) {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({ email: '', password: '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const u = await login(form.email.trim(), form.password)
      if (admin && u.role !== 'ADMIN') {
        toast.error('This login is for administrators. Redirecting to your dashboard.')
      }
      toast.success(`Welcome back${u.name ? `, ${u.name.split(' ')[0]}` : ''}!`)
      navigate(u.role === 'ADMIN' ? '/admin' : '/dashboard')
    } catch (err) {
      setError(errorMessage(err, 'Login failed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell admin={admin} title={admin ? 'Administrator sign in' : 'Sign in'} subtitle={admin ? 'Restricted to ADMIN users.' : 'Access your accounts securely.'}>
      <form onSubmit={submit} className="space-y-4">
        <ErrorAlert message={error} />
        <div>
          <label className="label" htmlFor="email">Email</label>
          <input id="email" type="email" required autoComplete="email" className="input" value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })} />
        </div>
        <div>
          <label className="label" htmlFor="password">Password</label>
          <input id="password" type="password" required autoComplete="current-password" className="input" value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </div>
        <button disabled={busy} className="btn-primary w-full">{busy && <Loader2 className="h-4 w-4 animate-spin" />} Sign in</button>
      </form>
      <div className="mt-6 flex justify-between text-sm">
        {admin ? <Link className="text-brand-600 hover:underline" to="/login">Customer sign in</Link>
          : <Link className="text-brand-600 hover:underline" to="/register">Create an account</Link>}
        {!admin && <Link className="text-slate-500 hover:underline" to="/admin/login">Admin sign in</Link>}
      </div>
    </AuthShell>
  )
}
