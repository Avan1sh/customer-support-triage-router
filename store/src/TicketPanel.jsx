import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from './api.js'
import { CATEGORIES, PRIORITIES, PRIORITY_BADGE, STATUSES, sla } from './tickets.js'

const FIELD_NAMES = {
  status: 'Status', category: 'Category', priority: 'Priority',
  assigned_team: 'Team', assignee: 'Assignee', sla_hours: 'Reply deadline (hours)',
}

const DELIVERY = {
  sent: { text: 'Reply sent to the customer.', style: 'bg-green-50 text-green-800' },
  not_configured: {
    text: 'Reply saved, but not sent: email isn’t set up on the server yet.',
    style: 'bg-amber-50 text-amber-800',
  },
  no_email: {
    text: 'Reply saved, but not sent: this customer didn’t leave an email address.',
    style: 'bg-amber-50 text-amber-800',
  },
  failed: {
    text: 'The reply could not be sent: the mail server refused it or didn’t answer. Your text is still below.',
    style: 'bg-red-50 text-red-700',
  },
}

const box = 'bg-white rounded-xl border border-gray-200 p-4'
const input = 'w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500'
const secondary = 'rounded-lg border border-gray-300 px-3 py-2 text-sm hover:bg-gray-50 disabled:opacity-60'

