import { useCallback, useState } from 'react'
import { Lock } from 'lucide-react'
import { api, errorMessage, matchPath } from '../lib/api'
import { useRemote } from '../lib/useRemote'
import { Empty, ErrorState, FormMessage, Loading } from './States'

const BUCKETS = ['0-5', '6-10', '11+']

function status(prediction, game) {
  if (prediction.scored) return { text: `+${prediction.points} points`, kind: 'done' }
  const innings = game.innings[prediction.innings - 1]
  if (game.status === 'completed' || prediction.innings < game.currentInnings) {
    return { text: 'Over not played', kind: '' }
  }
  return prediction.over <= innings.oversStarted
    ? { text: 'Locked, being bowled', kind: 'locked' }
    : { text: 'Submitted', kind: '' }
}

function PredictForm({ match, game, taken, onSaved }) {
  const [pickedOver, setPickedOver] = useState(null)
  const [bucket, setBucket] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState({})

  const started = game.live.oversStarted
  const open = []
  for (let over = started + 1; over <= match.overs_limit; over += 1) {
    if (!taken.has(over)) open.push(over)
  }
  // An over that starts while it is picked is locked, so move on.
  const lockedPick = pickedOver !== null && pickedOver <= started
  const over = open.includes(pickedOver) ? pickedOver : open[0]

  if (game.status === 'completed') {
    return <Empty>The match is over, so predictions are closed.</Empty>
  }
  if (!open.length) {
    return <Empty>There are no more overs to predict in this innings.</Empty>
  }

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setMessage({})
    try {
      await api.post(matchPath(match.id, '/predictions'), {
        innings: game.currentInnings, over, bucket,
      })
      setMessage({ success: `Saved: ${bucket} runs in over ${over}.` })
      setBucket('')
      setPickedOver(null)
      onSaved()
    } catch (error) {
      setMessage({ error: errorMessage(error) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="panel-form">
      {started > 0 && (
        <p className="hint">
          <Lock size={14} aria-hidden="true" /> Overs 1 to {started} are locked
          because they have started.
        </p>
      )}
      <div className="field">
        <label htmlFor="over">Over to predict ({game.live.battingTeam})</label>
        <select id="over" value={over}
          onChange={(event) => setPickedOver(Number(event.target.value))}>
          {open.map((number) => <option key={number} value={number}>Over {number}</option>)}
        </select>
        {lockedPick && (
          <small role="status">Over {pickedOver} has started, so it is locked now.</small>
        )}
      </div>
      <fieldset className="field">
        <legend>Runs in the over</legend>
        <div className="buckets">
          {BUCKETS.map((name) => (
            <label key={name}>
              <input type="radio" name="bucket" value={name} required
                checked={bucket === name} onChange={() => setBucket(name)} />
              <span>{name}</span>
            </label>
          ))}
        </div>
        <small>Right: 10 points. Next to it: 3 points.</small>
      </fieldset>
      <FormMessage {...message} />
      <button className="button wide" type="submit" disabled={busy}>
        {busy ? 'Saving…' : 'Submit prediction'}
      </button>
    </form>
  )
}

export default function Predictions({ match, game, cycle, user }) {
  const isFan = user.role === 'fan'

  const fetcher = useCallback(async () => {
    const [mine, board] = await Promise.all([
      api.get(matchPath(match.id, '/predictions')),
      api.get(matchPath(match.id, '/leaderboard'), { params: { limit: 20 } }),
    ])
    return {
      cycle: mine.data.cycle,
      mine: mine.data.predictions,
      board: board.data.leaderboard,
    }
  }, [match.id])

  // Points are given when an over ends, so look again then.
  const oversDone = Math.floor(game.live.legalBalls / 6)
  const { data, error, reload } = useRemote(fetcher, {
    refreshKey: [cycle, game.currentInnings, game.status, oversDone].join(),
  })

  if (!data) {
    return error ? <ErrorState message={error} onRetry={reload} /> : <Loading />
  }

  // Until the next answer arrives, old predictions belong to the last replay.
  const mine = data.cycle === cycle ? data.mine : []
  const board = data.cycle === cycle ? data.board : []
  const taken = new Set(mine
    .filter((item) => item.innings === game.currentInnings)
    .map((item) => item.over))

  return (
    <>
      {isFan
        ? <PredictForm match={match} game={game} taken={taken} onSaved={reload} />
        : <p className="hint">Admins control the score, so only fans can predict.</p>}
      <FormMessage error={error} />

      {isFan && (
        <section>
          <h3>My predictions</h3>
          {mine.length === 0 ? <Empty>You have not predicted an over yet.</Empty> : (
            <ul className="prediction-list">
              {mine.toReversed().map((item) => {
                const { text, kind } = status(item, game)
                return (
                  <li key={item.id}>
                    <span>
                      <strong>Over {item.over}</strong>{' '}
                      <small>{game.innings[item.innings - 1].battingTeam}</small>
                    </span>
                    <span>{item.bucket} runs</span>
                    <span className={`tag ${kind}`}>{text}</span>
                  </li>
                )
              })}
            </ul>
          )}
        </section>
      )}

      <section>
        <h3>Leaderboard</h3>
        {board.length === 0 ? <Empty>Nobody has predicted yet. Be the first!</Empty> : (
          <div className="table-scroll">
            <table>
              <caption className="visually-hidden">Leaderboard</caption>
              <thead>
                <tr>
                  <th scope="col">Fan</th>
                  <th scope="col"><abbr title="Overs predicted">Overs</abbr></th>
                  <th scope="col"><abbr title="Exactly right">Exact</abbr></th>
                  <th scope="col">Points</th>
                </tr>
              </thead>
              <tbody>
                {board.map((row) => (
                  <tr key={row.user_id} className={row.user_id === user.id ? 'mine' : ''}>
                    <th scope="row">
                      {row.rank}. {row.name}{row.user_id === user.id && ' (you)'}
                    </th>
                    <td>{row.predictions}</td>
                    <td>{row.exact}</td>
                    <td><strong>{row.points}</strong></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  )
}
