import assert from 'node:assert/strict'
import { test } from 'node:test'
import { emptyFeed, feedReducer, reconnectDelay, skipsBalls } from './feed.js'

const ball = (seq, cycle = 1) => ({ seq, cycle, commentary: 'basic' })
const run = (state, ...actions) => actions.reduce(feedReducer, state)
const ready = run(emptyFeed, {
  type: 'loaded', summary: { cycle: 1 }, balls: [ball(1), ball(2)], chat: [],
})
const seqs = (state) => state.balls.map((item) => item.seq)

test('repeated and old balls are ignored', () => {
  const state = run(ready, { type: 'ball', ball: ball(3) },
    { type: 'ball', ball: ball(3) }, { type: 'ball', ball: ball(1) })
  assert.deepEqual(seqs(state), [1, 2, 3])
})

test('a new cycle starts an empty innings', () => {
  const state = run(ready, { type: 'ball', ball: ball(3, 2) },
    { type: 'summary', summary: { cycle: 1, status: 'completed' } })
  assert.deepEqual([seqs(state), state.cycle, state.summary], [[3], 2, null])
})

test('an AI line replaces the text of its ball, once or twice', () => {
  const line = { type: 'commentary', message: { ball_seq: 2, text: 'Lively' } }
  const state = run(ready, line, line)
  assert.deepEqual(state.balls.map((b) => b.commentary), ['basic', 'Lively'])
  assert.equal(state.balls[1].commentary_source, 'ai')
  const unknown = { type: 'commentary', message: { ball_seq: 99, text: '?' } }
  assert.equal(run(ready, unknown), ready)
})

test('chat has no repeats and stays in order', () => {
  const chat = (n) => ({ type: 'chat', message: { chat_seq: n } })
  const state = run(ready, chat(2), chat(1), chat(2), chat(3))
  assert.deepEqual(state.chat.map((m) => m.chat_seq), [1, 2, 3])
})

test('only a gap inside a game means that balls are missing', () => {
  const cursor = { ball: 10, cycle: 2 }
  const next = (seq, cycle, ball_in_over = 1, innings = 1) => skipsBalls(
    cursor, { seq, cycle, innings, over_number: 0, ball_in_over })
  assert.equal(next(11, 2, 5), false)
  assert.equal(next(12, 2), true)
  assert.equal(next(500, 7), false) // the games in between were cleaned up
  assert.equal(next(500, 7, 2), true)
  assert.equal(next(500, 7, 1, 2), true)
})

test('waiting longer after each failure, up to a limit', () => {
  const delays = [0, 1, 2, 10].map((n) => reconnectDelay(n, () => 0.5))
  assert.deepEqual(delays, [1000, 2000, 4000, 15000])
})
