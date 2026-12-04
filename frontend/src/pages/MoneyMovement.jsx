import { useEffect, useState } from 'react'
import toast from 'react-hot-toast'
import { CheckCircle2, Loader2 } from 'lucide-react'
import api, { errorMessage, newRequestId } from '../api/client'
import { useApi } from '../utils/useApi'
import { formatINR, groupAccount } from '../utils/format'
import { EmptyState, ErrorAlert, Field, PageHeader, Spinner } from '../components/ui'

const AMOUNT_RE = /^\d+(\.\d{1,2})?$/

/** Deposit and Withdraw share one form; requestId makes a double-click safe (idempotent). */
export default function MoneyMovement({ kind }) {
  const isDeposit = kind === 'deposit'
  const { data: accounts, loading, reload } = useApi('/accounts', { initial: [] })
  const [form, setForm] = useState({ account_id: '', amount: '', description: '' })
  const [requestId, setRequestId] = useState(newRequestId)
  const [error, setError] = useState('')
  const [fieldErr, setFieldErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)

  useEffect(() => { if (accounts.length && !form.account_id) setForm((f) => ({ ...f, account_id: String(accounts[0].id) })) }, [accounts, form.account_id])
  useEffect(() => { setResult(null); setError(''); setForm({ account_id: '', amount: '', description: '' }) }, [kind])

  const selected = accounts.find((a) => String(a.id) === form.account_id)
  const submit = async (e) => {
    e.preventDefault()
    setError('')
    if (!AMOUNT_RE.test(form.amount) || Number(form.amount) <= 0) return setFieldErr('Enter a positive amount with up to 2 decimals')
    if (!isDeposit && selected && Number(form.amount) > Number(selected.balance)) return setFieldErr(`Amount exceeds available balance ${formatINR(selected.balance)}`)
    setFieldErr('')
    setBusy(true)
    try {
      const { data } = await api.post(`/transactions/${kind}`, {
        account_id: Number(form.account_id), amount: form.amount, description: form.description || undefined, requestId })
      setResult(data)
      toast.success(`${isDeposit ? 'Deposit' : 'Withdrawal'} of ${formatINR(data.amount)} successful`)
      setRequestId(newRequestId())
      setForm((f) => ({ ...f, amount: '', description: '' }))
      reload()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <Spinner />
  return (
    <div className="max-w-2xl">
      <PageHeader title={isDeposit ? 'Deposit money' : 'Withdraw money'} subtitle={isDeposit ? 'Add funds to one of your accounts.' : 'Withdrawals cannot exceed your available balance.'} />
      {!accounts.length ? <div className="card"><EmptyState title="No accounts" hint="Open an account first." /></div> : (
        <form onSubmit={submit} className="card space-y-4 p-6">
          <ErrorAlert message={error} />
          <Field label="Account">
            <select className="input" value={form.account_id} onChange={(e) => setForm({ ...form, account_id: e.target.value })}>
              {accounts.map((a) => <option key={a.id} value={a.id}>{a.account_type} · {groupAccount(a.account_number)} · {formatINR(a.balance)}</option>)}
            </select>
          </Field>
          <Field label="Amount (INR)" error={fieldErr}>
            <input className="input" inputMode="decimal" placeholder="0.00" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} />
          </Field>
          <Field label="Description (optional)"><input className="input" maxLength={140} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
          <button disabled={busy} className={isDeposit ? 'btn-teal w-full' : 'btn-primary w-full'}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}{isDeposit ? 'Deposit' : 'Withdraw'}</button>
          {result && (
            <div className="flex items-start gap-3 rounded-lg bg-emerald-50 p-4 text-sm text-emerald-800">
              <CheckCircle2 className="mt-0.5 h-5 w-5" />
              <div>Transaction #{result.id} completed. New balance: <b>{formatINR(isDeposit ? result.dest_balance_after : result.source_balance_after)}</b>
                <p className="text-xs opacity-75">Request ID: {result.request_id}</p></div>
            </div>
          )}
        </form>
      )}
    </div>
  )
}
