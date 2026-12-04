import { useEffect, useState } from 'react'
import toast from 'react-hot-toast'
import { ArrowRight, CheckCircle2, Loader2, ShieldCheck } from 'lucide-react'
import api, { errorMessage, newRequestId } from '../api/client'
import { useApi } from '../utils/useApi'
import { formatINR, groupAccount } from '../utils/format'
import { EmptyState, ErrorAlert, Field, PageHeader, Spinner } from '../components/ui'

export default function Transfer() {
  const { data: accounts, loading, reload } = useApi('/accounts', { initial: [] })
  const [form, setForm] = useState({ source_account_id: '', dest_account_number: '', amount: '', description: '' })
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [step, setStep] = useState('form') // form -> confirm -> done
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  // One requestId per transfer attempt: retries/double-clicks reuse it, so the server never double-debits.
  const [requestId, setRequestId] = useState(newRequestId)

  useEffect(() => { if (accounts.length && !form.source_account_id) setForm((f) => ({ ...f, source_account_id: String(accounts[0].id) })) }, [accounts, form.source_account_id])
  const src = accounts.find((a) => String(a.id) === form.source_account_id)

  const validate = () => {
    const e = {}
    const dest = form.dest_account_number.replace(/\s/g, '')
    if (!/^\d{12}$/.test(dest)) e.dest = 'Enter the 12-digit destination account number'
    else if (src && dest === src.account_number) e.dest = 'Choose a different destination account'
    if (!/^\d+(\.\d{1,2})?$/.test(form.amount) || Number(form.amount) <= 0) e.amount = 'Enter a positive amount'
    else if (src && Number(form.amount) > Number(src.balance)) e.amount = `Exceeds available balance ${formatINR(src.balance)}`
    setErrors(e)
    return !Object.keys(e).length
  }

  const confirm = async () => {
    setBusy(true)
    setError('')
    try {
      const { data } = await api.post('/transactions/transfer', {
        requestId, source_account_id: Number(form.source_account_id), amount: form.amount,
        dest_account_number: form.dest_account_number.replace(/\s/g, ''), description: form.description || undefined })
      setResult(data)
      setStep('done')
      toast.success('Transfer completed')
      reload()
    } catch (err) {
      setError(errorMessage(err))
      if (err.response && err.response.status < 500) setStep('form')
    } finally {
      setBusy(false)
    }
  }

  const reset = () => { setStep('form'); setResult(null); setRequestId(newRequestId()); setForm((f) => ({ ...f, dest_account_number: '', amount: '', description: '' })) }

  if (loading) return <Spinner />
  if (!accounts.length) return <div className="card"><EmptyState title="No accounts" hint="Open an account before making transfers." /></div>
  return (
    <div className="max-w-2xl">
      <PageHeader title="Transfer money" subtitle="Send money to any account at Aria Bank." />
      <div className="card space-y-4 p-6">
        <ErrorAlert message={error} />
        {step === 'form' && (
          <form onSubmit={(e) => { e.preventDefault(); if (validate()) setStep('confirm') }} className="space-y-4" noValidate>
            <Field label="From account">
              <select className="input" value={form.source_account_id} onChange={(e) => setForm({ ...form, source_account_id: e.target.value })}>
                {accounts.map((a) => <option key={a.id} value={a.id}>{a.account_type} · {groupAccount(a.account_number)} · {formatINR(a.balance)}</option>)}
              </select>
            </Field>
            <Field label="To account number" error={errors.dest}><input className="input font-mono" placeholder="1000 0000 0000" value={form.dest_account_number} onChange={(e) => setForm({ ...form, dest_account_number: e.target.value })} /></Field>
            <Field label="Amount (INR)" error={errors.amount}><input className="input" inputMode="decimal" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} /></Field>
            <Field label="Note (optional)"><input className="input" maxLength={140} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
            <button className="btn-primary w-full">Review transfer <ArrowRight className="h-4 w-4" /></button>
          </form>
        )}
        {step === 'confirm' && (
          <div className="space-y-4">
            <div className="rounded-lg bg-slate-50 p-4 text-sm">
              <div className="flex justify-between py-1"><span className="text-slate-500">From</span><span className="font-mono">{groupAccount(src?.account_number)}</span></div>
              <div className="flex justify-between py-1"><span className="text-slate-500">To</span><span className="font-mono">{groupAccount(form.dest_account_number.replace(/\s/g, ''))}</span></div>
              <div className="flex justify-between py-1"><span className="text-slate-500">Amount</span><span className="text-lg font-bold text-navy-800">{formatINR(form.amount)}</span></div>
              {form.description && <div className="flex justify-between py-1"><span className="text-slate-500">Note</span><span>{form.description}</span></div>}
            </div>
            <p className="flex items-center gap-2 text-xs text-slate-500"><ShieldCheck className="h-4 w-4 text-teal-600" /> Protected against duplicate submission (request ID {requestId.slice(-8)}).</p>
            <div className="flex gap-3">
              <button className="btn-outline flex-1" onClick={() => setStep('form')} disabled={busy}>Back</button>
              <button className="btn-teal flex-1" onClick={confirm} disabled={busy}>{busy && <Loader2 className="h-4 w-4 animate-spin" />} Confirm transfer</button>
            </div>
          </div>
        )}
        {step === 'done' && result && (
          <div className="space-y-4 text-center">
            <CheckCircle2 className="mx-auto h-12 w-12 text-emerald-600" />
            <p className="text-lg font-semibold text-navy-800">{formatINR(result.amount)} sent</p>
            <p className="text-sm text-slate-500">Transaction #{result.id} · New balance {formatINR(result.source_balance_after)}</p>
            <button className="btn-outline" onClick={reset}>Make another transfer</button>
          </div>
        )}
      </div>
    </div>
  )
}
