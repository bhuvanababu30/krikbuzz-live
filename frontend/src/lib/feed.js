// Keeps the balls, commentary and chat of one match, without repeats.

export const emptyFeed = {
  phase: 'loading', // loading, ready or failed
  error: '',
  connection: 'connecting', // connecting, live or reconnecting
  cycle: 1,
  balls: [], // of the current cycle, in order
  chat: [], // in order
  summary: null,
}

const CHAT_KEPT = 200

function addChat(chat, message) {
  if (chat.some((item) => item.chat_seq === message.chat_seq)) return chat
  // A fan's own message can come back before an earlier one arrives live.
  return [...chat, message]
    .sort((a, b) => a.chat_seq - b.chat_seq)
    .slice(-CHAT_KEPT)
}

export function feedReducer(state, action) {
  switch (action.type) {
    case 'loading':
      return emptyFeed
    case 'loaded':
      return {
        ...state,
        phase: 'ready',
        cycle: action.summary.cycle,
        summary: action.summary,
        balls: action.balls,
        chat: action.chat,
      }
    case 'failed':
      return { ...state, phase: 'failed', error: action.error }
    case 'connection':
      return { ...state, connection: action.connection }
    case 'summary':
      // One from before the newest ball's cycle is of no use.
      return action.summary.cycle < state.cycle
        ? state : { ...state, summary: action.summary }
    case 'ball': {
      const { ball } = action
      if (ball.cycle > state.cycle) {
        // The demo match has started again.
        const summary = state.summary?.cycle === ball.cycle
          ? state.summary : null
        return { ...state, cycle: ball.cycle, balls: [ball], summary }
      }
      if (ball.cycle < state.cycle || ball.seq <= (state.balls.at(-1)?.seq ?? 0)) {
        return state
      }
      return { ...state, balls: [...state.balls, ball] }
    }
    case 'commentary': {
      const { ball_seq: seq, text } = action.message
      if (!state.balls.some((ball) => ball.seq === seq)) return state
      return {
        ...state,
        balls: state.balls.map((ball) => ball.seq === seq
          ? { ...ball, commentary: text, commentary_source: 'ai' } : ball),
      }
    }
    case 'chat':
      return { ...state, chat: addChat(state.chat, action.message) }
    default:
      return state
  }
}

// Whether balls were lost between the cursor and this ball. Old demo games are
// deleted whole, so after a long absence the first ball of a newer game may
// follow a gap. Nothing on the screen is missing then.
export function skipsBalls(cursor, ball) {
  if (ball.seq <= cursor.ball + 1) return false
  const startsNewGame = ball.cycle > cursor.cycle && ball.innings === 1
    && ball.over_number === 0 && ball.ball_in_over === 1
  return !startsNewGame
}

// Wait 1, 2, 4... seconds, and a random part so that after a server restart
// thousands of fans do not all come back in the same instant.
export function reconnectDelay(attempt, random = Math.random) {
  return Math.min(1000 * 2 ** attempt, 15000) * (0.75 + random() / 2)
}
