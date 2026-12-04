const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 2 })

export const formatINR = (v) => inr.format(Number(v || 0))
export const formatDate = (v) => (v ? new Date(v).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }) : '—')
export const formatDateTime = (v) => (v ? new Date(v).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—')
export const maskAccount = (n) => (n ? `XXXX ${String(n).slice(-4)}` : '—')
export const groupAccount = (n) => (n ? String(n).replace(/(\d{4})(?=\d)/g, '$1 ') : '')
export const categoryLabel = {
  DEPOSIT: 'Deposit', WITHDRAWAL: 'Withdrawal', TRANSFER_IN: 'Transfer received', TRANSFER_OUT: 'Transfer sent',
}
export const todayISO = () => new Date().toISOString().slice(0, 10)
export const daysAgoISO = (d) => new Date(Date.now() - d * 86400000).toISOString().slice(0, 10)
