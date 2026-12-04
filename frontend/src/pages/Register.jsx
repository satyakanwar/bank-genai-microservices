import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import { Loader2 } from 'lucide-react'
import api, { errorMessage } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { ErrorAlert, Field } from '../components/ui'
import { AuthShell } from './Login'

export default function Register() {
  const navigate = useNavigate()
  const { login } = useAuth()
  const [form, setForm] = useState({ full_name: '', email: '', password: '', confirm: '' })
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const validate = () => {
    const e = {}
    if (form.full_name.trim().length < 2) e.full_name = 'Enter your full name'
    if (!/^\S+@\S+\.\S+$/.test(form.email)) e.email = 'Enter a valid email'
    if (form.password.length < 8 || !/[A-Za-z]/.test(form.password) || !/\d/.test(form.password))
      e.password = 'At least 8 characters with a letter and a digit'
    if (form.password !== form.confirm) e.confirm = 'Passwords do not match'
    setErrors(e)
    return !Object.keys(e).length
  }

  const submit = async (ev) => {
    ev.preventDefault()
    if (!validate()) return
    setBusy(true)
    setError('')
    try {
      await api.post('/auth/register', { full_name: form.full_name.trim(), email: form.email.trim(), password: form.password })
      await login(form.email.trim(), form.password)
      toast.success('Account created. Complete your profile to open a bank account.')
      navigate('/profile')
    } catch (err) {
      setError(errorMessage(err, 'Registration failed'))
    } finally {
      setBusy(false)
    }
  }

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })
  return (
    <AuthShell title="Create your account" subtitle="It takes less than a minute.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        <ErrorAlert message={error} />
        <Field label="Full name" error={errors.full_name}><input className="input" value={form.full_name} onChange={set('full_name')} /></Field>
        <Field label="Email" error={errors.email}><input type="email" className="input" value={form.email} onChange={set('email')} /></Field>
        <Field label="Password" error={errors.password} hint="At least 8 characters, including a letter and a digit">
          <input type="password" className="input" value={form.password} onChange={set('password')} autoComplete="new-password" />
        </Field>
        <Field label="Confirm password" error={errors.confirm}><input type="password" className="input" value={form.confirm} onChange={set('confirm')} /></Field>
        <button disabled={busy} className="btn-primary w-full">{busy && <Loader2 className="h-4 w-4 animate-spin" />} Create account</button>
      </form>
      <p className="mt-6 text-sm text-slate-500">Already registered? <Link to="/login" className="text-brand-600 hover:underline">Sign in</Link></p>
    </AuthShell>
  )
}
