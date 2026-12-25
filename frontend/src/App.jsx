import { useEffect, useState } from 'react'
import axios from 'axios'
import {
  Activity, Bell, ChevronDown, CircleUserRound, LayoutDashboard, LogOut, Menu, RefreshCw, ShieldCheck, Trophy, Users, X, Radio, CircleDot,
} from 'lucide-react'
import './App.css'

const API_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'

function getErrorMessage(error) {
  const detail = error.response?.data?.detail

  // Validation errors (HTTP 422) arrive as a list of problems.
  if (Array.isArray(detail)) {
    return detail
      .map((item) => item.msg.replace(/^Value error, /, ''))
      .join('. ')
  }

  return detail || error.message || 'Something went wrong.'
}


function ScorecardSection({ battingStats, bowlingStats, loading, error }) {
  const tableStyle = {
    width: '100%',
    borderCollapse: 'collapse',
    minWidth: '520px',
    fontSize: '13px',
  }

  const cellStyle = {
    padding: '12px 10px',
    borderBottom: '1px solid #edf0f5',
    textAlign: 'left',
    whiteSpace: 'nowrap',
  }

  const headingStyle = {
    color: '#667085',
    fontSize: '12px',
    fontWeight: 600,
    background: '#f8fafc',
  }

  return (
    <section
      style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 420px), 1fr))',
        gap: '18px',
        marginTop: '20px',
        marginBottom: '20px',
      }}
    >
      <div className="commentary-card">
        <div className="commentary-heading">
          <h3>Batting Scorecard</h3>
          <span>{battingStats.length} batter(s)</span>
        </div>

        {loading ? (
          <p className="empty-commentary">Loading batting statistics...</p>
        ) : error ? (
          <p className="error-message">{error}</p>
        ) : battingStats.length === 0 ? (
          <p className="empty-commentary">No batting data available for this innings.</p>
        ) : (
          <div style={{ width: '100%', overflowX: 'auto' }}>
            <table style={tableStyle}>
              <thead>
                <tr style={headingStyle}>
                  <th style={cellStyle}>Batter</th>
                  <th style={cellStyle}>R</th>
                  <th style={cellStyle}>B</th>
                  <th style={cellStyle}>4s</th>
                  <th style={cellStyle}>6s</th>
                  <th style={cellStyle}>SR</th>
                </tr>
              </thead>
              <tbody>
                {battingStats.map((player) => (
                  <tr key={player.batter}>
                    <td style={{ ...cellStyle, fontWeight: 600 }}>{player.batter}</td>
                    <td style={cellStyle}>{player.runs}</td>
                    <td style={cellStyle}>{player.balls_faced}</td>
                    <td style={cellStyle}>{player.fours}</td>
                    <td style={cellStyle}>{player.sixes}</td>
                    <td style={cellStyle}>{Number(player.strike_rate || 0).toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="commentary-card">
        <div className="commentary-heading">
          <h3>Bowling Scorecard</h3>
          <span>{bowlingStats.length} bowler(s)</span>
        </div>

        {loading ? (
          <p className="empty-commentary">Loading bowling statistics...</p>
        ) : error ? (
          <p className="error-message">{error}</p>
        ) : bowlingStats.length === 0 ? (
          <p className="empty-commentary">No bowling data available for this innings.</p>
        ) : (
          <div style={{ width: '100%', overflowX: 'auto' }}>
            <table style={tableStyle}>
              <thead>
                <tr style={headingStyle}>
                  <th style={cellStyle}>Bowler</th>
                  <th style={cellStyle}>O</th>
                  <th style={cellStyle}>R</th>
                  <th style={cellStyle}>W</th>
                  <th style={cellStyle}>WD</th>
                  <th style={cellStyle}>NB</th>
                  <th style={cellStyle}>Econ</th>
                </tr>
              </thead>
              <tbody>
                {bowlingStats.map((player) => (
                  <tr key={player.bowler}>
                    <td style={{ ...cellStyle, fontWeight: 600 }}>{player.bowler}</td>
                    <td style={cellStyle}>{player.overs}</td>
                    <td style={cellStyle}>{player.runs_conceded}</td>
                    <td style={cellStyle}>{player.wickets}</td>
                    <td style={cellStyle}>{player.wides}</td>
                    <td style={cellStyle}>{player.no_balls}</td>
                    <td style={cellStyle}>{Number(player.economy || 0).toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  )
}

// Shows the target while a chase is on, and the result once it is over.
function MatchSituation({ summary }) {
  if (!summary) return null

  let text = ''
  if (summary.result) {
    text = summary.result
  } else if (summary.target) {
    text = `Target ${summary.target}: need ${summary.runs_required} from ${summary.balls_remaining} balls`
  }

  return text ? <p className="match-situation" role="status">{text}</p> : null
}

function App() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [user, setUser] = useState(null)

  const [matches, setMatches] = useState([])
  const [selectedMatchId, setSelectedMatchId] = useState('')
  const [innings, setInnings] = useState(1)

  const [score, setScore] = useState(null)
  const [commentary, setCommentary] = useState([])
  const [summary, setSummary] = useState(null)

  const [battingStats, setBattingStats] = useState([])
  const [bowlingStats, setBowlingStats] = useState([])
  const [scorecardLoading, setScorecardLoading] = useState(false)
  const [scorecardError, setScorecardError] = useState('')
  const [scorecardRefresh, setScorecardRefresh] = useState(0)

  const [batter, setBatter] = useState('')
  const [bowler, setBowler] = useState('')
  const [runs, setRuns] = useState(0)

  const [extraType, setExtraType] = useState('none')
  const [extras, setExtras] = useState(0)

  const [isWicket, setIsWicket] = useState(false)
  const [dismissal, setDismissal] = useState('Bowled')
  const [commentaryText, setCommentaryText] = useState('')

  const [loading, setLoading] = useState(false)
  const [scoreLoading, setScoreLoading] = useState(false)
  const [savingBall, setSavingBall] = useState(false)
  const [error, setError] = useState('')
  const [scoringError, setScoringError] = useState('')
  const [successMessage, setSuccessMessage] = useState('')
  const [sidebarOpen, setSidebarOpen] = useState(false)

  const selectedMatch = matches.find(
    (match) => match.id === selectedMatchId
  )

  const liveMatches = matches.filter(
    (match) => match.status?.toLowerCase() === 'live'
  )

  // Keep the open match in the admin list, even after its last ball.
  const scoringMatches = matches.filter(
    (match) => match.status?.toLowerCase() === 'live' ||
      match.id === selectedMatchId
  )
  const matchIsOver = selectedMatch?.status?.toLowerCase() === 'completed'

  const completedMatches = matches.filter(
    (match) => match.status?.toLowerCase() === 'completed'
  )

  // Fetch all matches for the logged-in user.
  async function fetchMatches(token) {
    const response = await axios.get(`${API_URL}/api/matches`, {
      headers: { Authorization: `Bearer ${token}` },
    })

    const matchList = response.data
    setMatches(matchList)

    const firstLiveMatch = matchList.find(
      (match) => match.status?.toLowerCase() === 'live'
    )

    if (firstLiveMatch) {
      setSelectedMatchId((current) => current || firstLiveMatch.id)
      setInnings(firstLiveMatch.current_innings || 1)
    } else if (matchList.length > 0) {
      setSelectedMatchId((current) => current || matchList[0].id)
    } else {
      setSelectedMatchId('')
    }

    return matchList
  }

  async function refreshMatches() {
    const token = localStorage.getItem('krikbuzz_token')
    if (!token) return

    setLoading(true)
    setError('')

    try {
      await fetchMatches(token)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  // Fetch score and commentary for the selected match and innings.
  async function loadLiveData(matchId, selectedInnings, token) {
    const headers = {
      Authorization: `Bearer ${token}`,
    }

    const [scoreResponse, commentaryResponse, summaryResponse] = await Promise.all([
      axios.get(
        `${API_URL}/api/matches/${matchId}/score?innings=${selectedInnings}`,
        { headers }
      ),
      axios.get(
        `${API_URL}/api/matches/${matchId}/commentary?innings=${selectedInnings}`,
        { headers }
      ),
      axios.get(`${API_URL}/api/matches/${matchId}/summary`, { headers }),
    ])

    setScore(scoreResponse.data)
    setCommentary(commentaryResponse.data)
    setSummary(summaryResponse.data)

    return summaryResponse.data
  }

  // A delivery can end the innings or the match, so follow the server.
  function followMatch(latest) {
    setMatches((current) => current.map((match) => (
      match.id === latest.match_id
        ? {
            ...match,
            status: latest.status,
            current_innings: latest.current_innings,
            cycle: latest.cycle,
          }
        : match
    )))
    setInnings(latest.current_innings)
  }

  // Restore an existing login session.
  useEffect(() => {
    let cancelled = false

    async function checkLogin() {
      const token = localStorage.getItem('krikbuzz_token')
      if (!token) return

      try {
        const response = await axios.get(`${API_URL}/api/auth/me`, {
          headers: { Authorization: `Bearer ${token}` },
        })

        if (cancelled) return

        // Both admin and fan accounts are allowed.
        setUser(response.data)

        const matchResponse = await axios.get(`${API_URL}/api/matches`, {
          headers: { Authorization: `Bearer ${token}` },
        })

        if (cancelled) return

        const matchList = matchResponse.data
        setMatches(matchList)

        const firstLiveMatch = matchList.find(
          (match) => match.status?.toLowerCase() === 'live'
        )

        if (firstLiveMatch) {
          setSelectedMatchId(firstLiveMatch.id)
          setInnings(firstLiveMatch.current_innings || 1)
        } else if (matchList.length > 0) {
          setSelectedMatchId(matchList[0].id)
        }
      } catch {
        if (!cancelled) {
          localStorage.removeItem('krikbuzz_token')
          localStorage.removeItem('krikbuzz_user')
          setUser(null)
        }
      }
    }

    checkLogin()

    return () => {
      cancelled = true
    }
  }, [])

  // Load score and commentary whenever the selected match or innings changes.
  // This works for both live and completed matches.
  useEffect(() => {
    let cancelled = false

    async function getScoreboard() {
      if (!user || !selectedMatchId || !selectedMatch) {
        setScore(null)
        setCommentary([])
        setSummary(null)
        return
      }

      const token = localStorage.getItem('krikbuzz_token')
      if (!token) return

      setScoreLoading(true)
      setScoringError('')

      try {
        const headers = { Authorization: `Bearer ${token}` }

        const [scoreResponse, commentaryResponse, summaryResponse] = await Promise.all([
          axios.get(
            `${API_URL}/api/matches/${selectedMatchId}/score?innings=${innings}`,
            { headers }
          ),
          axios.get(
            `${API_URL}/api/matches/${selectedMatchId}/commentary?innings=${innings}`,
            { headers }
          ),
          axios.get(
            `${API_URL}/api/matches/${selectedMatchId}/summary`,
            { headers }
          ),
        ])

        if (!cancelled) {
          setScore(scoreResponse.data)
          setCommentary(commentaryResponse.data)
          setSummary(summaryResponse.data)
        }
      } catch (err) {
        if (!cancelled) {
          setScore(null)
          setCommentary([])
          setSummary(null)
          setScoringError(getErrorMessage(err))
        }
      } finally {
        if (!cancelled) setScoreLoading(false)
      }
    }

    getScoreboard()

    return () => {
      cancelled = true
    }
  }, [user, selectedMatchId, selectedMatch, innings, matches])

  // Build the innings scorecards using the players found in ball history.
  useEffect(() => {
    let cancelled = false

    async function loadScorecards() {
      if (!user || !selectedMatchId || !selectedMatch) {
        setBattingStats([])
        setBowlingStats([])
        return
      }

      const token = localStorage.getItem('krikbuzz_token')
      if (!token) return

      setScorecardLoading(true)
      setScorecardError('')

      try {
        const headers = { Authorization: `Bearer ${token}` }
        const ballsResponse = await axios.get(
          `${API_URL}/api/matches/${selectedMatchId}/balls?innings=${innings}&cycle=${selectedMatch.cycle}`,
          { headers }
        )

        const inningsBalls = ballsResponse.data.balls

        const batters = [...new Set(
          inningsBalls.map((ball) => ball.batter).filter(Boolean)
        )]
        const bowlers = [...new Set(
          inningsBalls.map((ball) => ball.bowler).filter(Boolean)
        )]

        const battingRequests = batters.map((playerName) =>
          axios.get(
            `${API_URL}/api/matches/${selectedMatchId}/batting-stats?batter=${encodeURIComponent(playerName)}&innings=${innings}`,
            { headers }
          )
        )

        const bowlingRequests = bowlers.map((playerName) =>
          axios.get(
            `${API_URL}/api/matches/${selectedMatchId}/bowling-stats?bowler=${encodeURIComponent(playerName)}&innings=${innings}`,
            { headers }
          )
        )

        const [battingResponses, bowlingResponses] = await Promise.all([
          Promise.all(battingRequests),
          Promise.all(bowlingRequests),
        ])

        if (!cancelled) {
          setBattingStats(battingResponses.map((response) => response.data))
          setBowlingStats(bowlingResponses.map((response) => response.data))
        }
      } catch (err) {
        if (!cancelled) {
          setBattingStats([])
          setBowlingStats([])
          setScorecardError(getErrorMessage(err))
        }
      } finally {
        if (!cancelled) setScorecardLoading(false)
      }
    }

    loadScorecards()

    return () => {
      cancelled = true
    }
  }, [user, selectedMatchId, selectedMatch, innings, matches, scorecardRefresh])

  // Login for both admin and fan accounts.
  async function handleLogin(event) {
    event.preventDefault()
    setError('')
    setLoading(true)

    try {
      const response = await axios.post(`${API_URL}/api/auth/login`, {
        email,
        password,
      })

      const { token, user: loggedInUser } = response.data

      localStorage.setItem('krikbuzz_token', token)
      localStorage.setItem('krikbuzz_user', JSON.stringify(loggedInUser))

      setUser(loggedInUser)
      await fetchMatches(token)
      setPassword('')
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  function handleLogout() {
    localStorage.removeItem('krikbuzz_token')
    localStorage.removeItem('krikbuzz_user')

    setUser(null)
    setMatches([])
    setSelectedMatchId('')
    setScore(null)
    setCommentary([])
    setBattingStats([])
    setBowlingStats([])
    setScorecardError('')
    setEmail('')
    setPassword('')
    setError('')
    setScoringError('')
    setSuccessMessage('')
  }

  function handleMatchChange(event) {
    const matchId = event.target.value
    const match = matches.find((item) => item.id === matchId)

    setSelectedMatchId(matchId)
    setInnings(match?.current_innings || 1)
    setScoringError('')
    setSuccessMessage('')
  }

  function handleExtraTypeChange(event) {
    const type = event.target.value
    setExtraType(type)
    setExtras(0)

    // Wide, bye and leg-bye cannot have batter runs.
    if (['wide', 'bye', 'leg_bye'].includes(type)) {
      setRuns(0)
    }
  }

  // Admin-only ball entry function.
  async function handleAddBall(event) {
    event.preventDefault()
    setScoringError('')
    setSuccessMessage('')

    if (!selectedMatchId) {
      setScoringError('Please select a live match.')
      return
    }

    if (!batter.trim() || !bowler.trim()) {
      setScoringError('Please enter both batter and bowler names.')
      return
    }

    if (['bye', 'leg_bye'].includes(extraType)) {
      if (extras < 1) {
        setScoringError('Please enter at least 1 bye or leg-bye run.')
        return
      }
    }

    if (extraType === 'wide' && runs !== 0) {
      setScoringError('A wide delivery cannot have batter runs.')
      return
    }

    if (
      ['bye', 'leg_bye'].includes(extraType) &&
      runs !== 0
    ) {
      setScoringError('Bye and leg-bye deliveries cannot have batter runs.')
      return
    }

    if (isWicket && !dismissal) {
      setScoringError('Please select the dismissal type.')
      return
    }

    const token = localStorage.getItem('krikbuzz_token')

    if (!token) {
      setScoringError('Your login session has expired. Please log in again.')
      return
    }

    const ballData = {
      innings,
      batter: batter.trim(),
      bowler: bowler.trim(),
      runs_batter: runs,
      extras: Number(extras),
      extra_type: extraType === 'none' ? null : extraType,
      is_wicket: isWicket,
      dismissal: isWicket ? dismissal : null,
      commentary: commentaryText.trim() || null,
    }

    setSavingBall(true)

    try {
      await axios.post(
        `${API_URL}/api/matches/${selectedMatchId}/balls`,
        ballData,
        {
          headers: { Authorization: `Bearer ${token}` },
        }
      )

      const latest = await loadLiveData(selectedMatchId, innings, token)
      setScorecardRefresh((current) => current + 1)

      setRuns(0)
      setExtraType('none')
      setExtras(0)
      setIsWicket(false)
      setDismissal('Bowled')
      setCommentaryText('')

      if (latest.status === 'completed') {
        setSuccessMessage(`Match completed. ${latest.result}`)
        followMatch(latest)
      } else if (latest.current_innings !== innings) {
        setSuccessMessage(
          `Innings completed. ${latest.innings[1].batting_team} need ${latest.target} to win.`
        )
        followMatch(latest)
      } else {
        setSuccessMessage('Delivery recorded successfully!')
      }
    } catch (err) {
      setScoringError(getErrorMessage(err))
    } finally {
      setSavingBall(false)
    }
  }

  // Login screen.
  if (!user) {
    return (
      <div className="login-page">
        <div className="login-card">
          <div className="login-brand-icon">
            <Trophy size={30} />
          </div>

          <h1>Krikbuzz Live</h1>
          <p className="login-subtitle">
            Sign in to your account
          </p>

          <form onSubmit={handleLogin}>
            <label>Email address</label>
            <input
              type="email"
              placeholder="Enter your email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />

            <label>Password</label>
            <input
              type="password"
              placeholder="Enter your password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />

            {error && <p className="error-message">{error}</p>}

            <button
              className="login-button"
              type="submit"
              disabled={loading}
            >
              {loading ? 'Logging in...' : 'Login'}
            </button>
          </form>

          <p className="login-footer">
            Krikbuzz Live – Cricket Match Centre
          </p>
        </div>
      </div>
    )
  }

  // --------------------------------------------------
  // FAN DASHBOARD
  // --------------------------------------------------
  if (user.role === 'fan') {
    return (
      <div className="app-container">
        <main className="main-content">
          <header className="topbar">
            <div className="topbar-left">
              <div>
                <h2>Fan Dashboard</h2>
                <p>Follow your favourite cricket matches</p>
              </div>
            </div>

            <div className="topbar-actions">
              <div className="topbar-user">
                <CircleUserRound size={22} />
                <span>{user.name}</span>
              </div>

              <button className="logout-button" onClick={handleLogout}>
                <LogOut size={18} />
                <span>Logout</span>
              </button>
            </div>
          </header>

          <div className="dashboard-content">
            <section className="page-heading">
              <div>
                <h1>Welcome, {user.name}!</h1>
                <p>View live scores and cricket match updates.</p>
              </div>

              <button
                className="refresh-button"
                onClick={refreshMatches}
                disabled={loading}
              >
                <RefreshCw size={16} />
                Refresh
              </button>
            </section>

            {error && <p className="error-message">{error}</p>}

            <section className="stats-grid">
              <div className="stat-card">
                <div className="stat-icon blue">
                  <Trophy size={22} />
                </div>
                <div>
                  <p>Total Matches</p>
                  <h2>{matches.length}</h2>
                </div>
              </div>

              <div className="stat-card">
                <div className="stat-icon green">
                  <Activity size={22} />
                </div>
                <div>
                  <p>Live Matches</p>
                  <h2>{liveMatches.length}</h2>
                </div>
              </div>

              <div className="stat-card">
                <div className="stat-icon orange">
                  <Users size={22} />
                </div>
                <div>
                  <p>Completed Matches</p>
                  <h2>{completedMatches.length}</h2>
                </div>
              </div>
            </section>

            <section className="scoring-section">
              <div className="section-heading">
                <div>
                  <h2>
                    <Radio size={20} /> Match Centre
                  </h2>
                  <p>Select a match to view its score and updates.</p>
                </div>
              </div>

              {matches.length === 0 ? (
                <div className="empty-state">
                  <p>No matches are available yet.</p>
                </div>
              ) : (
                <>
                  <div className="scoring-match-select">
                    <label htmlFor="fan-match-select">
                      Select match
                    </label>

                    <select
                      id="fan-match-select"
                      value={selectedMatchId}
                      onChange={handleMatchChange}
                    >
                      {matches.map((match) => (
                        <option key={match.id} value={match.id}>
                          {match.team1} vs {match.team2} ({match.status})
                        </option>
                      ))}
                    </select>
                  </div>

                  {selectedMatch && (
                    <div className="scoreboard-card">
                      <div className="scoreboard-top">
                        <span>{selectedMatch.id}</span>
                        <span className="match-status">
                          {selectedMatch.status}
                        </span>
                      </div>

                      <div className="scoreboard-teams">
                        <h3>{selectedMatch.team1}</h3>
                        <span>vs</span>
                        <h3>{selectedMatch.team2}</h3>
                      </div>

                      <MatchSituation summary={summary} />

                      <div className="innings-select">
                        <label htmlFor="fan-innings-select">
                          Select innings
                        </label>

                        <select
                          id="fan-innings-select"
                          value={innings}
                          onChange={(event) =>
                            setInnings(Number(event.target.value))
                          }
                        >
                          <option value={1}>1st Innings</option>
                          <option value={2}>2nd Innings</option>
                        </select>
                      </div>

                      {scoreLoading ? (
                        <p className="score-loading">
                          Loading score...
                        </p>
                      ) : score ? (
                        <div className="score-summary">
                          <div className="main-score">
                            <span>
                              {score.batting_team || 'Batting team'}
                            </span>
                            <strong>
                              {score.total_runs}/{score.wickets}
                            </strong>
                            <small>
                            Overs: {score.overs} / {selectedMatch.overs_limit}
                          </small>
                          </div>

                          <div className="score-details">
                            <div>
                              <span>Run Rate</span>
                              <strong>{score.run_rate}</strong>
                            </div>

                            <div>
                              <span>Extras</span>
                              <strong>{score.extras}</strong>
                            </div>

                            <div>
                              <span>Bowling</span>
                              <strong>{score.bowling_team}</strong>
                            </div>
                          </div>
                        </div>
                      ) : (
                        <p className="score-loading">
                          Score information is not available yet.
                        </p>
                      )}
                    </div>
                  )}

                  {scoringError && (
                    <p className="error-message">{scoringError}</p>
                  )}
                </>
              )}
            </section>

            <ScorecardSection
              battingStats={battingStats}
              bowlingStats={bowlingStats}
              loading={scorecardLoading}
              error={scorecardError}
            />

            <section className="commentary-card">
              <div className="commentary-heading">
                <h3>Ball-by-Ball Commentary</h3>
                <span>{commentary.length} deliveries</span>
              </div>

              {commentary.length === 0 ? (
                <p className="empty-commentary">
                  No commentary available for this innings.
                </p>
              ) : (
                <div className="commentary-list">
                  {[...commentary].reverse().map((item) => (
                    <div className="commentary-item" key={item.seq}>
                      <div className="commentary-over">
                        {item.over}
                      </div>

                      <div className="commentary-content">
                        <strong>
                          {item.event || `${item.runs} run(s)`}
                        </strong>

                        <p>
                          {item.commentary ||
                            `${item.batter} faced ${item.bowler}.`}
                        </p>

                        <small>
                          {item.batter} · {item.bowler}
                        </small>
                      </div>

                      <span className="commentary-runs">
                        {item.total_runs}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="matches-section">
              <div className="section-heading">
                <div>
                  <h2>All Matches</h2>
                  <p>Matches available in Krikbuzz Live</p>
                </div>
              </div>

              {matches.length === 0 ? (
                <div className="empty-state">
                  <p>No matches found.</p>
                </div>
              ) : (
                <div className="matches-list">
                  {matches.map((match) => (
                    <div className="match-card" key={match.id}>
                      <div className="match-card-top">
                        <span className="match-id">{match.id}</span>

                        <span
                          className={`match-status ${match.status?.toLowerCase()}`}
                        >
                          {match.status}
                        </span>
                      </div>

                      <div className="match-teams">
                        <strong>{match.team1}</strong>
                        <span>vs</span>
                        <strong>{match.team2}</strong>
                      </div>

                      <div className="match-card-bottom">
                        <span>
                          Current innings: {match.current_innings}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <footer>
              <p>© 2026 Krikbuzz Live. All rights reserved.</p>
            </footer>
          </div>
        </main>
      </div>
    )
  }

  // --------------------------------------------------
  // ADMIN DASHBOARD
  // --------------------------------------------------
  return (
    <div className="app-container">
      {sidebarOpen && (
        <div
          className="sidebar-overlay"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      <aside className={`sidebar ${sidebarOpen ? 'sidebar-open' : ''}`}>
        <div className="brand">
          <div className="brand-icon">
            <Trophy size={24} />
          </div>

          <span>Krikbuzz Live</span>

          <button
            className="close-sidebar"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close menu"
          >
            <X size={20} />
          </button>
        </div>

        <div className="sidebar-nav">
          <p className="nav-heading">MAIN MENU</p>

          <div className="nav-item active">
            <LayoutDashboard size={19} />
            <span>Dashboard</span>
          </div>

          <div className="nav-item">
            <Trophy size={19} />
            <span>Matches</span>
          </div>

          <div className="nav-item">
            <Activity size={19} />
            <span>Live Scoring</span>
          </div>

          <div className="nav-item">
            <Users size={19} />
            <span>Players</span>
          </div>
        </div>

        <div className="sidebar-bottom">
          <div className="admin-profile">
            <div className="profile-avatar">
              <ShieldCheck size={20} />
            </div>

            <div>
              <strong>{user.name}</strong>
              <small>Administrator</small>
            </div>
          </div>

          <button className="logout-button" onClick={handleLogout}>
            <LogOut size={18} />
            <span>Logout</span>
          </button>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div className="topbar-left">
            <button
              className="menu-button"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open menu"
            >
              <Menu size={22} />
            </button>

            <div>
              <h2>Admin Dashboard</h2>
              <p>Manage your cricket matches</p>
            </div>
          </div>

          <div className="topbar-actions">
            <button className="icon-button" aria-label="Notifications">
              <Bell size={20} />
            </button>

            <div className="topbar-user">
              <CircleUserRound size={22} />
              <span>{user.name}</span>
              <ChevronDown size={16} />
            </div>
          </div>
        </header>

        <div className="dashboard-content">
          <section className="page-heading">
            <div>
              <h1>Dashboard Overview</h1>
              <p>
                Welcome back, {user.name}. Here is your match summary.
              </p>
            </div>

            <button
              className="refresh-button"
              onClick={refreshMatches}
              disabled={loading}
            >
              <RefreshCw size={16} />
              Refresh
            </button>
          </section>

          {error && <p className="error-message">{error}</p>}

          <section className="stats-grid">
            <div className="stat-card">
              <div className="stat-icon blue">
                <Trophy size={22} />
              </div>
              <div>
                <p>Total Matches</p>
                <h2>{matches.length}</h2>
              </div>
            </div>

            <div className="stat-card">
              <div className="stat-icon green">
                <Activity size={22} />
              </div>
              <div>
                <p>Live Matches</p>
                <h2>{liveMatches.length}</h2>
              </div>
            </div>

            <div className="stat-card">
              <div className="stat-icon orange">
                <Users size={22} />
              </div>
              <div>
                <p>Completed Matches</p>
                <h2>{completedMatches.length}</h2>
              </div>
            </div>
          </section>

          <section className="scoring-section">
            <div className="section-heading">
              <div>
                <h2>
                  <Radio size={20} /> Live Scoring
                </h2>
                <p>Record ball-by-ball updates for a live match.</p>
              </div>

              <span className="live-indicator">LIVE PANEL</span>
            </div>

            {scoringMatches.length === 0 ? (
              <div className="empty-state">
                <p>There are no live matches available for scoring.</p>
              </div>
            ) : (
              <>
                <div className="scoring-match-select">
                  <label htmlFor="match-select">
                    Select live match
                  </label>

                  <select
                    id="match-select"
                    value={selectedMatchId}
                    onChange={handleMatchChange}
                  >
                    {scoringMatches.map((match) => (
                      <option key={match.id} value={match.id}>
                        {match.team1} vs {match.team2}
                      </option>
                    ))}
                  </select>
                </div>

                {selectedMatch && (
                  <div className="scoreboard-card">
                    <div className="scoreboard-top">
                      <span>{selectedMatch.id}</span>

                      {matchIsOver ? (
                        <span className="match-status completed">
                          completed
                        </span>
                      ) : (
                        <span className="live-indicator">
                          <span className="live-dot" /> LIVE
                        </span>
                      )}
                    </div>

                    <div className="scoreboard-teams">
                      <h3>{selectedMatch.team1}</h3>
                      <span>vs</span>
                      <h3>{selectedMatch.team2}</h3>
                    </div>

                    <MatchSituation summary={summary} />

                    <div className="innings-select">
                      <label htmlFor="innings-select">
                        Innings
                      </label>

                      <select
                        id="innings-select"
                        value={innings}
                        onChange={(event) =>
                          setInnings(Number(event.target.value))
                        }
                      >
                        <option value={1}>1st Innings</option>
                        <option value={2}>2nd Innings</option>
                      </select>
                    </div>

                    {scoreLoading ? (
                      <p className="score-loading">
                        Loading live score...
                      </p>
                    ) : score ? (
                      <div className="score-summary">
                        <div className="main-score">
                          <span>
                            {score.batting_team || 'Batting team'}
                          </span>

                          <strong>
                            {score.total_runs}/{score.wickets}
                          </strong>

                          <small>
                            Overs: {score.overs} / {selectedMatch.overs_limit}
                          </small>
                        </div>

                        <div className="score-details">
                          <div>
                            <span>Run Rate</span>
                            <strong>{score.run_rate}</strong>
                          </div>

                          <div>
                            <span>Extras</span>
                            <strong>{score.extras}</strong>
                          </div>

                          <div>
                            <span>Bowling</span>
                            <strong>{score.bowling_team}</strong>
                          </div>
                        </div>
                      </div>
                    ) : (
                      <p className="score-loading">
                        Score information is not available yet.
                      </p>
                    )}
                  </div>
                )}

                <div className="scoring-form-card">
                  <h3>Record a Delivery</h3>

                  <form onSubmit={handleAddBall}>
                    <div className="scoring-input-grid">
                      <div className="form-field">
                        <label htmlFor="batter">Batter name</label>
                        <input
                          id="batter"
                          type="text"
                          placeholder="Enter batter name"
                          value={batter}
                          onChange={(event) =>
                            setBatter(event.target.value)
                          }
                          required
                        />
                      </div>

                      <div className="form-field">
                        <label htmlFor="bowler">Bowler name</label>
                        <input
                          id="bowler"
                          type="text"
                          placeholder="Enter bowler name"
                          value={bowler}
                          onChange={(event) =>
                            setBowler(event.target.value)
                          }
                          required
                        />
                      </div>
                    </div>

                    <div className="form-field">
                      <label>Delivery type</label>

                      <select
                        value={extraType}
                        onChange={handleExtraTypeChange}
                      >
                        <option value="none">Normal delivery</option>
                        <option value="wide">Wide</option>
                        <option value="no_ball">No-ball</option>
                        <option value="bye">Bye</option>
                        <option value="leg_bye">Leg-bye</option>
                      </select>
                    </div>

                    <div className="form-field">
                      <label>
                        {extraType === 'wide'
                          ? 'Additional wide runs (optional)'
                          : extraType === 'no_ball'
                            ? 'Additional extras (optional)'
                            : extraType === 'bye'
                              ? 'Number of bye runs'
                              : extraType === 'leg_bye'
                                ? 'Number of leg-bye runs'
                                : 'Runs scored by batter'}
                      </label>

                      {extraType === 'none' ||
                      extraType === 'no_ball' ? (
                        <div className="run-buttons">
                          {[0, 1, 2, 3, 4, 6].map((run) => (
                            <button
                              key={run}
                              type="button"
                              className={
                                runs === run
                                  ? 'run-button selected'
                                  : 'run-button'
                              }
                              onClick={() => setRuns(run)}
                            >
                              {run}
                            </button>
                          ))}
                        </div>
                      ) : (
                        <input
                          type="number"
                          min="0"
                          max="6"
                          value={extras}
                          onChange={(event) =>
                            setExtras(Number(event.target.value))
                          }
                        />
                      )}

                      {extraType !== 'none' && (
                        <p className="extra-help">
                          {extraType === 'wide' &&
                            'One penalty run is automatically added for a wide.'}

                          {extraType === 'no_ball' &&
                            'One penalty run is automatically added for a no-ball. Batter runs are added separately.'}

                          {extraType === 'bye' &&
                            'Bye runs are added to the team total, not the batter.'}

                          {extraType === 'leg_bye' &&
                            'Leg-bye runs are added to the team total, not the batter.'}
                        </p>
                      )}
                    </div>

                    <div className="wicket-option">
                      <label>
                        <input
                          type="checkbox"
                          checked={isWicket}
                          onChange={(event) =>
                            setIsWicket(event.target.checked)
                          }
                        />
                        <span>Wicket on this delivery</span>
                      </label>
                    </div>

                    {isWicket && (
                      <div className="form-field">
                        <label htmlFor="dismissal">
                          Dismissal type
                        </label>

                        <select
                          id="dismissal"
                          value={dismissal}
                          onChange={(event) =>
                            setDismissal(event.target.value)
                          }
                        >
                          <option value="Bowled">Bowled</option>
                          <option value="Caught">Caught</option>
                          <option value="LBW">LBW</option>
                          <option value="Run out">Run out</option>
                          <option value="Stumped">Stumped</option>
                          <option value="Hit wicket">Hit wicket</option>
                        </select>
                      </div>
                    )}

                    <div className="form-field">
                      <label htmlFor="commentary">
                        Commentary (optional)
                      </label>

                      <textarea
                        id="commentary"
                        rows="3"
                        placeholder="Describe what happened in this delivery..."
                        value={commentaryText}
                        onChange={(event) =>
                          setCommentaryText(event.target.value)
                        }
                      />
                    </div>

                    {scoringError && (
                      <p className="error-message">{scoringError}</p>
                    )}

                    {successMessage && (
                      <p className="success-message">
                        {successMessage}
                      </p>
                    )}

                    <button
                      type="submit"
                      className="submit-ball-button"
                      disabled={savingBall || matchIsOver}
                    >
                      <CircleDot size={18} />
                      {savingBall ? 'Saving delivery...' : 'Save Delivery'}
                    </button>
                  </form>
                </div>

                <ScorecardSection
                  battingStats={battingStats}
                  bowlingStats={bowlingStats}
                  loading={scorecardLoading}
                  error={scorecardError}
                />

                <div className="commentary-card">
                  <div className="commentary-heading">
                    <h3>Ball-by-Ball Commentary</h3>
                    <span>{commentary.length} deliveries</span>
                  </div>

                  {commentary.length === 0 ? (
                    <p className="empty-commentary">
                      No deliveries recorded for this innings yet.
                    </p>
                  ) : (
                    <div className="commentary-list">
                      {[...commentary].reverse().map((item) => (
                        <div
                          className="commentary-item"
                          key={item.seq}
                        >
                          <div className="commentary-over">
                            {item.over}
                          </div>

                          <div className="commentary-content">
                            <strong>
                              {item.event || `${item.runs} run(s)`}
                            </strong>

                            <p>
                              {item.commentary ||
                                `${item.batter} faced ${item.bowler}.`}
                            </p>

                            <small>
                              {item.batter} · {item.bowler}
                            </small>
                          </div>

                          <span className="commentary-runs">
                            {item.total_runs}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </>
            )}
          </section>

          <section className="matches-section">
            <div className="section-heading">
              <div>
                <h2>Recent Matches</h2>
                <p>Matches available in your system</p>
              </div>
            </div>

            {matches.length === 0 ? (
              <div className="empty-state">
                <p>No matches found.</p>
              </div>
            ) : (
              <div className="matches-list">
                {matches.map((match) => (
                  <div className="match-card" key={match.id}>
                    <div className="match-card-top">
                      <span className="match-id">{match.id}</span>

                      <span
                        className={`match-status ${match.status?.toLowerCase()}`}
                      >
                        {match.status}
                      </span>
                    </div>

                    <div className="match-teams">
                      <strong>{match.team1}</strong>
                      <span>vs</span>
                      <strong>{match.team2}</strong>
                    </div>

                    <div className="match-card-bottom">
                      <span>
                        Current innings: {match.current_innings}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          <footer>
            <p>© 2026 Krikbuzz Live. All rights reserved.</p>
          </footer>
        </div>
      </main>
    </div>
  )
}

export default App
