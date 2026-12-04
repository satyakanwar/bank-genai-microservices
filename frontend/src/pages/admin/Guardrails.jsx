import { useApi } from '../../utils/useApi'
import { formatDateTime } from '../../utils/format'
import { Badge, ErrorAlert, PageHeader, Spinner, Table, statusColor } from '../../components/ui'

export default function Guardrails() {
  const { data, loading, error, reload } = useApi(['/ai/admin/guardrail-events?limit=300', '/ai/admin/escalations'], { initial: [{}, []] })
  if (loading) return <Spinner />
  const [g, esc] = data
  return (
    <div className="space-y-6">
      <PageHeader title="Guardrail monitoring" subtitle="PII masking, prompt-injection blocks, scope refusals, tool-scope denials, content filter and citation checks." />
      <ErrorAlert message={error} onRetry={reload} />
      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {(g.summary || []).map((s) => (
          <div key={`${s.guardrail}-${s.action}`} className="card p-4"><p className="text-xs text-slate-500">{s.guardrail}</p>
            <p className="mt-1 flex items-center justify-between text-2xl font-bold text-navy-800">{s.count}<Badge color={statusColor(s.action)}>{s.action}</Badge></p></div>
        ))}
      </div>
      <div className="card"><h2 className="p-5 pb-0 font-semibold text-navy-800">Recent events</h2>
        <Table rows={g.events || []} empty="No guardrail events" columns={[
          { key: 'created_at', label: 'Time', render: (r) => formatDateTime(r.created_at) },
          { key: 'user_id', label: 'User' },
          { key: 'guardrail', label: 'Guardrail' },
          { key: 'action', label: 'Action', render: (r) => <Badge color={statusColor(r.action)}>{r.action}</Badge> },
          { key: 'detail', label: 'Detail' },
          { key: 'masked_input', label: 'Input (masked)', render: (r) => <p className="max-w-xs truncate" title={r.masked_input}>{r.masked_input}</p> },
        ]} />
      </div>
      <div className="card"><h2 className="p-5 pb-0 font-semibold text-navy-800">Human escalations</h2>
        <Table rows={esc} empty="No escalations" columns={[
          { key: 'created_at', label: 'Time', render: (r) => formatDateTime(r.created_at) },
          { key: 'user_id', label: 'User' },
          { key: 'reason', label: 'Reason', render: (r) => <Badge color="amber">{r.reason}</Badge> },
          { key: 'masked_question', label: 'Question (masked)' },
          { key: 'correlation_id', label: 'Reference', render: (r) => r.correlation_id.slice(0, 8).toUpperCase() },
        ]} />
      </div>
    </div>
  )
}
