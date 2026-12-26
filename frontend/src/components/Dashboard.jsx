import { useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { api } from '../lib/api'
import { useRemote } from '../lib/useRemote'
import CreateMatch from './CreateMatch'
import MatchCentre from './MatchCentre'
import { Empty, ErrorState, FormMessage, Loading } from './States'

const LIST_EVERY_MS = 30000
const fetchMatches = async () => (await api.get('/matches')).data

const matchInAddress = () =>
  new URLSearchParams(window.location.hash.slice(1)).get('match')

// The demo is always live, so it is the best thing to open first.
const firstChoice = (matches) =>
  matches.find((match) => match.id === 'demo') ||
  matches.find((match) => match.status === 'live') || matches[0]

// Kept in the address, so a reload or a shared link opens the same match.
function choose(id) {
  window.location.hash = new URLSearchParams({ match: id })
}

export default function Dashboard({ user }) {
  const { data: matches, error, reload } = useRemote(
    fetchMatches, { everyMs: LIST_EVERY_MS })
  const [refreshing, setRefreshing] = useState(false)
  const [chosenId, setChosenId] = useState(matchInAddress)
  const [createdId, setCreatedId] = useState('')
  const isAdmin = user.role === 'admin'

  async function refresh() {
    setRefreshing(true)
    await reload()
    setRefreshing(false)
  }

  useEffect(() => {
    const follow = () => setChosenId(matchInAddress())
    window.addEventListener('hashchange', follow)
    return () => window.removeEventListener('hashchange', follow)
  }, [])

  if (!matches) {
    return error ? <ErrorState message={error} onRetry={refresh} />
      : <Loading text="Loading matches…" />
  }

  const selected = matches.find((match) => match.id === chosenId) ||
    firstChoice(matches)

  return (
    <div className="dashboard">
      <section aria-labelledby="matches-title">
        <div className="section-heading">
          <h2 id="matches-title">Matches</h2>
          <button className="button secondary small" type="button"
            onClick={refresh} disabled={refreshing}>
            <RefreshCw size={14} aria-hidden="true" /> Refresh
          </button>
        </div>
        <FormMessage error={error} />
        {matches.length === 0 ? (
          <Empty>
            {isAdmin ? 'There are no matches yet. Create the first one below.'
              : 'There are no matches yet. Please come back soon.'}
          </Empty>
        ) : (
          <ul className="match-strip">
            {matches.map((match) => (
              <li key={match.id}>
                <button type="button" className="match-chip"
                  aria-current={match.id === selected.id ? 'true' : undefined}
                  onClick={() => choose(match.id)}>
                  <span className={`status ${match.status}`}>{match.status}</span>
                  <strong>{match.team1} v {match.team2}</strong>
                  <small>{match.id} · {match.overs_limit} overs</small>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {isAdmin && (
        <CreateMatch onCreated={async (match) => {
          setCreatedId(match.id)
          await reload()
          choose(match.id)
        }} />
      )}
      {selected && <MatchCentre key={selected.id} match={selected} user={user}
        justCreated={selected.id === createdId} />}
    </div>
  )
}
