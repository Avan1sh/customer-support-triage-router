import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, WORKSPACE_ONLY } from './api.js'

// Shows `page` to a signed-in agent, and the sign-in form to everyone else.
export default function AgentArea({ page: Page }) {
  const [agent, setAgent] = useState(undefined) // undefined = still checking
  const [error, setError] = useState('')

  useEffect(() => {
    document.title = 'Support workspace'
    api('/auth/me')
      .then(setAgent)
      .catch((err) => {
        setAgent(null)
        if (err.status !== 401) setError(err.message)
      })
  }, [])

  if (agent === undefined) return null
  if (agent) return <Page agent={agent} onSignOut={() => setAgent(null)} />
  return <SignIn onSignedIn={(a) => { setError(''); setAgent(a) }} initialError={error} />
}

function SignIn({ onSignedIn, initialError }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState(initialError)
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      onSignedIn(await api('/auth/login', { method: 'POST', body: { email, password } }))
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  const input = 'w-full rounded-lg border border-gray-300 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-500'
  return (
    <div className="min-h-screen bg-gray-50 text-gray-900 flex items-center justify-center p-4">
      <form onSubmit={submit} className="bg-white rounded-xl border border-gray-200 p-6 w-full max-w-sm space-y-4">
        <h1 className="text-xl font-semibold">Agent sign-in</h1>
        <label className="block text-sm text-gray-600">
          Email
          <input type="email" required autoComplete="username" value={email}
            onChange={(e) => setEmail(e.target.value)} className={`${input} mt-1`} />
        </label>
        <label className="block text-sm text-gray-600">
          Password
          <input type="password" required autoComplete="current-password" value={password}
            onChange={(e) => setPassword(e.target.value)} className={`${input} mt-1`} />
        </label>
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        <button disabled={busy} className="w-full rounded-lg bg-indigo-600 text-white py-2.5 font-medium hover:bg-indigo-700 disabled:opacity-60">
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
        {!WORKSPACE_ONLY && <Link to="/" className="block text-center text-sm text-gray-500 hover:text-gray-900">Back to the store</Link>}
      </form>
    </div>
  )
}
