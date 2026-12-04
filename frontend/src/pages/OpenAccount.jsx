import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import { CheckCircle2, Landmark, Loader2, PiggyBank } from 'lucide-react'
import api, { errorMessage } from '../api/client'
import { ErrorAlert, PageHeader } from '../components/ui'

const TYPES = [
  { value: 'SAVINGS', title: 'Savings account', icon: PiggyBank, text: 'Earn interest on your balance. Ideal for personal savings.' },
  { value: 'CURRENT', title: 'Current account', icon: Landmark, text: 'For frequent transactions and business payments.' },
]

export default function OpenAccount() {
  const navigate = useNavigate()
  const [type, setType] = useState('SAVINGS')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const open = async () => {
    setBusy(true)
    setError('')
    try {
      const { data } = await api.post('/accounts', { account_type: type })
      toast.success(`Account ${data.account_number} opened`)
      navigate('/accounts')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="max-w-3xl">
      <PageHeader title="Open a new account" subtitle="New accounts start with a zero balance." />
      <div className="card space-y-5 p-6">
        {error && <ErrorAlert message={<>{error} {error.includes('profile') && <Link className="font-semibold underline" to="/profile">Create profile</Link>}</>} />}
        <div className="grid gap-4 sm:grid-cols-2">
          {TYPES.map(({ value, title, icon: Icon, text }) => (
            <button key={value} type="button" onClick={() => setType(value)}
              className={`relative rounded-xl border-2 p-5 text-left transition ${type === value ? 'border-teal-500 bg-teal-50/40' : 'border-slate-200 hover:border-slate-300'}`}>
              {type === value && <CheckCircle2 className="absolute right-3 top-3 h-5 w-5 text-teal-600" />}
              <Icon className="h-6 w-6 text-navy-700" />
              <p className="mt-3 font-semibold text-navy-800">{title}</p>
              <p className="mt-1 text-sm text-slate-500">{text}</p>
            </button>
          ))}
        </div>
        <div className="flex justify-end"><button onClick={open} disabled={busy} className="btn-primary">{busy && <Loader2 className="h-4 w-4 animate-spin" />} Open {type.toLowerCase()} account</button></div>
      </div>
    </div>
  )
}
