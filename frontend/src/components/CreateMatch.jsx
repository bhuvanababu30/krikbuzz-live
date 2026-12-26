import { useState } from 'react'
import { api, errorMessage } from '../lib/api'
import { FormMessage } from './States'

const BLANK = { id: '', team1: '', team2: '', overs_limit: 20 }

export default function CreateMatch({ onCreated }) {
  const [form, setForm] = useState(BLANK)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState({})
  const change = (event) =>
    setForm({ ...form, [event.target.name]: event.target.value })

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setMessage({})
    try {
      const { data } = await api.post('/matches', {
        ...form, overs_limit: Number(form.overs_limit),
      })
      setMessage({ success: `${data.team1} v ${data.team2} is ready. ` +
        'Enter its line-ups under Manage, before the first ball.' })
      setForm(BLANK)
      await onCreated(data)
    } catch (error) {
      setMessage({ error: errorMessage(error) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <details className="card create-match">
      <summary>Create a match</summary>
      <form onSubmit={submit} className="form-grid">
        <div className="field">
          <label htmlFor="match-id">Match ID</label>
          <input id="match-id" name="id" required maxLength={50}
            pattern="[A-Za-z0-9_\-]+" title="Letters, numbers, - and _ only"
            placeholder="FINAL_2026" value={form.id} onChange={change} />
        </div>
        <div className="field">
          <label htmlFor="team1">Team batting first</label>
          <input id="team1" name="team1" required minLength={2} maxLength={100}
            value={form.team1} onChange={change} />
        </div>
        <div className="field">
          <label htmlFor="team2">Team batting second</label>
          <input id="team2" name="team2" required minLength={2} maxLength={100}
            value={form.team2} onChange={change} />
        </div>
        <div className="field">
          <label htmlFor="overs-limit">Overs a side</label>
          <input id="overs-limit" name="overs_limit" type="number" required
            min={1} max={50} value={form.overs_limit} onChange={change} />
        </div>
        <button className="button" type="submit" disabled={busy}>
          {busy ? 'Creating…' : 'Create match'}
        </button>
      </form>
      <FormMessage {...message} />
    </details>
  )
}
