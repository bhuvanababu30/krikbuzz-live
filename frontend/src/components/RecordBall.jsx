import { useState } from 'react'
import { api, errorMessage, matchPath } from '../lib/api'
import { FormMessage } from './States'

const DISMISSALS = [
  'Bowled', 'Caught', 'Caught and bowled', 'LBW', 'Stumped', 'Hit wicket',
  'Run out', 'Obstructing the field',
]
const EITHER_BATTER = ['Run out', 'Obstructing the field']
const EXTRAS = {
  '': 'None', wide: 'Wide', no_ball: 'No-ball', bye: 'Bye', leg_bye: 'Leg-bye',
}
const EXTRAS_HELP = {
  wide: 'Runs on top of the 1 run for the wide.',
  no_ball: 'Runs on top of the 1 run for the no-ball, not off the bat.',
  bye: 'How many byes were run.',
  leg_bye: 'How many leg-byes were run.',
}
const BLANK = {
  runs: 0, extraType: '', extras: 0, isWicket: false, dismissal: 'Bowled',
  dismissed: '', commentary: '',
}

export default function RecordBall({ matchId, game }) {
  // Empty means "use the player the last ball suggests".
  const [names, setNames] = useState({})
  const [ball, setBall] = useState(BLANK)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState({})

  const { live } = game
  const newOver = live.legalBalls % 6 === 0
  const batter = names.batter ?? live.striker ?? ''
  const nonStriker = names.nonStriker ?? live.nonStriker ?? ''
  const bowler = names.bowler ?? (newOver ? '' : live.bowler) ?? ''
  const noBatRuns = ['wide', 'bye', 'leg_bye'].includes(ball.extraType)
  const eitherBatter = EITHER_BATTER.includes(ball.dismissal)

  const set = (fields) => setBall({ ...ball, ...fields })
  const nameField = (key, label, value, required = true) => (
    <div className="field">
      <label htmlFor={`ball-${key}`}>{label}</label>
      <input id={`ball-${key}`} value={value} required={required} maxLength={100}
        autoComplete="off"
        onChange={(event) => setNames({ ...names, [key]: event.target.value })} />
    </div>
  )

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setMessage({})
    try {
      await api.post(matchPath(matchId, '/balls'), {
        innings: game.currentInnings,
        batter: batter.trim(),
        non_striker: nonStriker.trim() || null,
        bowler: bowler.trim(),
        runs_batter: noBatRuns ? 0 : ball.runs,
        extras: ball.extraType ? Number(ball.extras) : 0,
        extra_type: ball.extraType || null,
        is_wicket: ball.isWicket,
        dismissal: ball.isWicket ? ball.dismissal : null,
        dismissed_player: ball.isWicket && eitherBatter
          ? ball.dismissed || null : null,
        commentary: ball.commentary.trim() || null,
      })
      // The live feed brings the new score, and with it the next batters.
      setMessage({ success: 'Delivery recorded.' })
      setBall(BLANK)
      setNames({})
    } catch (error) {
      setMessage({ error: errorMessage(error) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="panel-form">
      <p className="hint">{live.battingTeam} batting, innings {game.currentInnings}.</p>
      <div className="form-grid">
        {nameField('batter', 'Batter on strike', batter)}
        {nameField('nonStriker', 'Non-striker', nonStriker, false)}
        {nameField('bowler', 'Bowler', bowler)}
        <div className="field">
          <label htmlFor="extra-type">Extra</label>
          <select id="extra-type" value={ball.extraType}
            onChange={(event) => set({
              extraType: event.target.value,
              extras: ['bye', 'leg_bye'].includes(event.target.value) ? 1 : 0,
            })}>
            {Object.entries(EXTRAS).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </div>
        {ball.extraType && (
          <div className="field">
            <label htmlFor="extras">Extra runs</label>
            <input id="extras" type="number" min={0} max={6} required
              aria-describedby="extras-help" value={ball.extras}
              onChange={(event) => set({ extras: event.target.value })} />
            <small id="extras-help">{EXTRAS_HELP[ball.extraType]}</small>
          </div>
        )}
      </div>

      <fieldset className="field" disabled={noBatRuns}>
        <legend>Runs off the bat</legend>
        <div className="buckets runs">
          {[0, 1, 2, 3, 4, 5, 6].map((runs) => (
            <label key={runs}>
              <input type="radio" name="runs" checked={!noBatRuns && ball.runs === runs}
                onChange={() => set({ runs })} />
              <span>{runs}</span>
            </label>
          ))}
        </div>
      </fieldset>

      <label className="check">
        <input type="checkbox" checked={ball.isWicket}
          onChange={(event) => set({ isWicket: event.target.checked })} />
        Wicket
      </label>
      {ball.isWicket && (
        <div className="form-grid">
          <div className="field">
            <label htmlFor="dismissal">How out</label>
            <select id="dismissal" value={ball.dismissal}
              onChange={(event) => set({ dismissal: event.target.value })}>
              {DISMISSALS.map((name) => <option key={name}>{name}</option>)}
            </select>
          </div>
          {eitherBatter && (
            <div className="field">
              <label htmlFor="dismissed">Who is out</label>
              <select id="dismissed" value={ball.dismissed}
                onChange={(event) => set({ dismissed: event.target.value })}>
                <option value="">Not known</option>
                {[batter, nonStriker].filter(Boolean).map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </div>
          )}
        </div>
      )}

      <div className="field">
        <label htmlFor="commentary">Commentary (optional)</label>
        <input id="commentary" maxLength={1000} value={ball.commentary}
          autoComplete="off"
          onChange={(event) => set({ commentary: event.target.value })} />
      </div>
      <FormMessage {...message} />
      <button className="button wide" type="submit" disabled={busy}>
        {busy ? 'Saving…' : 'Record delivery'}
      </button>
    </form>
  )
}
