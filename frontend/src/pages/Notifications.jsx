import { Bell, CheckCheck } from 'lucide-react'
import toast from 'react-hot-toast'
import api, { errorMessage } from '../api/client'
import { useApi } from '../utils/useApi'
import { formatDateTime } from '../utils/format'
import { EmptyState, ErrorAlert, PageHeader, Spinner } from '../components/ui'

export default function Notifications() {
  const { data: notes, loading, error, reload } = useApi('/notifications?limit=100', { initial: [] })

  const markAll = async () => {
    try { await api.post('/notifications/read-all'); reload(); toast.success('All marked as read') } catch (e) { toast.error(errorMessage(e)) }
  }
  const markOne = async (id) => { try { await api.patch(`/notifications/${id}/read`); reload() } catch (e) { toast.error(errorMessage(e)) } }

  return (
    <div className="max-w-3xl">
      <PageHeader title="Notifications" subtitle="Recorded asynchronously by the notification service from banking events."
        action={notes.some((n) => !n.is_read) && <button onClick={markAll} className="btn-outline"><CheckCheck className="h-4 w-4" /> Mark all read</button>} />
      <ErrorAlert message={error} onRetry={reload} />
      <div className="card divide-y divide-slate-100">
        {loading ? <Spinner /> : notes.length ? notes.map((n) => (
          <button key={n.id} onClick={() => !n.is_read && markOne(n.id)} className={`flex w-full gap-4 p-4 text-left ${n.is_read ? '' : 'bg-teal-50/40'}`}>
            <span className={`mt-1 rounded-full p-2 ${n.is_read ? 'bg-slate-100 text-slate-400' : 'bg-teal-100 text-teal-700'}`}><Bell className="h-4 w-4" /></span>
            <div className="flex-1">
              <div className="flex justify-between gap-2"><p className="font-medium text-navy-800">{n.title}</p><span className="shrink-0 text-xs text-slate-400">{formatDateTime(n.created_at)}</span></div>
              <p className="mt-1 text-sm text-slate-600">{n.message}</p>
            </div>
          </button>
        )) : <EmptyState title="You're all caught up" hint="Notifications appear after deposits, withdrawals, transfers and sign-ins." />}
      </div>
    </div>
  )
}
