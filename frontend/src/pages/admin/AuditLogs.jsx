import { useState } from 'react'
import { useApi } from '../../utils/useApi'
import { formatDateTime } from '../../utils/format'
import { Badge, ErrorAlert, PageHeader, Spinner, Table, statusColor } from '../../components/ui'

const STATUSES = ['', 'ANSWERED', 'NOT_FOUND', 'BLOCKED', 'REFUSED', 'ESCALATED', 'FILTERED', 'RATE_LIMITED', 'ERROR']

export default function AuditLogs() {
  const [status, setStatus] = useState('')
  const [open, setOpen] = useState(null)
  const { data: rows, loading, error, reload } = useApi(`/ai/admin/audit-logs?limit=200${status ? `&status=${status}` : ''}`, { initial: [] })
  return (
    <div>
      <PageHeader title="AI audit log" subtitle="Every AI request: user, correlation ID, prompt versions, model, tokens, sources and guardrail outcome. Questions are stored masked."
        action={<select className="input w-48" value={status} onChange={(e) => setStatus(e.target.value)}>{STATUSES.map((s) => <option key={s} value={s}>{s || 'All statuses'}</option>)}</select>} />
      <ErrorAlert message={error} onRetry={reload} />
      <div className="card">{loading ? <Spinner /> : (
        <Table rows={rows} empty="No AI requests logged yet" columns={[
          { key: 'created_at', label: 'Time', render: (r) => formatDateTime(r.created_at) },
          { key: 'user_id', label: 'User' },
          { key: 'status', label: 'Outcome', render: (r) => <Badge color={statusColor(r.status)}>{r.status}</Badge> },
          { key: 'masked_question', label: 'Question (masked)', render: (r) => (
            <button className="max-w-sm text-left" onClick={() => setOpen(open === r.id ? null : r.id)}>
              <p className={open === r.id ? '' : 'truncate'}>{r.masked_question}</p>
              {open === r.id && <pre className="mt-2 max-h-64 overflow-auto rounded bg-slate-900 p-2 text-[11px] text-slate-100">{JSON.stringify({ correlation_id: r.correlation_id, endpoint: r.endpoint, prompt_versions: r.prompt_versions, model: r.model_deployment, sources: r.retrieved_sources, guardrails: r.guardrail_outcome, tool_calls: r.tool_calls }, null, 2)}</pre>}
            </button>) },
          { key: 'tokens', label: 'Tokens (in/out)', render: (r) => `${r.prompt_tokens}/${r.completion_tokens}` },
          { key: 'sources', label: 'Sources', render: (r) => (r.retrieved_sources || []).map((s) => `${s.document} p${s.page}`).join(', ') || '—' },
          { key: 'latency_ms', label: 'Latency', render: (r) => `${r.latency_ms} ms` },
        ]} />)}
      </div>
    </div>
  )
}
