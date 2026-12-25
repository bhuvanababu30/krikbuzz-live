import { useCallback, useEffect, useState } from 'react'
import { LogOut, Trophy } from 'lucide-react'
import AuthPage from './components/AuthPage'
import Dashboard from './components/Dashboard'
import { ErrorState, Loading } from './components/States'
import {
  api, clearToken, errorMessage, getToken, onTokenChange, saveToken,
  setUnauthorizedHandler, tokenExpiry,
} from './lib/api'
import './App.css'

const EXPIRED = 'Your session has ended. Please log in again.'

export default function App() {
  const [user, setUser] = useState(null)
  const [checking, setChecking] = useState(() => Boolean(getToken()))
  const [checkError, setCheckError] = useState('')
  const [notice, setNotice] = useState('')

  const logout = useCallback((message = '') => {
    clearToken()
    setUser(null)
    setChecking(false)
    setCheckError('')
    setNotice(message)
  }, [])

  const checkSession = useCallback(() => api.get('/auth/me').then(
    ({ data }) => {
      setUser(data)
      setCheckError('')
      setChecking(false)
    },
    (error) => {
      // A refused token is handled below. If the server cannot be reached,
      // the login may still be good, so keep it.
      if (error.response?.status !== 401) setCheckError(errorMessage(error))
      setChecking(false)
    }
  ), [])

  useEffect(() => {
    setUnauthorizedHandler(() => logout(EXPIRED))
    if (getToken()) checkSession()
    // Another tab logged in, out, or as somebody else.
    return onTokenChange(() => window.location.reload())
  }, [checkSession, logout])

  // Leave when the token runs out, even if nothing is being requested.
  useEffect(() => {
    const expires = user && tokenExpiry(getToken())
    if (!expires) return undefined
    // Browsers cannot time more than about 24 days.
    const wait = Math.min(Math.max(expires - Date.now(), 0), 2 ** 31 - 1)
    const timer = setTimeout(() => {
      if (Date.now() >= expires) logout(EXPIRED)
    }, wait)
    return () => clearTimeout(timer)
  }, [user, logout])

  function handleLogin({ token, user: loggedIn }) {
    saveToken(token)
    setNotice('')
    setUser(loggedIn)
  }

  if (checking) return <main className="full-page"><Loading text="Signing you in…" /></main>
  if (checkError) {
    return (
      <main className="full-page">
        <ErrorState message={checkError} onRetry={checkSession} />
      </main>
    )
  }
  if (!user) return <AuthPage notice={notice} onLogin={handleLogin} />

  return (
    <div className="app">
      <a className="skip-link" href="#main">Skip to the match</a>
      <header className="topbar">
        <div className="brand">
          <span className="brand-icon"><Trophy size={20} aria-hidden="true" /></span>
          <span>Krikbuzz Live</span>
        </div>
        <div className="topbar-user">
          <span className="user-name">{user.name}</span>
          <span className="role-badge">{user.role === 'admin' ? 'Admin' : 'Fan'}</span>
          <button className="ghost-button" type="button" onClick={() => logout()}>
            <LogOut size={16} aria-hidden="true" /> Log out
          </button>
        </div>
      </header>
      <main id="main" tabIndex={-1}>
        <Dashboard user={user} />
      </main>
      <footer className="footer">© 2026 Krikbuzz Live</footer>
    </div>
  )
}
