import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import AgentHeader from './AgentHeader.jsx'
import TicketPanel from './TicketPanel.jsx'
import { api } from './api.js'
import { PRIORITIES, PRIORITY_BADGE, STATUSES, sla } from './tickets.js'

const PAGE_SIZE = 50

export default function Workspace({ agent, onSignOut }) {
  const { ticketId } = useParams()
  const [filters, setFilters] = useState({ status: 'Open', priority: '', search: '' })
  const [limit, setLimit] = useState(PAGE_SIZE)
  const [tickets, setTickets] = useState(null)
  const [options, setOptions] = useState({ teams: [], agents: [] })
  const [error, setError] = useState('')
  const [now, setNow] = useState(Date.now())

  const handleError = useCallback((err) => {
    if (err.status === 401) onSignOut()
    else setError(err.message)
  }, [onSignOut])

  const query = new URLSearchParams(
    Object.entries({ ...filters, limit }).filter(([, value]) => value),
  ).toString()

  const load = useCallback(async (isCurrent = () => true) => {
    try {
      const result = await api(`/tickets?${query}`)
      if (!isCurrent()) return // the filters changed while this was loading
      setTickets(result)
      setError('')
    } catch (err) {
      if (isCurrent()) handleError(err)
    }
  }, [query, handleError])

  useEffect(() => {
    let current = true
    const refresh = () => load(() => current)
    const first = setTimeout(refresh, 200) // wait for a pause in typing
    const timer = setInterval(refresh, 10000)
    return () => { current = false; clearTimeout(first); clearInterval(timer) }
  }, [load])

  useEffect(() => {
    Promise.all([api('/tickets/teams'), api('/auth/agents')])
      .then(([teams, agents]) => setOptions({ teams, agents }))
      .catch(handleError)
  }, [handleError])

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30000) // SLA countdowns
    return () => clearInterval(timer)
  }, [])

  const setFilter = (name) => (e) => {
    setLimit(PAGE_SIZE)
    setFilters({ ...filters, [name]: e.target.value })
  }
  const control = 'rounded-lg border border-gray-300 bg-white px-2 py-1.5 text-sm'

  return (
    <div className="h-screen flex flex-col bg-gray-50 text-gray-900">
      <AgentHeader agent={agent} onSignOut={onSignOut} />
      {error && <div role="alert" className="bg-red-50 text-red-700 px-4 py-2 text-sm">{error}</div>}
      <div className="flex-1 min-h-0 flex">
        {/* On a phone, show either the list or the open ticket. */}
        <section className={`${ticketId ? 'hidden md:flex' : 'flex'} w-full md:w-96 shrink-0 flex-col border-r border-gray-200 bg-white`}>
          <div className="p-3 border-b border-gray-200 grid grid-cols-2 gap-2">
            <input type="search" aria-label="Search tickets" placeholder="Search text or customer email"
              value={filters.search} onChange={setFilter('search')} className={`${control} col-span-2`} />
            <select aria-label="Filter by status" value={filters.status} onChange={setFilter('status')} className={control}>
              <option value="">All statuses</option>
              {STATUSES.map((s) => <option key={s}>{s}</option>)}
            </select>
            <select aria-label="Filter by priority" value={filters.priority} onChange={setFilter('priority')} className={control}>
              <option value="">All priorities</option>
              {PRIORITIES.map((p) => <option key={p}>{p}</option>)}
            </select>
          </div>
          <ul className="flex-1 overflow-y-auto">
            {tickets?.map((t) => (
              <TicketRow key={t.id} ticket={t} now={now} selected={String(t.id) === ticketId} />
            ))}
            {tickets?.length === 0 && (
              <li className="p-6 text-center text-sm text-gray-500">No tickets match these filters.</li>
            )}
            {tickets?.length >= limit && limit < 200 && (
              <li className="p-3">
                <button onClick={() => setLimit(limit + PAGE_SIZE)} className="w-full rounded-lg border border-gray-300 py-2 text-sm hover:bg-gray-50">
                  Show more
                </button>
              </li>
            )}
          </ul>
        </section>
        <main className={`${ticketId ? 'block' : 'hidden md:block'} flex-1 min-w-0 overflow-y-auto`}>
          {ticketId ? (
            <TicketPanel key={ticketId} ticketId={ticketId} agent={agent} options={options}
              now={now} onChanged={load} onSignOut={onSignOut} />
          ) : (
            <p className="p-10 text-center text-gray-500">Choose a ticket to work on.</p>
          )}
        </main>
      </div>
    </div>
  )
}

function TicketRow({ ticket, now, selected }) {
  const { label, late } = sla(ticket, now)
  return (
    <li>
      <Link to={`/workspace/${ticket.id}`} aria-current={selected ? 'true' : undefined}
        className={`block px-4 py-3 border-b border-gray-100 ${selected ? 'bg-indigo-50' : 'hover:bg-gray-50'}`}>
        <div className="flex items-center gap-2 text-xs">
          <span className="text-gray-500">#{ticket.id}</span>
          <span className={`px-1.5 py-0.5 rounded ${PRIORITY_BADGE[ticket.priority]}`}>{ticket.priority}</span>
          {ticket.escalated && <span className="px-1.5 py-0.5 rounded bg-purple-100 text-purple-800">Escalated</span>}
          <span className={`ml-auto ${late ? 'text-red-600 font-medium' : 'text-gray-500'}`}>{label}</span>
        </div>
        <p className="mt-1 text-sm line-clamp-2">{ticket.summary}</p>
        <p className="mt-1 text-xs text-gray-500 truncate">{ticket.assigned_team}</p>
      </Link>
    </li>
  )
}
