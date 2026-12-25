import { useState } from 'react'
import { Trophy } from 'lucide-react'
import { api, errorMessage } from '../lib/api'
import { FormMessage } from './States'

export default function AuthPage({ notice, onLogin }) {
  const [isSignup, setIsSignup] = useState(false)
  const [form, setForm] = useState({ name: '', email: '', password: '' })
  const [error, setError] = useState(notice)
  const [busy, setBusy] = useState(false)

  const change = (event) =>
    setForm({ ...form, [event.target.name]: event.target.value })

  function switchMode() {
    setIsSignup(!isSignup)
    setError('')
  }

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const { name, email, password } = form
    try {
      const { data } = isSignup
        ? await api.post('/auth/signup', { name, email, password })
        : await api.post('/auth/login', { email, password })
      onLogin(data)
    } catch (err) {
      setError(errorMessage(err))
      setBusy(false)
    }
  }

  return (
    <main className="auth-page">
      <div className="auth-card">
        <span className="auth-icon"><Trophy size={30} aria-hidden="true" /></span>
        <h1>Krikbuzz Live</h1>
        <p className="auth-subtitle">
          {isSignup
            ? 'Create a fan account to predict, chat and ask questions.'
            : 'Log in to follow every ball live.'}
        </p>

        <form onSubmit={submit}>
          {isSignup && (
            <div className="field">
              <label htmlFor="name">Name</label>
              <input id="name" name="name" autoComplete="name" required
                minLength={2} maxLength={100} value={form.name} onChange={change} />
            </div>
          )}
          <div className="field">
            <label htmlFor="email">Email address</label>
            <input id="email" name="email" type="email" autoComplete="email"
              required value={form.email} onChange={change} />
          </div>
          <div className="field">
            <label htmlFor="password">Password</label>
            <input id="password" name="password" type="password" required
              autoComplete={isSignup ? 'new-password' : 'current-password'}
              minLength={isSignup ? 8 : undefined}
              aria-describedby={isSignup ? 'password-help' : undefined}
              value={form.password} onChange={change} />
            {isSignup && <small id="password-help">At least 8 characters.</small>}
          </div>
          <FormMessage error={error} />
          <button className="button wide" type="submit" disabled={busy}>
            {busy ? 'Please wait…' : isSignup ? 'Create account' : 'Log in'}
          </button>
        </form>

        <p className="auth-switch">
          {isSignup ? 'Already have an account?' : 'New here?'}{' '}
          <button className="link-button" type="button" onClick={switchMode}>
            {isSignup ? 'Log in' : 'Create an account'}
          </button>
        </p>
      </div>
    </main>
  )
}
