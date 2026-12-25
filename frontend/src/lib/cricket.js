// Works out the score and scorecards from the balls of one match cycle, so
// the page can change the moment a ball arrives. These are the same rules as
// backend/app/services/match_rules.py, scorecard.py and player_rules.py.

const BALLS_PER_OVER = 6
const WICKETS = 10

const BOWLER_WICKETS = new Set([
  'bowled', 'caught', 'caught and bowled', 'lbw', 'stumped', 'hit wicket',
])
const EITHER_BATTER = new Set(['run out', 'obstructing the field'])

export const overs = (legalBalls) =>
  `${Math.floor(legalBalls / BALLS_PER_OVER)}.${legalBalls % BALLS_PER_OVER}`

export const plural = (number, word) =>
  `${number} ${word}${number === 1 ? '' : 's'}`

const rate = (amount, balls, per) =>
  balls ? ((amount / balls) * per).toFixed(2) : '0.00'

const kindOf = (ball) =>
  (ball.dismissal || '').trim().toLowerCase().replace(/_/g, ' ')

// The batter who is out, or null if the scorer did not say.
export function whoIsOut(ball) {
  if (ball.dismissed_player) return ball.dismissed_player
  return EITHER_BATTER.has(kindOf(ball)) ? null : ball.batter
}

export function eventLabel(ball) {
  if (ball.is_wicket) return 'Wicket'
  if (ball.extra_type === 'wide') return 'Wide'
  if (ball.extra_type === 'no_ball') return 'No-ball'
  if (ball.extra_type === 'bye') return plural(ball.total_runs, 'bye')
  if (ball.extra_type === 'leg_bye') return plural(ball.total_runs, 'leg-bye')
  if (ball.runs_batter === 4) return 'Four'
  if (ball.runs_batter === 6) return 'Six'
  if (ball.total_runs === 0) return 'Dot ball'
  return plural(ball.total_runs, 'run')
}

// The short mark for a ball in "this over".
export function ballMark(ball) {
  if (ball.is_wicket) return ball.total_runs ? `W+${ball.total_runs}` : 'W'
  const short = { wide: 'wd', no_ball: 'nb', bye: 'b', leg_bye: 'lb' }
  if (ball.extra_type) return `${ball.total_runs}${short[ball.extra_type]}`
  return ball.total_runs === 0 ? '•' : String(ball.total_runs)
}

function battingCard(balls) {
  const card = new Map()
  const get = (name) => {
    if (!card.has(name)) {
      card.set(name, { name, runs: 0, balls: 0, fours: 0, sixes: 0, out: null })
    }
    return card.get(name)
  }
  for (const ball of balls) {
    if (ball.batter) {
      const batter = get(ball.batter)
      batter.runs += ball.runs_batter
      if (ball.extra_type !== 'wide') batter.balls += 1
      if (ball.runs_batter === 4) batter.fours += 1
      if (ball.runs_batter === 6) batter.sixes += 1
    }
    if (ball.non_striker) get(ball.non_striker)
    if (ball.is_wicket && whoIsOut(ball)) {
      get(whoIsOut(ball)).out = kindOf(ball) || 'out'
    }
  }
  return [...card.values()].map((batter) => ({
    ...batter, strikeRate: rate(batter.runs, batter.balls, 100),
  }))
}

function bowlingCard(balls) {
  const card = new Map()
  for (const ball of balls) {
    if (!ball.bowler) continue
    if (!card.has(ball.bowler)) {
      card.set(ball.bowler, {
        name: ball.bowler, legalBalls: 0, runs: 0, wickets: 0, wides: 0,
        noBalls: 0,
      })
    }
    const bowler = card.get(ball.bowler)
    const penalty = ball.total_runs - ball.runs_batter
    if (ball.is_legal) bowler.legalBalls += 1
    // Byes and leg-byes are not charged to the bowler.
    bowler.runs += ball.total_runs - (
      ['bye', 'leg_bye'].includes(ball.extra_type) ? ball.extras : 0)
    if (ball.extra_type === 'wide') bowler.wides += penalty
    if (ball.extra_type === 'no_ball') bowler.noBalls += penalty
    if (ball.is_wicket && BOWLER_WICKETS.has(kindOf(ball))) bowler.wickets += 1
  }
  return [...card.values()].map((bowler) => ({
    ...bowler,
    overs: overs(bowler.legalBalls),
    economy: rate(bowler.runs, bowler.legalBalls, BALLS_PER_OVER),
  }))
}

