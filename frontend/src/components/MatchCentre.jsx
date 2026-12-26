import { useMemo, useState, useSyncExternalStore } from 'react'
import {
  CircleHelp, List, MessageCircle, Settings, Table, Target,
} from 'lucide-react'
import { announcement, readMatch } from '../lib/cricket'
import { useMatchFeed } from '../lib/useMatchFeed'
import AdminPanel from './AdminPanel'
import AskMatch from './AskMatch'
import BallFeed from './BallFeed'
import Chat from './Chat'
import Predictions from './Predictions'
import Scoreboard from './Scoreboard'
import Scorecard from './Scorecard'
import { ErrorState, Loading } from './States'
import Tabs from './Tabs'

const WIDE = '(min-width: 1000px)'
const subscribe = (onChange) => {
  const query = window.matchMedia(WIDE)
  query.addEventListener('change', onChange)
  return () => query.removeEventListener('change', onChange)
}

// `justCreated` opens the Manage tab, where the line-ups are entered.
export default function MatchCentre({ match, user, justCreated }) {
  const feed = useMatchFeed(match.id)
  const isWide = useSyncExternalStore(
    subscribe, () => window.matchMedia(WIDE).matches)
  // Kept here, so turning a tablet does not lose half-entered line-ups.
  const [lineupDraft, setLineupDraft] = useState(null)
  const { team1, team2, overs_limit: oversLimit } = match
  const { balls, summary } = feed

  const game = useMemo(
    () => readMatch({ balls, summary, teams: [team1, team2], oversLimit }),
    [balls, summary, team1, team2, oversLimit])

  if (feed.phase === 'loading') return <Loading text="Loading the match…" />
  if (feed.phase === 'failed') {
    return <ErrorState message={feed.error} onRetry={feed.reload} />
  }

  const following = [
    { key: 'feed', title: 'Ball by ball', icon: List,
      content: <BallFeed game={game} /> },
    { key: 'card', title: 'Scorecard', icon: Table,
      content: <Scorecard game={game} /> },
  ]
  if (user.role === 'admin') {
    following.push({
      key: 'manage', title: 'Manage', icon: Settings,
      content: <AdminPanel match={match} game={game}
        started={balls.length > 0} lineupDraft={lineupDraft}
        onLineupDraft={setLineupDraft} />,
    })
  }
  const first = justCreated && user.role === 'admin' ? 'manage' : undefined
  const joining = [
    { key: 'chat', title: 'Chat', icon: MessageCircle,
      content: <Chat matchId={match.id} user={user} messages={feed.chat}
        onSent={feed.addOwnChat} /> },
    { key: 'predict', title: 'Predict', icon: Target,
      content: <Predictions match={match} game={game} cycle={feed.cycle}
        user={user} /> },
    { key: 'ask', title: 'Ask', icon: CircleHelp,
      content: <AskMatch matchId={match.id} /> },
  ]

  return (
    <section aria-label={`${team1} v ${team2}`}>
      <Scoreboard match={match} game={game} cycle={feed.cycle}
        connection={feed.connection} />
      <p className="visually-hidden" aria-live="polite">
        {announcement(game.live)} {game.result}
      </p>
      {isWide ? (
        <div className="columns">
          <Tabs label="Follow the match" tabs={following} first={first} />
          <Tabs label="Join in" tabs={joining} />
        </div>
      ) : (
        <Tabs label="Match" tabs={[...following, ...joining]} first={first} />
      )}
    </section>
  )
}
