import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useApi } from '../../utils/useApi'
import { ErrorAlert, PageHeader, Spinner, StatCard, Table } from '../../components/ui'

export default function TokenUsage() {
  const { data: u, loading, error, reload } = useApi('/ai/admin/usage', { initial: {} })
  if (loading) return <Spinner />
  const cost = u.cost_estimate || {}
  const chart = (u.by_call_type || []).map((r) => ({ name: `${r.call_type} (${r.deployment})`, Prompt: r.prompt_tokens, Completion: r.completion_tokens }))
  return (
    <div className="space-y-6">
      <PageHeader title="Token usage & cost" subtitle="Counts come from the usage field of every Azure OpenAI response." />
      <ErrorAlert message={error} onRetry={reload} />
      <div className="grid gap-4 sm:grid-cols-4">
        <StatCard label="AI questions" value={u.questions?.count ?? 0} />
        <StatCard label="Total tokens" value={(u.questions?.total_tokens ?? 0).toLocaleString()} tone="teal" />
        <StatCard label="Avg tokens / question" value={u.questions?.avg_tokens_per_question ?? 0} tone="blue" />
        <StatCard label="Cost per 1,000 questions" value={cost.cost_per_1000_questions_usd != null ? `$${cost.cost_per_1000_questions_usd}` : 'Not configured'}
          hint={cost.status ? 'Set AZURE_OPENAI_PRICE_* in .env' : `Prices/1M: in $${cost.prices_used_per_1m_tokens?.input}, out $${cost.prices_used_per_1m_tokens?.output}`} tone="amber" />
      </div>
      {chart.length > 0 && (
        <div className="card p-5"><h2 className="mb-3 font-semibold text-navy-800">Tokens by call type</h2>
          <div className="h-64"><ResponsiveContainer width="100%" height="100%"><BarChart data={chart}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="name" fontSize={11} /><YAxis fontSize={12} /><Tooltip /><Legend /><Bar dataKey="Prompt" stackId="a" fill="#1e3a6e" /><Bar dataKey="Completion" stackId="a" fill="#14b8a6" /></BarChart></ResponsiveContainer></div>
        </div>
      )}
      <div className="card">
        <Table rows={u.by_call_type || []} rowKey="call_type" empty="No model calls yet" columns={[
          { key: 'call_type', label: 'Call type' }, { key: 'deployment', label: 'Deployment' }, { key: 'calls', label: 'Calls' },
          { key: 'prompt_tokens', label: 'Prompt tokens' }, { key: 'completion_tokens', label: 'Completion tokens' },
          { key: 'total_tokens', label: 'Total' }, { key: 'avg_latency_ms', label: 'Avg latency (ms)' },
        ]} />
      </div>
      <div className="card p-5 text-sm">
        <h2 className="mb-2 font-semibold text-navy-800">Generation settings</h2>
        <div className="grid gap-2 sm:grid-cols-5">{Object.entries(u.generation_settings || {}).map(([k, v]) => <div key={k}><p className="text-xs text-slate-400">{k}</p><p className="font-semibold">{v}</p></div>)}</div>
        <p className="mt-3 text-xs text-slate-500">Call outcomes: {Object.entries(u.call_outcomes || {}).map(([k, v]) => `${k}: ${v}`).join(' · ') || '—'}</p>
      </div>
    </div>
  )
}
