// True in the build that the API itself serves (`npm run build:workspace`). It has
// the agent pages only, because the real store is another site.
export const WORKSPACE_ONLY = import.meta.env.MODE === 'workspace'

const BASE = WORKSPACE_ONLY ? '' : '/api'

// Calls the backend and returns the parsed response. Throws an Error whose
// message can be shown to the user, with the HTTP status on `error.status`.
export async function api(path, { method = 'GET', body } = {}) {
  let res
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new Error('Could not reach the API. Is it running?')
  }
  if (res.status === 204) return null
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const detail = typeof data?.detail === 'string' ? data.detail : null
    const error = new Error(detail || `Request failed (${res.status})`)
    error.status = res.status
    throw error
  }
  return data
}
