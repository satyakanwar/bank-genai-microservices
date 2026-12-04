import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useApi } from '../../utils/useApi'
import { formatDateTime } from '../../utils/format'
import { Badge, ErrorAlert, PageHeader, Spinner, StatCard, Table, statusColor } from '../../components/ui'

export default function VectorStats() {
  const { data: s, loading, error, reload } = useApi('/ai/admin/vector-stats', { initial: {} })
  if (loading) return <Spinner />
  const chart = Object.entries(s.documents || {}).map(([name, count]) => ({ name: name.length > 22 ? `${name.slice(0, 20)}…` : name, count }))
  return (
    <div className="space-y-6">
      <PageHeader title="Vector index statistics" subtitle={`Qdrant collection "${s.collection || ''}"`} />
      <ErrorAlert message={error} onRetry={reload} />
      <div className="grid gap-4 sm:grid-cols-4">
        <StatCard label="Total vectors (chunks)" value={s.points ?? 0} />
        <StatCard label="Documents indexed" value={Object.keys(s.documents || {}).length} tone="teal" />
        <StatCard label="Vector size" value={s.vector_size ?? '—'} hint={s.distance} tone="blue" />
        <StatCard label="Chunk / overlap / top-k" value={`${s.rag_settings?.chunk_size_tokens}/${s.rag_settings?.chunk_overlap_tokens}/${s.rag_settings?.top_k}`} hint={`similarity threshold ${s.rag_settings?.similarity_threshold}`} tone="amber" />
      </div>
      {chart.length > 0 && (
        <div className="card p-5"><h2 className="mb-3 font-semibold text-navy-800">Chunks per document</h2>
          <div className="h-64"><ResponsiveContainer width="100%" height="100%"><BarChart data={chart}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="name" fontSize={11} /><YAxis allowDecimals={false} fontSize={12} /><Tooltip /><Bar dataKey="count" fill="#1e3a6e" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div>
        </div>
      )}
      <div className="card"><h2 className="p-5 pb-0 font-semibold text-navy-800">Ingestion registry (duplicate prevention)</h2>
        <Table rows={s.registry || []} empty="Nothing ingested yet" columns={[
          { key: 'document_name', label: 'Document' },
          { key: 'version', label: 'Version', render: (r) => `v${r.version}` },
          { key: 'content_hash', label: 'Content hash', render: (r) => <span className="font-mono text-xs">{r.content_hash.slice(0, 12)}…</span> },
          { key: 'page_count', label: 'Pages' },
          { key: 'chunk_count', label: 'Chunks' },
          { key: 'cfg', label: 'Chunking', render: (r) => `${r.chunk_size_tokens}/${r.chunk_overlap_tokens}` },
          { key: 'embedding_tokens', label: 'Embedding tokens' },
          { key: 'status', label: 'Status', render: (r) => <Badge color={statusColor(r.status)}>{r.status}</Badge> },
          { key: 'ingested_at', label: 'Ingested', render: (r) => formatDateTime(r.ingested_at) },
        ]} />
      </div>
    </div>
  )
}
