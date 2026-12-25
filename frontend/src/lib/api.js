import axios from 'axios'

export const API_URL = (
  import.meta.env?.VITE_API_URL || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

const TOKEN_KEY = 'krikbuzz_token'

export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const saveToken = (token) => localStorage.setItem(TOKEN_KEY, token)
export function clearToken() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem('krikbuzz_user') // left by earlier versions
}

// Calls `handler` when the token changes in another tab.
export function onTokenChange(handler) {
  const listener = (event) => {
    if (event.key === TOKEN_KEY || event.key === null) handler()
  }
  window.addEventListener('storage', listener)
  return () => window.removeEventListener('storage', listener)
}

// When the token stops working, in milliseconds, or null if unreadable.
// The server decides who is logged in. This only times the login screen.
export function tokenExpiry(token) {
  try {
    const body = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    return JSON.parse(atob(body)).exp * 1000 || null
  } catch {
    return null
  }
}

export const api = axios.create({ baseURL: `${API_URL}/api`, timeout: 20000 })

let onUnauthorized = () => {}
export function setUnauthorizedHandler(handler) {
  onUnauthorized = handler
}

api.interceptors.request.use((config) => {
  const token = getToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    // Only when the refused token is still the one in use: a slow reply must
    // not log out somebody who has just logged in again.
    const sent = error.config?.headers?.Authorization
    if (error.response?.status === 401 && sent === `Bearer ${getToken()}`) {
      onUnauthorized()
    }
    return Promise.reject(error)
  }
)

export const matchPath = (matchId, path = '') =>
  `/matches/${encodeURIComponent(matchId)}${path}`

export function errorMessage(error) {
  if (error.code === 'ECONNABORTED') {
    return 'The server took too long to answer. Please try again.'
  }
  if (!error.response) {
    return 'Cannot reach the server. Check your connection and try again.'
  }
  const detail = error.response.data?.detail
  // Validation errors arrive as a list of problems.
  if (Array.isArray(detail)) {
    return detail.map((item) => {
      const field = item.loc?.at(-1)
      const text = item.msg.replace(/^Value error, /, '')
      return text.startsWith('String') || text.startsWith('Input')
        ? `${String(field).replace(/_/g, ' ')}: ${text}`
        : text
    }).join('. ')
  }
  return detail || 'Something went wrong. Please try again.'
}

export function liveUrl(matchId, cursor) {
  const query = new URLSearchParams({
    matchId,
    since: cursor.ball,
    chatSince: cursor.chat,
    commentarySince: cursor.commentary,
  })
  return `${API_URL.replace(/^http/, 'ws')}/ws?${query}`
}
