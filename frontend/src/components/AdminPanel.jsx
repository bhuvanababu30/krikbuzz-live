import { useCallback, useRef, useState } from 'react'
import { Play, Square } from 'lucide-react'
import { api, errorMessage, matchPath } from '../lib/api'
import { focusLineups, isRegistered } from '../lib/lineups'
import { useRemote } from '../lib/useRemote'
import Lineups from './Lineups'
import RecordBall from './RecordBall'
import { ErrorState, FormMessage, Loading } from './States'

const CHECK_EVERY_MS = 5000
const STATUS = {
  none: 'Not simulated yet', running: 'Running', finished: 'Stopped',
  failed: 'Failed',
}

function Simulation({
  matchId, game, simulation, onChange, started, unsaved, checkLineups,
}) {
  const warning = useRef(null)
  const [balls, setBalls] = useState('')
  const [seconds, setSeconds] = useState(2)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState({})
  const running = simulation.status === 'running'
  const isDemo = matchId === 'demo'

  async function send(request, success) {
    setBusy(true)
    setMessage({})
    try {
      onChange((await request()).data)
      setMessage({ success })
    } catch (error) {
      setMessage({ error: errorMessage(error) })
    } finally {
      setBusy(false)
    }
  }

  // Without line-ups the server makes players up, so the admin is asked first.
  async function start(event) {
    event.preventDefault()
    if (unsaved) {
      setMessage({ error: 'Save or cancel your line-up changes first.' })
      return
    }
    if (!started) {
      setBusy(true)
      setMessage({})
      try {
        if (!isRegistered(await checkLineups())) {
          warning.current?.showModal()
          return
        }
      } catch (error) {
        setMessage({ error: errorMessage(error) })
        return
      } finally {
        setBusy(false)
      }
    }
    run()
  }

  function run() {
    send(() => api.post(matchPath(matchId, '/simulate'), {
      balls: balls ? Number(balls) : null,
      interval_seconds: Number(seconds),
    }), 'The simulation has started.')
  }

  return (
    <section>
      <h3>Match simulation</h3>
      <dl className="facts">
        <div>
          <dt>Simulation</dt>
          <dd><span className={`status ${running ? 'live' : ''}`}>
            {STATUS[simulation.status]}
          </span></dd>
        </div>
        <div><dt>Match</dt><dd>{game.status}</dd></div>
        {running && (
          <>
            <div><dt>One ball every</dt><dd>{simulation.interval_seconds} s</dd></div>
            <div><dt>Balls left</dt><dd>{simulation.balls_left ?? 'Until the end'}</dd></div>
          </>
        )}
      </dl>
      {simulation.error && <p className="message error">{simulation.error}</p>}

      {isDemo ? (
        <p className="hint">The demo match always runs, so it cannot be stopped.</p>
      ) : running ? (
        <button className="button danger" type="button" disabled={busy}
          onClick={() => send(() => api.delete(matchPath(matchId, '/simulate')),
            'The simulation has stopped.')}>
          <Square size={15} aria-hidden="true" /> {busy ? 'Stopping…' : 'Stop simulation'}
        </button>
      ) : game.status === 'completed' ? (
        <p className="hint">This match is over, so it cannot be simulated.</p>
      ) : (
        <form onSubmit={start} className="form-grid">
          <div className="field">
            <label htmlFor="sim-balls">Number of balls</label>
            <input id="sim-balls" type="number" min={1} max={1000} value={balls}
              placeholder="Until the match ends"
              onChange={(event) => setBalls(event.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="sim-interval">Seconds between balls</label>
            <input id="sim-interval" type="number" min={0.2} max={10} step={0.1}
              required value={seconds}
              onChange={(event) => setSeconds(event.target.value)} />
          </div>
          <button className="button" type="submit" disabled={busy}>
            <Play size={15} aria-hidden="true" /> {busy ? 'Starting…' : 'Start simulation'}
          </button>
        </form>
      )}
      <dialog ref={warning} className="warning" aria-labelledby="warning-title"
        aria-describedby="warning-text">
        <h3 id="warning-title">This match has no line-ups</h3>
        <div id="warning-text">
          <p>If you continue, placeholder players such as “Player 1” are
            created automatically for both teams.</p>
          <p>Once the first delivery is recorded, the line-ups cannot be
            changed.</p>
          <p>To use real player names, register the line-ups first.</p>
        </div>
        <div className="actions">
          <button className="button" type="button" onClick={() => {
            warning.current.close()
            focusLineups()
          }}>
            Register line-ups
          </button>
          <button className="button secondary" type="button" onClick={() => {
            warning.current.close()
            run()
          }}>
            Continue with placeholder players
          </button>
        </div>
      </dialog>
      <FormMessage {...message} />
    </section>
  )
}

// The server also checks that the user is an admin, on every request.
export default function AdminPanel({
  match, game, started, lineupDraft, onLineupDraft,
}) {
  const fetcher = useCallback(async () => {
    try {
      return (await api.get(matchPath(match.id, '/simulate'))).data
    } catch (error) {
      if (error.response?.status === 404) return { status: 'none' }
      throw error
    }
  }, [match.id])
  const { data: simulation, error, reload, setData } = useRemote(
    fetcher, { refreshKey: game.status, everyMs: CHECK_EVERY_MS })

  const fetchLineups = useCallback(
    async () => (await api.get(matchPath(match.id, '/lineups'))).data,
    [match.id])
  const lineups = useRemote(
    fetchLineups, { refreshKey: `${simulation?.status} ${started}` })

  if (!simulation || !lineups.data) {
    const problem = error || lineups.error
    return problem ? <ErrorState message={problem} onRetry={() => {
      reload()
      lineups.reload()
    }} /> : <Loading />
  }

  const lockedReason =
    match.id === 'demo' ? 'The demo match has its own players.'
      : started ? 'The first ball has been bowled, so the line-ups cannot change.'
        : simulation.status === 'running' ? 'The line-ups cannot change while the simulator is running.'
          : game.status === 'completed' ? 'This match is over.' : ''
  return (
    <>
      <FormMessage error={error || lineups.error} />
      <Lineups match={match} saved={lineups.data} lockedReason={lockedReason}
        draft={lineupDraft} onDraft={onLineupDraft}
        onSaved={(data) => {
          lineups.setData(data)
          onLineupDraft(null)
        }} />
      <Simulation matchId={match.id} game={game} simulation={simulation}
        onChange={setData} started={started}
        unsaved={!lockedReason && lineupDraft !== null && isRegistered(lineups.data)}
        checkLineups={async () => {
          const data = await fetchLineups()
          lineups.setData(data)
          return data
        }} />
      <section>
        <h3>Record a delivery</h3>
        {simulation.status === 'running' ? (
          <p className="hint">The simulator is scoring this match. Stop it to score by hand.</p>
        ) : game.status === 'completed' ? (
          <p className="hint">This match is over.</p>
        ) : (
          <RecordBall matchId={match.id} game={game} />
        )}
      </section>
    </>
  )
}
