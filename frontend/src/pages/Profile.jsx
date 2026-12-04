import { useEffect, useState } from 'react'
import toast from 'react-hot-toast'
import { Loader2 } from 'lucide-react'
import api, { errorMessage } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { Badge, ErrorAlert, Field, PageHeader, Spinner, statusColor } from '../components/ui'
import { formatDate } from '../utils/format'

const EMPTY = { full_name: '', email: '', phone: '', date_of_birth: '', address_line: '', city: '', postal_code: '' }

export default function Profile() {
  const { user } = useAuth()
  const [profile, setProfile] = useState(null)
  const [form, setForm] = useState(EMPTY)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [errors, setErrors] = useState({})

  useEffect(() => {
    api.get('/customers/me')
      .then((r) => { setProfile(r.data); setForm({ ...EMPTY, ...r.data }) })
      .catch((err) => {
        if (err.response?.status === 404) setForm({ ...EMPTY, full_name: user?.name || '', email: user?.email || '' })
        else setError(errorMessage(err))
      })
      .finally(() => setLoading(false))
  }, [user])

  const validate = () => {
    const e = {}
    if (!/^(\+91)?[6-9]\d{9}$/.test(form.phone.replace(/[\s-]/g, ''))) e.phone = 'Valid 10-digit Indian mobile number'
    if (!/^\d{6}$/.test(form.postal_code)) e.postal_code = '6-digit PIN code'
    if (!profile && !form.date_of_birth) e.date_of_birth = 'Required'
    if (form.address_line.trim().length < 3) e.address_line = 'Required'
    if (form.city.trim().length < 2) e.city = 'Required'
    setErrors(e)
    return !Object.keys(e).length
  }

  const save = async (ev) => {
    ev.preventDefault()
    if (!validate()) return
    setBusy(true)
    setError('')
    try {
      const r = profile
        ? await api.put('/customers/me', { phone: form.phone, address_line: form.address_line, city: form.city, postal_code: form.postal_code })
        : await api.post('/customers', form)
      setProfile(r.data)
      toast.success(profile ? 'Profile updated' : 'Profile created — you can now open an account')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <Spinner />
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })
  return (
    <div className="max-w-3xl">
      <PageHeader title="My profile" subtitle={profile ? 'Keep your contact details up to date.' : 'Create your customer profile to start banking with us.'}
        action={profile && <div className="text-sm">KYC status: <Badge color={statusColor(profile.kyc_status)}>{profile.kyc_status}</Badge></div>} />
      <form onSubmit={save} className="card space-y-4 p-6" noValidate>
        <ErrorAlert message={error} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Full name"><input className="input" value={form.full_name} onChange={set('full_name')} disabled={!!profile} /></Field>
          <Field label="Email"><input className="input" value={form.email} onChange={set('email')} disabled={!!profile} /></Field>
          <Field label="Mobile number" error={errors.phone}><input className="input" value={form.phone} onChange={set('phone')} placeholder="98765 43210" /></Field>
          <Field label="Date of birth" error={errors.date_of_birth} hint={profile ? formatDate(profile.date_of_birth) : 'You must be 18 or older'}>
            <input type="date" className="input" value={form.date_of_birth} onChange={set('date_of_birth')} disabled={!!profile} />
          </Field>
          <div className="sm:col-span-2"><Field label="Address" error={errors.address_line}><input className="input" value={form.address_line} onChange={set('address_line')} /></Field></div>
          <Field label="City" error={errors.city}><input className="input" value={form.city} onChange={set('city')} /></Field>
          <Field label="PIN code" error={errors.postal_code}><input className="input" value={form.postal_code} onChange={set('postal_code')} maxLength={6} /></Field>
        </div>
        <div className="flex justify-end"><button disabled={busy} className="btn-primary">{busy && <Loader2 className="h-4 w-4 animate-spin" />}{profile ? 'Save changes' : 'Create profile'}</button></div>
      </form>
    </div>
  )
}
