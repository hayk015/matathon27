const TOKEN_KEY = 'recon_ai_jwt'
const USER_KEY = 'recon_ai_user'
const AI_PREFIX = typeof window !== 'undefined' && window.location.pathname.startsWith('/ai') ? '/ai' : ''

export function aiUrl(path) {
  return `${AI_PREFIX}${path}`
}

export function getStoredAuth() {
  try {
    const token = localStorage.getItem(TOKEN_KEY)
    const user = JSON.parse(localStorage.getItem(USER_KEY) || 'null')
    return { token, user }
  } catch {
    return { token: null, user: null }
  }
}

export function setStoredAuth(token, user) {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token)
    localStorage.setItem(USER_KEY, JSON.stringify(user))
  } else {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(USER_KEY)
  }
}

export async function apiFetch(path, options = {}) {
  const { token } = getStoredAuth()
  const headers = { ...(options.headers || {}) }
  if (!(options.body instanceof FormData) && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json'
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }

  const res = await fetch(aiUrl(path), { ...options, headers })
  const contentType = res.headers.get('content-type') || ''
  const data = contentType.includes('application/json') ? await res.json() : await res.text()
  if (!res.ok) {
    const msg = typeof data === 'object' && data.detail ? data.detail : String(data)
    throw new Error(msg || `HTTP ${res.status}`)
  }
  return data
}
