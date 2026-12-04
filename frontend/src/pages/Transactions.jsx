import { useState } from 'react'
import { useApi } from '../utils/useApi'
import { categoryLabel, formatDateTime, formatINR, maskAccount } from '../utils/format'
import { Badge, ErrorAlert, PageHeader, Spinner, Table } from '../components/ui'

export default function Transactions() {
  const [filters, setFilters] = useState({ account_id: '', category: '' })
  const qs = new URLSearchParams({ limit: '200', ...(filters.account_id && { account_id: filters.account_id }), ...(filters.category && { category: filters.category }) })
  const { data, loading, error, reload } = useApi(['/accounts', `/transactions?${qs}`], { initial: [[], []] })
  const [accounts, rows] = data

  return (
    <div>
      <PageHeader title="Transaction history" subtitle="All your transactions, newest first." />
      <div className="card mb-4 flex flex-wrap gap-3 p-4">
        <select className="input max-w-xs" value={filters.account_id} onChange={(e) => setFilters({ ...filters, account_id: e.target.value })}>
          <option value="">All accounts</option>
          {accounts.map((a) => <option key={a.id} value={a.id}>{a.account_type} · {maskAccount(a.account_number)}</option>)}
        </select>
        <select className="input max-w-xs" value={filters.category} onChange={(e) => setFilters({ ...filters, category: e.target.value })}>
          <option value="">All types</option>
          {Object.entries(categoryLabel).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </div>
      <ErrorAlert message={error} onRetry={reload} />
      <div className="card">
        {loading ? <Spinner /> : (
          <Table rows={rows} empty="No transactions match your filters" columns={[
            { key: 'created_at', label: 'Date', render: (r) => formatDateTime(r.created_at) },
            { key: 'category', label: 'Type', render: (r) => <Badge color={r.entry_type === 'CREDIT' ? 'green' : 'blue'}>{categoryLabel[r.category]}</Badge> },
            { key: 'account_number', label: 'Account', render: (r) => maskAccount(r.account_number) },
            { key: 'counterparty', label: 'Counterparty', render: (r) => r.counterparty_account_number ? maskAccount(r.counterparty_account_number) : '—' },
            { key: 'description', label: 'Description', render: (r) => r.description || '—' },
            { key: 'amount', label: 'Amount', className: 'text-right', render: (r) => <span className={`font-semibold ${r.entry_type === 'CREDIT' ? 'text-emerald-700' : 'text-rose-700'}`}>{r.entry_type === 'CREDIT' ? '+' : '−'}{formatINR(r.amount)}</span> },
            { key: 'balance_after', label: 'Balance', className: 'text-right', render: (r) => formatINR(r.balance_after) },
          ]} />
        )}
      </div>
    </div>
  )
}
