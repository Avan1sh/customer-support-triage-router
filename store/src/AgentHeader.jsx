import { Link, NavLink } from 'react-router-dom'
import { api, WORKSPACE_ONLY } from './api.js'

const tab = ({ isActive }) =>
  `rounded-lg px-3 py-1.5 ${isActive ? 'bg-indigo-50 text-indigo-700 font-medium' : 'text-gray-600 hover:text-gray-900'}`

export default function AgentHeader({ agent, onSignOut, children }) {
  async function signOut() {
    await api('/auth/logout', { method: 'POST' }).catch(() => {})
    onSignOut()
  }

  return (
    <header className="sticky top-0 z-10 bg-white border-b border-gray-200">
      <div className="px-4 h-16 flex items-center justify-between gap-3 text-sm">
        <nav className="flex items-center gap-1">
          <span className="text-lg font-semibold mr-3 hidden sm:inline">Support</span>
          <NavLink to="/workspace" className={tab}>Tickets</NavLink>
          <NavLink to="/dashboard" className={tab}>Dashboard</NavLink>
        </nav>
        <div className="flex items-center gap-3">
          {children}
          {!WORKSPACE_ONLY && <Link to="/" className="text-gray-600 hover:text-gray-900 hidden sm:inline">Store</Link>}
          <span className="text-gray-600 hidden md:inline">{agent.name}</span>
          <button onClick={signOut} className="rounded-lg border border-gray-300 px-3 py-1.5 hover:bg-gray-50 whitespace-nowrap">
            Sign out
          </button>
        </div>
      </div>
    </header>
  )
}
