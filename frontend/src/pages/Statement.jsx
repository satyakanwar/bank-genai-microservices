import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Download, Search } from 'lucide-react'
import api, { errorMessage } from '../api/client'
import { useApi } from '../utils/useApi'
import { categoryLabel, daysAgoISO, formatDateTime, formatINR, groupAccount, todayISO } from '../utils/format'
import { EmptyState, ErrorAlert, PageHeader, Spinner, StatCard, Table } from '../components/ui'

export default function Statement() {
  const [params] = useSearchParams()
  const { data: accounts, loading: accLoading } = useApi('/accounts', { initial: [] })
  const [filter, setFilter] = useState({ account: params.get('account') || '', from: daysAgoISO(30), to: todayISO() })
  const [stmt, setStmt] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const load = async (f = filter) => {
    if (!f.account) return
    if (f.from && f.to && f.from > f.to) return setError("'From' date must be on or before 'To' date")
    setLoading(true)
    setError('')
    try {
      const qs = new URLSearchParams({ ...(f.from && { from: f.from }), ...(f.to && { to: f.to }) })
      setStmt((await api.get(`/accounts/${f.account}/statement?${qs}`)).data)
    } catch (err) {
      setError(errorMessage(err))
      setStmt(null)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (accounts.length && !filter.account) {
      const f = { ...filter, account: String(accounts[0].id) }
      setFilter(f)
      load(f)
    } else if (filter.account && !stmt) load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accounts])

  const exportCsv = () => {
    const header = 'Date,Type,Counterparty,Description,Debit,Credit,Balance\n'
    const lines = stmt.entries.map((e) => [e.created_at, categoryLabel[e.category], e.counterparty_account_number || '', `"${(e.description || '').replace(/"/g, '""')}"`,
      e.entry_type === 'DEBIT' ? e.amount : '', e.entry_type === 'CREDIT' ? e.amount : '', e.balance_after].join(','))
    const url = URL.createObjectURL(new Blob([header + lines.join('\n')], { type: 'text/csv' }))
    Object.assign(document.createElement('a'), { href: url, download: `statement-${stmt.account_number}.csv` }).click()
    URL.revokeObjectURL(url)
  }

  if (accLoading) return <Spinner />
  if (!accounts.length) return <div className="card"><EmptyState title="No accounts" /></div>
  return (
    <div>
      <PageHeader title="Account statement" subtitle="Newest first, with the running balance after each transaction."
        action={stmt?.entries?.length ? <button onClick={exportCsv} className="btn-outline"><Download className="h-4 w-4" /> Export CSV</button> : null} />
      <form className="card mb-4 grid gap-3 p-4 sm:grid-cols-4" onSubmit={(e) => { e.preventDefault(); load() }}>
        <select className="input" value={filter.account} onChange={(e) => setFilter({ ...filter, account: e.target.value })}>
          {accounts.map((a) => <option key={a.id} value={a.id}>{a.account_type} · {groupAccount(a.account_number)}</option>)}
        </select>
        <input type="date" className="input" value={filter.from} onChange={(e) => setFilter({ ...filter, from: e.target.value })} />
        <input type="date" className="input" value={filter.to} onChange={(e) => setFilter({ ...filter, to: e.target.value })} />
        <button className="btn-primary"><Search className="h-4 w-4" /> Show statement</button>
      </form>
      <ErrorAlert message={error} />
      {loading ? <Spinner /> : stmt && (
        <>
          <div className="mb-4 grid gap-4 sm:grid-cols-4">
            <StatCard label="Opening balance" value={formatINR(stmt.opening_balance)} />
            <StatCard label="Total credits" value={formatINR(stmt.total_credits)} tone="teal" />
            <StatCard label="Total debits" value={formatINR(stmt.total_debits)} tone="rose" />
            <StatCard label="Closing balance" value={formatINR(stmt.closing_balance)} tone="blue" />
          </div>
          <div className="card">
            <Table rows={stmt.entries} empty="No transactions in this period" columns={[
              { key: 'created_at', label: 'Date', render: (r) => formatDateTime(r.created_at) },
              { key: 'category', label: 'Details', render: (r) => <>{categoryLabel[r.category]}{r.counterparty_account_number && <span className="text-slate-400"> · {groupAccount(r.counterparty_account_number)}</span>}{r.description && <p className="text-xs text-slate-400">{r.description}</p>}</> },
              { key: 'debit', label: 'Debit', className: 'text-right', render: (r) => r.entry_type === 'DEBIT' ? <span className="text-rose-700">{formatINR(r.amount)}</span> : '' },
              { key: 'credit', label: 'Credit', className: 'text-right', render: (r) => r.entry_type === 'CREDIT' ? <span className="text-emerald-700">{formatINR(r.amount)}</span> : '' },
              { key: 'balance_after', label: 'Running balance', className: 'text-right font-semibold', render: (r) => formatINR(r.balance_after) },
            ]} />
          </div>
        </>
      )}
    </div>
  )
}
