import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ArrowDownToLine, ArrowLeftRight, ArrowUpFromLine, Bell, Bot, Landmark, PiggyBank, TrendingDown, TrendingUp, Wallet } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useApi } from '../utils/useApi'
import { categoryLabel, formatDateTime, formatINR, maskAccount } from '../utils/format'
import { EmptyState, ErrorAlert, PageHeader, Spinner, StatCard } from '../components/ui'

export default function Dashboard() {
  const { user } = useAuth()
  const { data, loading, error, reload } = useApi(
    ['/accounts', '/transactions?limit=6', '/transactions/summary?days=30', '/notifications?limit=4'], { initial: [] })

  if (loading) return <Spinner />
  if (error) return <ErrorAlert message={error} onRetry={reload} />
  const [accounts, recent, summary, notes] = data
  const total = accounts.reduce((s, a) => s + Number(a.balance), 0)
  const byType = (t) => accounts.filter((a) => a.account_type === t).reduce((s, a) => s + Number(a.balance), 0)
  const chart = (summary.daily || []).map((d) => ({ date: d.date.slice(5), Credits: Number(d.credits), Debits: Number(d.debits) }))

  return (
    <div className="space-y-6">
      <PageHeader title={`Welcome, ${user?.name?.split(' ')[0] || 'there'}`} subtitle="Here is an overview of your money." />

      {!accounts.length && (
        <div className="card flex flex-col items-start gap-3 p-6 sm:flex-row sm:items-center sm:justify-between">
          <div><p className="font-semibold text-navy-800">You have no bank accounts yet</p>
            <p className="text-sm text-slate-500">Complete your profile, then open a savings or current account.</p></div>
          <Link to="/accounts/open" className="btn-teal">Open an account</Link>
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={Wallet} label="Total balance" value={formatINR(total)} hint={`${accounts.length} account(s)`} />
        <StatCard icon={PiggyBank} label="Savings" value={formatINR(byType('SAVINGS'))} tone="teal" />
        <StatCard icon={Landmark} label="Current" value={formatINR(byType('CURRENT'))} tone="blue" />
        <div className="card space-y-2 p-5">
          <div className="flex items-center justify-between"><p className="flex items-center gap-1 text-sm text-slate-500"><TrendingUp className="h-4 w-4 text-emerald-600" /> Income (30d)</p>
            <p className="font-bold text-emerald-700">{formatINR(summary.total_income)}</p></div>
          <div className="flex items-center justify-between"><p className="flex items-center gap-1 text-sm text-slate-500"><TrendingDown className="h-4 w-4 text-rose-600" /> Expense (30d)</p>
            <p className="font-bold text-rose-700">{formatINR(summary.total_expense)}</p></div>
          <p className="text-xs text-slate-400">{summary.transaction_count} ledger entries</p>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-4">
        {[['/deposit', 'Deposit', ArrowDownToLine], ['/withdraw', 'Withdraw', ArrowUpFromLine], ['/transfer', 'Transfer', ArrowLeftRight], ['/assistant', 'Ask AI', Bot]].map(([to, label, Icon]) => (
          <Link key={to} to={to} className="card flex items-center gap-3 p-4 transition hover:border-brand-500 hover:shadow-md">
            <span className="rounded-lg bg-navy-50 p-2 text-navy-700"><Icon className="h-5 w-5" /></span><span className="font-semibold text-navy-800">{label}</span>
          </Link>
        ))}
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="card p-5 xl:col-span-2">
          <h2 className="mb-4 font-semibold text-navy-800">Transaction activity (last 30 days)</h2>
          {chart.length ? (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chart} barGap={4}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                  <XAxis dataKey="date" fontSize={12} stroke="#94a3b8" />
                  <YAxis fontSize={12} stroke="#94a3b8" tickFormatter={(v) => `₹${v >= 1000 ? `${v / 1000}k` : v}`} />
                  <Tooltip formatter={(v) => formatINR(v)} cursor={{ fill: '#f1f5f9' }} />
                  <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="Credits" fill="#14b8a6" radius={[4, 4, 0, 0]} maxBarSize={36} />
                  <Bar dataKey="Debits" fill="#1e3a6e" radius={[4, 4, 0, 0]} maxBarSize={36} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : <EmptyState title="No activity yet" hint="Your deposits, withdrawals and transfers will appear here." />}
        </div>
        <div className="card p-5">
          <div className="mb-3 flex items-center justify-between"><h2 className="font-semibold text-navy-800">Notifications</h2>
            <Link to="/notifications" className="text-sm text-brand-600 hover:underline">View all</Link></div>
          {notes.length ? notes.map((n) => (
            <div key={n.id} className="flex gap-3 border-b border-slate-100 py-3 last:border-0">
              <Bell className={`mt-0.5 h-4 w-4 shrink-0 ${n.is_read ? 'text-slate-300' : 'text-teal-600'}`} />
              <div><p className="text-sm font-medium">{n.title}</p><p className="text-xs text-slate-500">{n.message}</p></div>
            </div>
          )) : <EmptyState title="No notifications" />}
        </div>
      </div>

      <div className="card p-5">
        <div className="mb-3 flex items-center justify-between"><h2 className="font-semibold text-navy-800">Recent transactions</h2>
          <Link to="/transactions" className="text-sm text-brand-600 hover:underline">View all</Link></div>
        {recent.length ? (
          <ul className="divide-y divide-slate-100">
            {recent.map((t) => (
              <li key={t.id} className="flex items-center justify-between py-3">
                <div><p className="text-sm font-medium">{categoryLabel[t.category]}{t.description ? ` · ${t.description}` : ''}</p>
                  <p className="text-xs text-slate-500">{maskAccount(t.account_number)} · {formatDateTime(t.created_at)}</p></div>
                <span className={`text-sm font-semibold ${t.entry_type === 'CREDIT' ? 'text-emerald-700' : 'text-rose-700'}`}>
                  {t.entry_type === 'CREDIT' ? '+' : '−'}{formatINR(t.amount)}</span>
              </li>
            ))}
          </ul>
        ) : <EmptyState title="No transactions yet" />}
      </div>
    </div>
  )
}
