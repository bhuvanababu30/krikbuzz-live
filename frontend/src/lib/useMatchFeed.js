import { useCallback, useEffect, useReducer, useState } from 'react'
import { api, errorMessage, liveUrl, matchPath } from './api'
import { emptyFeed, feedReducer, reconnectDelay, skipsBalls } from './feed'

const SUMMARY_EVERY_MS = 30000
const NOT_FOUND = 4404
const BAD_REQUEST = 4400
const MATCH_RESET = 4409

async function loadMatch(matchId) {
  const get = async (path, params) =>
    (await api.get(matchPath(matchId, path), { params })).data

  const [summary, chat] = await Promise.all([
    get('/summary'), get('/chat', { limit: 50 }),
  ])
  const { balls } = await get('/balls', { cycle: summary.cycle })
  let newest = balls.at(-1)?.seq ?? 0
  if (!balls.length && summary.cycle > 1) {
    // Numbers continue from the previous cycle.
    const before = await get('/balls', { cycle: summary.cycle - 1 })
    newest = before.balls.at(-1)?.seq ?? 0
  }
  return { summary, chat: chat.messages, balls, newest }
}

// Loads a match, then follows it live. After a break it asks for everything
// since the last ball, chat message and AI line it has.
export function useMatchFeed(matchId) {
  const [state, dispatch] = useReducer(feedReducer, emptyFeed)
  const [loads, setLoads] = useState(0)

  useEffect(() => {
    let stopped = false
    let socket = null
    let timer = null
    let attempt = 0
    const cursor = { ball: 0, cycle: 1, chat: 0, commentary: 0 }

    async function refreshSummary() {
      try {
        const { data } = await api.get(matchPath(matchId, '/summary'))
        if (!stopped) dispatch({ type: 'summary', summary: data })
      } catch {
        // The live feed still works. The next refresh will do.
      }
    }

    function receive(message) {
      if (message.type === 'ball') {
        if (message.seq <= cursor.ball) return
        if (skipsBalls(cursor, message)) {
          // Something is missing, so reconnect and ask for it.
          socket.close()
          return
        }
        cursor.ball = message.seq
        cursor.cycle = message.cycle
        dispatch({ type: 'ball', ball: message })
      } else if (message.type === 'commentary') {
        cursor.commentary = Math.max(cursor.commentary, message.commentary_seq)
        dispatch({ type: 'commentary', message })
      } else if (message.type === 'chat') {
        cursor.chat = Math.max(cursor.chat, message.chat_seq)
        dispatch({ type: 'chat', message })
      }
    }

    function connect() {
      const current = new WebSocket(liveUrl(matchId, cursor))
      socket = current
      const isReconnect = attempt > 0

      current.onopen = () => {
        if (stopped || socket !== current) return
        attempt = 0
        dispatch({ type: 'connection', connection: 'live' })
        if (isReconnect) refreshSummary()
      }
      current.onmessage = (event) => {
        if (!stopped && socket === current) receive(JSON.parse(event.data))
      }
      current.onclose = ({ code }) => {
        if (stopped || socket !== current) return
        if (code === NOT_FOUND || code === BAD_REQUEST) {
          dispatch({ type: 'failed', error: 'This match no longer exists.' })
        } else if (code === MATCH_RESET) {
          setLoads((count) => count + 1)
        } else {
          dispatch({ type: 'connection', connection: 'reconnecting' })
          timer = setTimeout(connect, reconnectDelay(attempt))
          attempt += 1
        }
      }
    }

    async function start() {
      dispatch({ type: 'loading' })
      try {
        const loaded = await loadMatch(matchId)
        if (stopped) return
        cursor.ball = loaded.newest
        cursor.cycle = loaded.summary.cycle
        cursor.chat = loaded.chat.at(-1)?.chat_seq ?? 0
        dispatch({ type: 'loaded', ...loaded })
        connect()
      } catch (error) {
        if (!stopped) dispatch({ type: 'failed', error: errorMessage(error) })
      }
    }

    // A browser can take minutes to notice that its network has gone.
    const goOffline = () => socket?.close()
    const goOnline = () => {
      if (attempt > 0 && socket?.readyState === WebSocket.CLOSED) {
        clearTimeout(timer)
        connect()
      }
    }
    window.addEventListener('offline', goOffline)
    window.addEventListener('online', goOnline)
    const poll = setInterval(refreshSummary, SUMMARY_EVERY_MS)
    start()

    return () => {
      stopped = true
      clearTimeout(timer)
      clearInterval(poll)
      window.removeEventListener('offline', goOffline)
      window.removeEventListener('online', goOnline)
      socket?.close()
    }
  }, [matchId, loads])

  const reload = useCallback(() => setLoads((count) => count + 1), [])
  const addOwnChat = useCallback(
    (message) => dispatch({ type: 'chat', message }), [])
  return { ...state, reload, addOwnChat }
}
