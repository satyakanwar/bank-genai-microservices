import { useState } from 'react'
import toast from 'react-hot-toast'
import api, { errorMessage } from '../../api/client'
import { useApi } from '../../utils/useApi'
import { formatDate, formatINR } from '../../utils/format'
import { Badge, ErrorAlert, PageHeader, Spinner, Table, statusColor } from '../../components/ui'

export default function Customers() {
  const [kyc, setKyc] = useState('')
  const { data, loading, error, reload } = useApi([`/customers?limit=500${kyc ? `&kyc_status=${kyc}` : ''}`, '/accounts/admin/all'], { initial: [[], []] })
  const [customers, accounts] = data
  const balances = accounts.reduce((m, a) => ({ ...m, [a.owner_user_id]: (m[a.owner_user_id] || 0) + Number(a.balance) }), {})
  const counts = accounts.reduce((m, a) => ({ ...m, [a.owner_user_id]: (m[a.owner_user_id] || 0) + 1 }), {})

  const setStatus = async (c, status) => {
    try { await api.patch(`/customers/${c.id}/kyc`, { kyc_status: status }); toast.success(`KYC set to ${status}`); reload() } catch (e) { toast.error(errorMessage(e)) }
  }

  return (
    <div>
      <PageHeader title="Customer overview" subtitle="Profiles, KYC status and account holdings."
        action={<select className="input w-48" value={kyc} onChange={(e) => setKyc(e.target.value)}><option value="">All KYC statuses</option><option>PENDING</option><option>VERIFIED</option><option>REJECTED</option></select>} />
      <ErrorAlert message={error} onRetry={reload} />
      <div className="card">{loading ? <Spinner /> : (
        <Table rows={customers} empty="No customers yet" columns={[
          { key: 'full_name', label: 'Name', render: (c) => <><p className="font-medium">{c.full_name}</p><p className="text-xs text-slate-400">{c.email}</p></> },
          { key: 'city', label: 'City' },
          { key: 'created_at', label: 'Joined', render: (c) => formatDate(c.created_at) },
          { key: 'accounts', label: 'Accounts', render: (c) => counts[c.user_id] || 0 },
          { key: 'balance', label: 'Total balance', className: 'text-right', render: (c) => formatINR(balances[c.user_id] || 0) },
          { key: 'kyc_status', label: 'KYC', render: (c) => <Badge color={statusColor(c.kyc_status)}>{c.kyc_status}</Badge> },
          { key: 'actions', label: '', render: (c) => (
            <select className="input py-1 text-xs" value="" onChange={(e) => e.target.value && setStatus(c, e.target.value)}>
              <option value="">Update KYC…</option><option>VERIFIED</option><option>REJECTED</option><option>PENDING</option>
            </select>) },
        ]} />)}
      </div>
    </div>
  )
}
