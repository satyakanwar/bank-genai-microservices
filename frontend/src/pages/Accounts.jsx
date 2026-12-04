import { Link } from 'react-router-dom'
import { Copy, Landmark, PiggyBank, PlusCircle, ScrollText } from 'lucide-react'
import toast from 'react-hot-toast'
import { useApi } from '../utils/useApi'
import { formatDate, formatINR, groupAccount } from '../utils/format'
import { Badge, EmptyState, ErrorAlert, PageHeader, Spinner } from '../components/ui'

export default function Accounts() {
  const { data: accounts, loading, error, reload } = useApi('/accounts', { initial: [] })
  if (loading) return <Spinner />
  return (
    <div>
      <PageHeader title="My accounts" subtitle="All your savings and current accounts."
        action={<Link to="/accounts/open" className="btn-teal"><PlusCircle className="h-4 w-4" /> Open account</Link>} />
      <ErrorAlert message={error} onRetry={reload} />
      {!accounts.length && !error ? <div className="card"><EmptyState title="No accounts yet" hint="Open your first account to get started." /></div> : (
        <div className="grid gap-4 md:grid-cols-2">
          {accounts.map((a) => (
            <div key={a.id} className="card overflow-hidden">
              <div className={`p-5 text-white ${a.account_type === 'SAVINGS' ? 'bg-gradient-to-br from-navy-800 to-teal-700' : 'bg-gradient-to-br from-navy-800 to-brand-600'}`}>
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-2 text-sm font-medium opacity-90">
                    {a.account_type === 'SAVINGS' ? <PiggyBank className="h-4 w-4" /> : <Landmark className="h-4 w-4" />}
                    {a.account_type === 'SAVINGS' ? 'Savings account' : 'Current account'}
                  </span>
                  <Badge color="green">{a.status}</Badge>
                </div>
                <p className="mt-6 text-3xl font-bold">{formatINR(a.balance)}</p>
                <p className="mt-1 text-xs opacity-75">Available balance</p>
              </div>
              <div className="flex items-center justify-between p-4 text-sm">
                <div>
                  <p className="font-mono text-slate-700">{groupAccount(a.account_number)}</p>
                  <p className="text-xs text-slate-400">Opened {formatDate(a.created_at)} · ID {a.id}</p>
                </div>
                <div className="flex gap-2">
                  <button className="btn-outline px-2" title="Copy account number"
                    onClick={() => { navigator.clipboard.writeText(a.account_number); toast.success('Account number copied') }}><Copy className="h-4 w-4" /></button>
                  <Link to={`/statement?account=${a.id}`} className="btn-outline px-3"><ScrollText className="h-4 w-4" /> Statement</Link>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
