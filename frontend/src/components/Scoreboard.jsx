import { Radio, WifiOff } from 'lucide-react'
import { ballMark, plural } from '../lib/cricket'

const CONNECTION = {
  live: 'Live updates on',
  connecting: 'Connecting…',
  reconnecting: 'Connection lost. Reconnecting…',
}

function Batter({ innings, name, onStrike }) {
  const batter = innings.batting.find((item) => item.name === name)
  return (
    <span>
      <strong>{name}{onStrike && <span title="On strike">*</span>}</strong>
      {onStrike && <span className="visually-hidden"> on strike</span>}
      {' '}{batter?.runs ?? 0} <small>({batter?.balls ?? 0})</small>
    </span>
  )
}

function situation(game) {
  if (game.result) return game.result
  if (game.status === 'upcoming') return 'The match has not started yet.'
  if (game.chase) {
    const { runs, balls } = game.chase
    const rate = balls ? ` · required rate ${((runs / balls) * 6).toFixed(2)}` : ''
    return `${game.live.battingTeam} need ${plural(runs, 'run')} from ${plural(balls, 'ball')}${rate}`
  }
  return `${game.live.battingTeam} are batting first.`
}

export default function Scoreboard({ match, game, cycle, connection }) {
  const { live, innings: [first] } = game
  const bowler = live.bowling.find((item) => item.name === live.bowler)
  const batting = [live.striker, live.nonStriker].filter(Boolean)
  const playing = game.status === 'live'

  return (
    <div className="scoreboard">
      <div className="scoreboard-top">
        <span className={`status ${game.status}`}>{game.status}</span>
        <span>{match.overs_limit} overs a side{cycle > 1 && ` · Replay ${cycle}`}</span>
        <span className={`connection ${connection}`} role="status">
          {connection === 'reconnecting'
            ? <WifiOff size={14} aria-hidden="true" />
            : <Radio size={14} aria-hidden="true" />}
          {CONNECTION[connection]}
        </span>
      </div>

      <div className="score-line">
        <div>
          <h1>{live.battingTeam}</h1>
          <p className="score" data-testid="score">
            {live.runs}/{live.wickets} <small>({live.overs} ov)</small>
          </p>
        </div>
        <div className="other-team">
          <h2>{live.bowlingTeam}</h2>
          <p>
            {game.currentInnings === 2
              ? `${first.runs}/${first.wickets} (${first.overs} ov)`
              : playing ? 'Bowling' : 'Yet to bat'}
          </p>
        </div>
      </div>

      <p className="situation" data-testid="situation">{situation(game)}</p>

      <dl className="score-facts">
        <div><dt>Run rate</dt><dd>{live.runRate}</dd></div>
        <div><dt>Target</dt><dd>{game.target ?? '–'}</dd></div>
        <div><dt>Extras</dt><dd>{live.extras}</dd></div>
        <div><dt>Innings</dt><dd>{game.currentInnings} of 2</dd></div>
      </dl>

      {playing && live.balls.length > 0 && (
        <div className="at-the-crease">
          <p>
            {batting.map((name) => (
              <Batter key={name} innings={live} name={name}
                onStrike={name === live.striker} />
            ))}
            {batting.length < 2 && live.lastOver.at(-1).is_wicket &&
              <span>New batter due</span>}
          </p>
          {bowler && (
            <p>
              <span>
                <strong>{bowler.name}</strong> {bowler.wickets}/{bowler.runs}{' '}
                <small>({bowler.overs})</small>
              </span>
            </p>
          )}
          <p className="this-over">
            <span>Over {live.oversStarted}</span>
            {live.lastOver.map((ball) => (
              <span key={ball.seq}
                className={`mark ${ball.is_wicket ? 'wicket' : ball.runs_batter >= 4 ? 'boundary' : ''}`}>
                {ballMark(ball)}
              </span>
            ))}
          </p>
        </div>
      )}
    </div>
  )
}