// Who faces next. Empty means a new batter is due.
function atTheCrease(balls, legalBalls) {
  const ball = balls.at(-1)
  if (!ball) return { striker: null, nonStriker: null }
  let [striker, nonStriker] = [ball.batter, ball.non_striker]
  const swap = () => { [striker, nonStriker] = [nonStriker, striker] }
  if ((ball.runs_batter + ball.extras) % 2) swap()
  if (ball.is_wicket) {
    if (striker === ball.dismissed_player) striker = null
    else nonStriker = null
  }
  if (ball.is_legal && legalBalls % BALLS_PER_OVER === 0) swap()
  return { striker, nonStriker }
}

function endReason({ runs, wickets, legalBalls }, oversLimit, target) {
  if (target !== null && runs >= target) return 'Target reached'
  if (wickets >= WICKETS) return 'All out'
  if (legalBalls >= oversLimit * BALLS_PER_OVER) return 'Overs complete'
  return null
}

function readInnings(number, balls, teams, oversLimit, target) {
  const totals = {
    runs: balls.reduce((sum, ball) => sum + ball.total_runs, 0),
    wickets: balls.filter((ball) => ball.is_wicket).length,
    legalBalls: balls.filter((ball) => ball.is_legal).length,
  }
  const newestOver = balls.at(-1)?.over_number
  return {
    number,
    balls,
    battingTeam: teams[number - 1],
    bowlingTeam: teams[2 - number],
    ...totals,
    overs: overs(totals.legalBalls),
    runRate: rate(totals.runs, totals.legalBalls, BALLS_PER_OVER),
    extras: balls.reduce(
      (sum, ball) => sum + ball.total_runs - ball.runs_batter, 0),
    batting: battingCard(balls),
    bowling: bowlingCard(balls),
    ...atTheCrease(balls, totals.legalBalls),
    bowler: balls.at(-1)?.bowler ?? null,
    lastOver: balls.filter((ball) => ball.over_number === newestOver),
    // A wide or no-ball starts an over too.
    oversStarted: newestOver === undefined ? 0 : newestOver + 1,
    ended: endReason(totals, oversLimit, target),
  }
}

function resultOf(teams, first, second, target) {
  if (target === null || !second.ended) return 'No result'
  if (second.ended === 'Target reached') {
    return `${teams[1]} won by ${plural(WICKETS - second.wickets, 'wicket')}`
  }
  if (first.runs === second.runs) return 'Match tied'
  return `${teams[0]} won by ${plural(first.runs - second.runs, 'run')}`
}

// `summary` is the server's view. It also knows about things that no ball
// shows, such as an admin closing an innings early, but may be a little old.
export function readMatch({ balls, summary, teams, oversLimit }) {
  const split = (number) => balls.filter((ball) => ball.innings === number)
  const first = readInnings(1, split(1), teams, oversLimit, null)
  const target = first.balls.length ? first.runs + 1 : null
  const second = readInnings(2, split(2), teams, oversLimit, target)

  const currentInnings = Math.max(
    summary?.current_innings ?? 1, second.balls.length || first.ended ? 2 : 1)
  const over = second.ended !== null && currentInnings === 2 &&
    second.balls.length > 0
  const completed = over || summary?.status === 'completed'
  const status = completed ? 'completed'
    : balls.length ? 'live' : summary?.status ?? 'upcoming'
  const chasing = currentInnings === 2 && target !== null

  return {
    status,
    currentInnings,
    innings: [first, second],
    live: currentInnings === 2 ? second : first,
    target: chasing ? target : null,
    chase: chasing && !completed ? {
      runs: Math.max(target - second.runs, 0),
      balls: oversLimit * BALLS_PER_OVER - second.legalBalls,
    } : null,
    result: completed
      ? (over ? null : summary?.result) ?? resultOf(teams, first, second, target)
      : null,
  }
}

// Wickets and the end of each over, for people using a screen reader.
// Reading out every ball would never stop.
export function announcement(innings) {
  const ball = innings.balls.at(-1)
  if (!ball) return ''
  const score = `${innings.battingTeam} ${innings.runs} for ${innings.wickets}`
  const latest = innings.balls.findLast((item) => item.is_wicket)
  if (ball.is_legal && innings.legalBalls % BALLS_PER_OVER === 0) {
    return `End of over ${innings.legalBalls / BALLS_PER_OVER}. ${score}.`
  }
  if (latest && latest.over_number === ball.over_number) {
    return `Wicket. ${whoIsOut(latest) || 'A batter'} is out.`
  }
  const done = Math.floor(innings.legalBalls / BALLS_PER_OVER)
  return done ? `End of over ${done}.` : ''
}
