import assert from 'node:assert/strict'
import { test } from 'node:test'
import { announcement, ballMark, eventLabel, readMatch } from './cricket.js'

const teams = ['Chennai', 'Mumbai']
let seq = 0
function play(innings, deliveries) {
  let legal = 0
  return deliveries.map((fields) => {
    const ball = {
      seq: ++seq, cycle: 1, innings, batter: 'A', non_striker: 'B',
      bowler: 'X', runs_batter: 0, extras: 0, extra_type: null,
      is_wicket: false, dismissal: null, dismissed_player: null, ...fields,
    }
    ball.is_legal = !['wide', 'no_ball'].includes(ball.extra_type)
    ball.total_runs = ball.runs_batter + ball.extras + (ball.is_legal ? 0 : 1)
    ball.over_number = Math.floor(legal / 6)
    ball.ball_in_over = (legal % 6) + 1
    if (ball.is_legal) legal += 1
    return ball
  })
}
const read = (balls, summary = null, oversLimit = 1) =>
  readMatch({ balls, summary, teams, oversLimit })
const six = { runs_batter: 6 }

test('totals, extras and cards', () => {
  const { innings: [first] } = read(play(1, [
    { runs_batter: 4 }, { extra_type: 'wide', extras: 1 },
    { extra_type: 'leg_bye', extras: 2 },
    { is_wicket: true, dismissal: 'Caught', dismissed_player: 'A' },
  ]))
  assert.deepEqual(
    [first.runs, first.wickets, first.overs, first.extras, first.runRate],
    [8, 1, '0.3', 4, '16.00'])
  assert.deepEqual(first.batting.map((b) => [b.name, b.runs, b.balls, b.out]),
    [['A', 4, 3, 'caught'], ['B', 0, 0, null]])
  assert.deepEqual(
    first.bowling.map((b) => [b.runs, b.wickets, b.wides, b.overs]),
    [[6, 1, 2, '0.3']])
})

test('strike changes with odd runs and at the end of an over', () => {
  const one = { runs_batter: 1 }
  assert.equal(read(play(1, [one])).live.striker, 'B')
  assert.equal(read(play(1, [{}])).live.striker, 'A')
  const over = play(1, [{}, {}, {}, {}, {}, one])
  assert.equal(read(over, null, 5).live.striker, 'A')
  const out = { is_wicket: true, dismissal: 'Bowled', dismissed_player: 'A' }
  assert.equal(read(play(1, [out])).live.striker, null)
})

test('the innings changes, the chase counts down, and the match ends', () => {
  const first = play(1, Array(6).fill({ runs_batter: 1 }))
  let match = read(first)
  assert.deepEqual([match.currentInnings, match.target, match.status],
    [2, 7, 'live'])
  match = read([...first, ...play(2, [six])])
  assert.deepEqual(match.chase, { runs: 1, balls: 5 })
  match = read([...first, ...play(2, [six, { runs_batter: 1 }])])
  assert.deepEqual([match.status, match.result, match.chase],
    ['completed', 'Mumbai won by 10 wickets', null])
  match = read([...first, ...play(2, Array(6).fill({}))])
  assert.equal(match.result, 'Chennai won by 6 runs')
  match = read([...first, ...play(2, Array(6).fill({ runs_batter: 1 }))])
  assert.equal(match.result, 'Match tied')
})

test('the server knows when an admin closed an innings early', () => {
  const balls = play(1, [six])
  const summary = { current_innings: 2, status: 'live', result: null }
  assert.equal(read(balls, summary).target, 7)
  assert.equal(read(balls, {
    ...summary, status: 'completed', result: 'No result' }).result, 'No result')
  assert.equal(read([], { status: 'upcoming', current_innings: 1 }).status,
    'upcoming')
})

test('labels and marks', () => {
  const [wide, bye, four, dot, out, runOut] = play(1, [
    { extra_type: 'wide' }, { extra_type: 'bye', extras: 2 },
    { runs_batter: 4 }, {}, { is_wicket: true, dismissal: 'Bowled' },
    { is_wicket: true, dismissal: 'Run out', runs_batter: 1 },
  ])
  assert.deepEqual([wide, bye, four, dot, out].map(eventLabel),
    ['Wide', '2 byes', 'Four', 'Dot ball', 'Wicket'])
  assert.deepEqual([wide, bye, four, dot, out, runOut].map(ballMark),
    ['1wd', '2b', '4', '•', 'W', 'W+1'])
})

test('only wickets and overs are announced', () => {
  const say = (balls) => announcement(read(play(1, balls), null, 5).live)
  assert.equal(say([{}]), '')
  assert.equal(say([{ is_wicket: true, dismissal: 'Bowled' }, {}]),
    'Wicket. A is out.')
  assert.equal(say(Array(6).fill({ runs_batter: 1 })),
    'End of over 1. Chennai 6 for 0.')
})
