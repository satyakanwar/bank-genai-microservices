import { useEffect, useRef, useState } from 'react'
import toast from 'react-hot-toast'
import { Loader2, RefreshCw, Trash2, Upload, Zap } from 'lucide-react'
import api, { errorMessage } from '../../api/client'
import { useApi } from '../../utils/useApi'
import { formatDateTime } from '../../utils/format'
import { Badge, ErrorAlert, PageHeader, Spinner, Table, statusColor } from '../../components/ui'

const ALLOWED = ['.pdf', '.docx', '.txt']
const MAX_MB = 10

export default function Documents() {
  const { data: docs, loading, error, reload } = useApi('/documents', { initial: [] })
  const [file, setFile] = useState(null)
  const [busy, setBusy] = useState(false)
  const [ingesting, setIngesting] = useState(false)
  const [report, setReport] = useState(null)
  const input = useRef(null)

  // poll while any document is being ingested
  useEffect(() => {
    if (!docs.some((d) => ['QUEUED', 'INGESTING'].includes(d.ingestion_status))) return
    const t = setInterval(reload, 3000)
    return () => clearInterval(t)
  }, [docs, reload])

  const upload = async (e) => {
    e.preventDefault()
    if (!file) return
    const ext = file.name.slice(file.name.lastIndexOf('.')).toLowerCase()
    if (!ALLOWED.includes(ext)) return toast.error('Only PDF, DOCX and TXT files are allowed')
    if (file.size > MAX_MB * 1024 * 1024) return toast.error(`File exceeds ${MAX_MB} MB`)
    setBusy(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      const { data } = await api.post('/documents?ingest=true', fd)
      toast.success(data.action === 'UNCHANGED' ? 'Same content already uploaded — nothing to do' : `Uploaded to Azure Blob (${data.action}, v${data.document.version}); ingestion started`)
      setFile(null)
      input.current.value = ''
      reload()
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const ingestAll = async (force = false) => {
    setIngesting(true)
    try {
      const { data } = await api.post('/ai/ingest', { force })
      setReport(data)
      toast.success(`Ingestion finished: ${Object.entries(data.summary).map(([k, v]) => `${v} ${k.toLowerCase()}`).join(', ')}`)
      reload()
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setIngesting(false)
    }
  }

  const remove = async (d) => {
    if (!window.confirm(`Delete ${d.name} from Azure Blob Storage and the vector index?`)) return
    try { await api.delete(`/documents/${encodeURIComponent(d.name)}`); toast.success('Document deleted'); reload() } catch (e) { toast.error(errorMessage(e)) }
  }
  const reingest = async (d) => {
    try { await api.post(`/documents/${encodeURIComponent(d.name)}/ingest`); toast.success('Re-ingestion queued'); reload() } catch (e) { toast.error(errorMessage(e)) }
  }

  return (
    <div className="space-y-6">
      <PageHeader title="Bank policy documents" subtitle="Stored in Azure Blob Storage (container bank-policies) and indexed into Qdrant for RAG."
        action={<div className="flex gap-2">
          <button className="btn-outline" onClick={() => ingestAll(false)} disabled={ingesting}>{ingesting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Zap className="h-4 w-4" />} Run ingestion</button>
          <button className="btn-outline" onClick={reload}><RefreshCw className="h-4 w-4" /></button>
        </div>} />
      <form onSubmit={upload} className="card flex flex-col gap-3 p-5 sm:flex-row sm:items-center">
        <input ref={input} type="file" accept=".pdf,.docx,.txt" onChange={(e) => setFile(e.target.files[0] || null)}
          className="flex-1 text-sm file:mr-3 file:rounded-lg file:border-0 file:bg-navy-50 file:px-3 file:py-2 file:text-sm file:font-semibold file:text-navy-700" />
        <span className="text-xs text-slate-400">PDF, DOCX or TXT · max {MAX_MB} MB</span>
        <button disabled={!file || busy} className="btn-teal">{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />} Upload & ingest</button>
      </form>
      <ErrorAlert message={error} onRetry={reload} />
      {report && (
        <div className="card p-4 text-sm">
          <p className="font-semibold text-navy-800">Last ingestion run · {report.duration_ms} ms · {report.total_points} vectors in collection</p>
          <ul className="mt-2 space-y-1">{report.documents.map((d) => <li key={d.document_name} className="flex flex-wrap gap-2"><Badge color={statusColor(d.status)}>{d.status}</Badge>{d.document_name} · {d.chunks} chunks · {d.pages} pages {d.message && <span className="text-slate-400">— {d.message}</span>}</li>)}</ul>
        </div>
      )}
      <div className="card">{loading ? <Spinner /> : (
        <Table rows={docs} empty="No documents uploaded yet" columns={[
          { key: 'name', label: 'Document', render: (d) => <><p className="font-medium">{d.name}</p><p className="font-mono text-xs text-slate-400">bank-policies/{d.blob_path} · sha256 {d.content_hash.slice(0, 10)}…</p></> },
          { key: 'version', label: 'Version', render: (d) => `v${d.version}` },
          { key: 'size', label: 'Size', render: (d) => `${(d.size_bytes / 1024).toFixed(1)} KB` },
          { key: 'ingestion_status', label: 'Ingestion', render: (d) => <><Badge color={statusColor(d.ingestion_status)}>{d.ingestion_status}</Badge>{d.ingestion_message && <p className="mt-1 max-w-xs text-xs text-slate-400">{d.ingestion_message}</p>}</> },
          { key: 'chunk_count', label: 'Chunks' },
          { key: 'uploaded_at', label: 'Updated', render: (d) => formatDateTime(d.updated_at || d.uploaded_at) },
          { key: 'actions', label: '', render: (d) => <div className="flex gap-1">
            <button className="btn-outline px-2" title="Re-ingest" onClick={() => reingest(d)}><Zap className="h-4 w-4" /></button>
            <button className="btn-outline px-2 text-rose-600" title="Delete" onClick={() => remove(d)}><Trash2 className="h-4 w-4" /></button></div> },
        ]} />)}
      </div>
    </div>
  )
}
