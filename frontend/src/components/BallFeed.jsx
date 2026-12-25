import { Sparkles } from 'lucide-react'
import { ballMark, eventLabel } from '../lib/cricket'
import InningsPicker from './InningsPicker'
import { Empty } from './States'

function Ball({ ball }) {
  const kind = ball.is_wicket ? 'wicket' : ball.runs_batter >= 4 ? 'boundary' : ''
  return (
    <li className="ball">
      <span className="ball-over">{ball.over_number}.{ball.ball_in_over}</span>
      <div>
        <p className="ball-title">
          <strong>{eventLabel(ball)}</strong>
          {ball.free_hit && <span className="tag">Free hit</span>}
          {ball.commentary_source === 'ai' && (
            <span className="tag ai" title="Written by AI from the recorded ball">
              <Sparkles size={11} aria-hidden="true" /> AI
            </span>
          )}
        </p>
        <p>{ball.commentary || `${ball.bowler} to ${ball.batter}.`}</p>
        <small>{ball.bowler} to {ball.batter}</small>
      </div>
      <span className={`mark ${kind}`} aria-hidden="true">{ballMark(ball)}</span>
    </li>
  )
}

export default function BallFeed({ game }) {
  return (
    <InningsPicker game={game}>
      {(innings) => innings.balls.length === 0 ? (
        <Empty>No balls have been bowled in this innings yet.</Empty>
      ) : (
        <ol className="ball-list" reversed tabIndex={0}
          aria-label={`${innings.battingTeam} innings, newest ball first`}>
          {innings.balls.toReversed().map((ball) => <Ball key={ball.seq} ball={ball} />)}
        </ol>
      )}
    </InningsPicker>
  )
}
