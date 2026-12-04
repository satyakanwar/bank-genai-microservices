import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, Bot, FileText, Info, Loader2, Receipt, Send, ShieldAlert, User, Wrench } from 'lucide-react'
import api, { errorMessage } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { Badge, statusColor } from '../components/ui'

const SUGGESTIONS = [
  'What is the minimum balance for a savings account?',
  'What charges apply to an overseas card transaction?',
  'How many days do I have to dispute a card transaction?',
  'Am I eligible for a personal loan and what documents do I need?',
  'Explain my last three transactions in simple language.',
  'I want to talk to a human agent.',
]

function AssistantMessage({ m }) {
  const r = m.response
  return (
    <div className="flex gap-3">
      <span className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-navy-800 text-white"><Bot className="h-4 w-4" /></span>
      <div className="max-w-2xl flex-1 space-y-2">
        <div className="card p-4">
          {r && <div className="mb-2 flex flex-wrap items-center gap-2">
            <Badge color={statusColor(r.status)}>{r.status.replace('_', ' ')}</Badge>
            {r.guardrails?.pii && Object.keys(r.guardrails.pii).length > 0 && <Badge color="blue">PII masked: {Object.keys(r.guardrails.pii).join(', ')}</Badge>}
            {r.confidence?.level && r.confidence.level !== 'NONE' && <Badge color={r.confidence.level === 'HIGH' ? 'green' : r.confidence.level === 'LOW' ? 'red' : 'amber'}>Confidence: {r.confidence.level}</Badge>}
          </div>}
          <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-700">{m.content}</p>
          {r?.sources?.length > 0 && (
            <div className="mt-3 border-t border-slate-100 pt-3">
              <p className="mb-1 text-xs font-semibold uppercase text-slate-400">Sources</p>
              <div className="flex flex-wrap gap-2">
                {r.sources.map((s) => (
                  <span key={`${s.document}-${s.page}`} className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-600">
                    <FileText className="h-3 w-3" /> {s.document} · page {s.page}{s.score != null && <span className="text-slate-400"> · sim {s.score.toFixed(2)}</span>}
                  </span>
                ))}
              </div>
            </div>
          )}
          {r?.tool_calls?.length > 0 && (
            <div className="mt-3 border-t border-slate-100 pt-3 text-xs text-slate-500">
              {r.tool_calls.map((t, i) => (
                <p key={i} className="flex items-center gap-1"><Wrench className="h-3 w-3" /> Tool <code className="font-mono">{t.name}({typeof t.arguments === 'string' ? t.arguments : JSON.stringify(t.arguments)})</code> → <Badge color={t.status === 'EXECUTED' ? 'green' : 'red'}>{t.status}</Badge>{t.result_count != null && ` ${t.result_count} records`}</p>
              ))}
            </div>
          )}
          {r?.escalation && <p className="mt-3 flex items-center gap-1 text-xs text-amber-700"><AlertTriangle className="h-3 w-3" /> Escalated to bank staff · reference {r.escalation.reference}</p>}
        </div>
        {r && <p className="flex flex-wrap items-center gap-x-3 gap-y-1 px-1 text-[11px] text-slate-400">
          <span className="flex items-center gap-1"><Info className="h-3 w-3" />{r.disclaimer}</span>
          <span>Tokens: {r.usage.prompt_tokens} in / {r.usage.completion_tokens} out / {r.usage.total_tokens} total</span>
          {r.confidence?.retrieval_top_score != null && <span>Top similarity {r.confidence.retrieval_top_score} (threshold {r.confidence.threshold})</span>}
        </p>}
      </div>
    </div>
  )
}

export default function Assistant() {
  const { user } = useAuth()
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [conversationId, setConversationId] = useState(null)
  const bottom = useRef(null)

  useEffect(() => {
    api.get('/ai/history?limit=30').then(({ data }) => {
      setMessages(data.map((m) => ({ role: m.role, content: m.content, response: m.role === 'assistant'
        ? { status: m.meta?.status || 'ANSWERED', sources: m.meta?.sources || [], tool_calls: m.meta?.tool_calls || [], usage: m.meta?.usage || { prompt_tokens: 0, completion_tokens: 0, total_tokens: 0 }, disclaimer: 'AI-generated. Not financial advice.' } : null })))
    }).catch(() => {})
  }, [])
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, busy])

  const ask = async (text) => {
    const question = (text ?? input).trim()
    if (!question || busy) return
    setInput('')
    setMessages((m) => [...m, { role: 'user', content: question }])
    setBusy(true)
    try {
      const isTxn = /\b(my|last|recent)\b.*\btransactions?\b/i.test(question) && user?.role === 'CUSTOMER'
      const { data } = await api.post(isTxn ? '/ai/explain-transactions' : '/ai/chat', { question, conversation_id: conversationId })
      setConversationId(data.conversation_id)
      setMessages((m) => [...m, { role: 'assistant', content: data.answer, response: data }])
    } catch (err) {
      setMessages((m) => [...m, { role: 'assistant', content: errorMessage(err, 'The assistant is unavailable.'), response: { status: 'ERROR', usage: { prompt_tokens: 0, completion_tokens: 0, total_tokens: 0 }, disclaimer: '' } }])
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex h-[calc(100vh-6rem)] flex-col lg:h-[calc(100vh-4rem)]">
      <div className="mb-4 flex items-center gap-3">
        <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-navy-800 to-teal-600 text-white"><Bot className="h-5 w-5" /></span>
        <div><h1 className="text-xl font-bold text-navy-800">Aria — AI Banking Assistant</h1>
          <p className="flex items-center gap-1 text-xs text-slate-500"><ShieldAlert className="h-3 w-3" /> Answers come only from approved bank documents, with sources. Personal data is masked. It cannot move money.</p></div>
      </div>
      <div className="flex-1 space-y-5 overflow-y-auto rounded-xl border border-slate-200 bg-slate-50/50 p-4">
        {!messages.length && (
          <div className="mx-auto max-w-2xl py-8 text-center">
            <p className="font-semibold text-navy-800">How can I help you today?</p>
            <div className="mt-4 grid gap-2 sm:grid-cols-2">
              {SUGGESTIONS.map((s) => (
                <button key={s} onClick={() => ask(s)} className="card flex items-center gap-2 p-3 text-left text-sm text-slate-600 hover:border-brand-500">
                  {s.includes('transactions') ? <Receipt className="h-4 w-4 shrink-0 text-teal-600" /> : <FileText className="h-4 w-4 shrink-0 text-teal-600" />}{s}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((m, i) => m.role === 'user' ? (
          <div key={i} className="flex justify-end gap-3">
            <div className="max-w-xl rounded-xl bg-navy-800 px-4 py-3 text-sm text-white">{m.content}</div>
            <span className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-slate-200"><User className="h-4 w-4 text-slate-600" /></span>
          </div>
        ) : <AssistantMessage key={i} m={m} />)}
        {busy && <div className="flex items-center gap-2 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" /> Aria is checking the bank's documents…</div>}
        <div ref={bottom} />
      </div>
      <form onSubmit={(e) => { e.preventDefault(); ask() }} className="mt-3 flex gap-2">
        <input className="input flex-1" maxLength={2000} placeholder="Ask about fees, policies, or your recent transactions…" value={input} onChange={(e) => setInput(e.target.value)} />
        <button disabled={busy || !input.trim()} className="btn-primary"><Send className="h-4 w-4" /> Send</button>
      </form>
      <p className="mt-1 text-right text-[11px] text-slate-400">{input.length}/2000 characters</p>
    </div>
  )
}
