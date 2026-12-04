import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Activity, Bot, Coins, Database, FileText, ShieldAlert, Users } from 'lucide-react'
import { useApi } from '../../utils/useApi'
import { Badge, ErrorAlert, PageHeader, Spinner, StatCard, statusColor } from '../../components/ui'

export default function AdminDashboard() {
  const { data, loading, error, reload } = useApi(
    ['/customers/stats', '/documents', '/ai/admin/overview', '/ai/admin/vector-stats', '/transactions/admin/stats', '/health/services'],
    { initial: [{}, [], {}, {}, {}, {}] })
  if (loading) return <Spinner />
  const [cust, docs, ai, vec, txn, health] = data
  const statusData = Object.entries(ai.requests_by_status || {}).map(([k, v]) => ({ status: k, count: v }))
  const volume = (txn.breakdown || []).filter((b) => b.status === 'COMPLETED').reduce((s, b) => s + Number(b.volume), 0)

  return (
    <div className="space-y-6">
      <PageHeader title="Admin dashboard" subtitle="Platform, RAG index and AI governance at a glance." />
      <ErrorAlert message={error} onRetry={reload} />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={Users} label="Customers" value={cust.total ?? 0} hint={Object.entries(cust.by_kyc_status || {}).map(([k, v]) => `${k}: ${v}`).join(' · ')} />
        <StatCard icon={FileText} label="Policy documents" value={docs.length} hint={`${docs.filter((d) => d.ingestion_status === 'INGESTED').length} ingested`} tone="teal" />
        <StatCard icon={Database} label="Vectors in Qdrant" value={vec.points ?? 0} hint={vec.exists ? `${Object.keys(vec.documents || {}).length} documents indexed` : 'Collection not created yet'} tone="blue" />
        <StatCard icon={Coins} label="AI tokens used" value={(ai.total_tokens ?? 0).toLocaleString()} hint={`${ai.escalations ?? 0} escalations`} tone="amber" />
      </div>
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="card p-5 xl:col-span-2">
          <h2 className="mb-4 flex items-center gap-2 font-semibold text-navy-800"><Bot className="h-4 w-4" /> AI requests by outcome</h2>
          {statusData.length ? (
            <div className="h-64"><ResponsiveContainer width="100%" height="100%">
              <BarChart data={statusData}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="status" fontSize={11} /><YAxis allowDecimals={false} fontSize={12} /><Tooltip /><Bar dataKey="count" fill="#0d9488" radius={[4, 4, 0, 0]} /></BarChart>
            </ResponsiveContainer></div>
          ) : <p className="py-10 text-center text-sm text-slate-400">No AI requests yet.</p>}
        </div>
        <div className="card p-5">
          <h2 className="mb-3 flex items-center gap-2 font-semibold text-navy-800"><Activity className="h-4 w-4" /> Service health</h2>
          <ul className="space-y-2 text-sm">
            {Object.entries(health.services || {}).map(([k, v]) => <li key={k} className="flex justify-between"><span>{k}</span><Badge color={statusColor(v)}>{v}</Badge></li>)}
          </ul>
          <div className="mt-4 border-t border-slate-100 pt-3 text-sm">
            <p className="flex justify-between"><span>Azure OpenAI</span><Badge color={ai.azure_openai_configured ? 'green' : 'red'}>{ai.azure_openai_configured ? 'Configured' : 'Not configured'}</Badge></p>
            <p className="mt-2 flex justify-between"><span>Azure Blob Storage</span><Badge color={ai.blob_storage_configured ? 'green' : 'red'}>{ai.blob_storage_configured ? 'Configured' : 'Not configured'}</Badge></p>
            <p className="mt-2 flex justify-between"><span className="flex items-center gap-1"><ShieldAlert className="h-3 w-3" /> Guardrail events</span><b>{Object.values(ai.guardrail_events || {}).reduce((a, b) => a + b, 0)}</b></p>
            <p className="mt-2 flex justify-between"><span>Completed money volume</span><b>₹{volume.toLocaleString('en-IN')}</b></p>
          </div>
        </div>
      </div>
    </div>
  )
}