export default function TicketPanel({ ticketId, agent, options, now, onChanged, onSignOut }) {
  const [ticket, setTicket] = useState(null)
  const [reply, setReply] = useState({ subject: '', body: '' })
  const [busy, setBusy] = useState('')
  const [notice, setNotice] = useState(null)

  const fail = useCallback((err) => {
    if (err.status === 401) onSignOut()
    else setNotice({ text: err.message, style: 'bg-red-50 text-red-700' })
  }, [onSignOut])

  const fillFromDraft = (t) => setReply({ subject: t.draft_subject || '', body: t.draft_body || '' })

  useEffect(() => {
    let current = true
    api(`/tickets/${ticketId}`)
      .then((t) => {
        if (!current) return
        setTicket(t)
        // Start from the AI draft, unless someone has already answered.
        if (!t.first_reply_at) fillFromDraft(t)
      })
      .catch((err) => current && fail(err))
    return () => { current = false }
  }, [ticketId, fail])

  async function run(name, action) {
    setBusy(name)
    setNotice(null)
    try {
      await action()
      onChanged()
    } catch (err) {
      fail(err)
    } finally {
      setBusy('')
    }
  }

  const change = (changes) => run('change', async () => {
    setTicket(await api(`/tickets/${ticketId}`, { method: 'PATCH', body: changes }))
  })

  const redraft = () => {
    if (reply.body.trim() && !window.confirm('Replace the text below with a new AI draft?')) return
    run('draft', async () => {
      const updated = await api(`/tickets/${ticketId}/draft`, { method: 'POST' })
      setTicket(updated)
      fillFromDraft(updated)
    })
  }

  const send = (e) => {
    e.preventDefault()
    run('send', async () => {
      const result = await api(`/tickets/${ticketId}/reply`, { method: 'POST', body: reply })
      setTicket(result.ticket)
      setNotice(DELIVERY[result.delivery])
      if (result.delivery !== 'failed') setReply({ subject: '', body: '' })
    })
  }

  const noticeBox = notice && (
    <div role="status" className={`rounded-lg p-3 text-sm ${notice.style}`}>{notice.text}</div>
  )
  if (!ticket) return <div className="p-6">{noticeBox || <p className="text-gray-500">Loading…</p>}</div>

  const { label, late } = sla(ticket, now)
  const select = (field, choices) => (
    <label className="block text-xs text-gray-500">
      {FIELD_NAMES[field]}
      <select value={ticket[field] ?? ''} disabled={busy !== ''} className={`${input} mt-1 text-gray-900`}
        onChange={(e) => change({ [field]: e.target.value || null })}>
        {choices.map((c) => (typeof c === 'string'
          ? <option key={c}>{c}</option>
          : <option key={c.value} value={c.value}>{c.label}</option>))}
      </select>
    </label>
  )

  return (
    <div className="max-w-4xl mx-auto p-4 md:p-6 space-y-4">
      <Link to="/workspace" className="md:hidden text-sm text-indigo-700">← All tickets</Link>

      <div>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-gray-500">#{ticket.id}</span>
          <span className={`px-2 py-0.5 rounded text-xs ${PRIORITY_BADGE[ticket.priority]}`}>{ticket.priority}</span>
          <span className={late ? 'text-red-600 font-medium' : 'text-gray-500'}>{label}</span>
        </div>
        <h1 className="text-xl font-semibold mt-1">{ticket.summary}</h1>
      </div>

      {ticket.escalated && (
        <div className="rounded-xl bg-purple-50 text-purple-900 p-4 text-sm">
          <p className="font-medium">
            Escalated{ticket.escalation_signals?.length ? `: ${ticket.escalation_signals.join(', ')}` : ''}
          </p>
          {ticket.escalation_reasoning && <p className="mt-1">{ticket.escalation_reasoning}</p>}
        </div>
      )}

      <div className={`${box} grid grid-cols-2 lg:grid-cols-3 gap-3`}>
        {select('status', STATUSES)}
        {select('priority', PRIORITIES)}
        {select('category', CATEGORIES)}
        {select('assigned_team', options.teams.length ? options.teams : [ticket.assigned_team])}
        {select('assignee', [
          { value: '', label: 'Nobody' },
          ...options.agents.map((a) => ({ value: a.email, label: a.name })),
        ])}
        {ticket.assignee !== agent.email && (
          <button onClick={() => change({ assignee: agent.email })} disabled={busy !== ''} className={`${secondary} self-end`}>
            Assign to me
          </button>
        )}
      </div>

      <div className={box}>
        <h2 className="text-sm font-semibold">Customer’s message</h2>
        <p className="text-xs text-gray-500 mt-0.5">
          {ticket.customer_email || 'No email address'} · {new Date(ticket.created_at).toLocaleString()}
        </p>
        <p className="mt-3 text-sm whitespace-pre-line break-words">{ticket.text}</p>
        {ticket.conversation && (
          <details className="mt-3 text-sm">
            <summary className="cursor-pointer text-gray-500">The whole chat</summary>
            <ol className="mt-2 space-y-2 border-l-2 border-gray-200 pl-3">
              {ticket.conversation.map((m, i) => (
                <li key={i}>
                  <span className="text-xs text-gray-500">{m.role === 'user' ? 'Customer' : 'Chatbot'}</span>
                  <p className="whitespace-pre-line break-words">{m.content}</p>
                </li>
              ))}
            </ol>
          </details>
        )}
        <details className="mt-3 text-sm text-gray-600">
          <summary className="cursor-pointer text-gray-500">Why the AI triaged it this way</summary>
          <p className="mt-1">{ticket.reasoning}</p>
        </details>
      </div>

      <form onSubmit={send} className={`${box} space-y-3`}>
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">Reply</h2>
          <button type="button" onClick={redraft} disabled={busy !== ''} className={secondary}>
            {busy === 'draft' ? 'Drafting…' : ticket.draft_body ? 'New AI draft' : 'Draft with AI'}
          </button>
        </div>
        {ticket.draft_body && reply.body === ticket.draft_body && (
          <p className="text-xs text-gray-500">Written by AI. Check it before you send it.</p>
        )}
        <input aria-label="Subject" placeholder="Subject" required maxLength={200} value={reply.subject}
          onChange={(e) => setReply({ ...reply, subject: e.target.value })} className={input} />
        <textarea aria-label="Message" placeholder="Message" required maxLength={10000} rows={9} value={reply.body}
          onChange={(e) => setReply({ ...reply, body: e.target.value })} className={input} />
        {noticeBox}
        <button disabled={busy !== ''} className="rounded-lg bg-indigo-600 text-white px-4 py-2 text-sm font-medium hover:bg-indigo-700 disabled:opacity-60">
          {busy === 'send' ? 'Sending…' : 'Send reply'}
        </button>
      </form>

      {ticket.events.length > 0 && (
        <div className={box}>
          <h2 className="text-sm font-semibold mb-3">History</h2>
          <ol className="space-y-3 text-sm">
            {ticket.events.map((event) => <HistoryItem key={event.id} event={event} agents={options.agents} />)}
          </ol>
        </div>
      )}
    </div>
  )
}

function HistoryItem({ event, agents }) {
  const nameOf = (email) => agents.find((a) => a.email === email)?.name || email
  const show = (field, value) => (field === 'assignee' ? (value ? nameOf(value) : 'Nobody') : value)
  return (
    <li>
      <p className="text-xs text-gray-500">
        {nameOf(event.actor)} · {new Date(event.created_at).toLocaleString()}
      </p>
      {event.kind === 'reply' ? (
        <div className="mt-1 rounded-lg bg-gray-50 p-3">
          <p className="font-medium">
            {event.data.subject}
            {event.data.delivery !== 'sent' && <span className="ml-2 text-xs font-normal text-amber-700">Not sent</span>}
          </p>
          <p className="mt-1 whitespace-pre-line break-words">{event.data.body}</p>
        </div>
      ) : (
        Object.entries(event.data).map(([field, { from, to }]) => (
          <p key={field}>{FIELD_NAMES[field] || field}: {show(field, from)} → <span className="font-medium">{show(field, to)}</span></p>
        ))
      )}
    </li>
  )
}
