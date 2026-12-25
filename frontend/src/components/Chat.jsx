import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Send } from 'lucide-react'
import { api, errorMessage, matchPath } from '../lib/api'
import { Empty, FormMessage } from './States'

const MAX_LENGTH = 500
const time = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' })

export default function Chat({ matchId, user, messages, onSent }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [wait, setWait] = useState(0)
  const list = useRef(null)
  const atBottom = useRef(true)
  const isFan = user.role === 'fan'

  // Follow new messages, unless the reader has scrolled up to older ones.
  useLayoutEffect(() => {
    if (atBottom.current && list.current) {
      list.current.scrollTop = list.current.scrollHeight
    }
  }, [messages])

  useEffect(() => {
    if (wait <= 0) return undefined
    const timer = setTimeout(() => setWait(wait - 1), 1000)
    return () => clearTimeout(timer)
  }, [wait])

  function handleScroll({ currentTarget: box }) {
    // A hidden panel has no size, which says nothing about the reader.
    if (!box.clientHeight) return
    atBottom.current = box.scrollHeight - box.scrollTop - box.clientHeight < 40
  }

  async function submit(event) {
    event.preventDefault()
    if (busy || wait > 0 || !text.trim()) return
    setBusy(true)
    setError('')
    try {
      const { data } = await api.post(matchPath(matchId, '/chat'), { text })
      atBottom.current = true
      onSent(data)
      setText('')
    } catch (err) {
      // The text stays, so it can be changed or sent again.
      setError(errorMessage(err))
      if (err.response?.status === 429) {
        setWait(Number(err.response.headers['retry-after']) || 10)
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="chat">
      <div className="chat-list" ref={list} onScroll={handleScroll} role="log"
        aria-label="Chat messages" tabIndex={0}>
        {messages.length === 0 ? <Empty>No messages yet. Say hello!</Empty>
          : messages.map((message) => (
            <div key={message.chat_seq}
              className={`chat-message ${message.user_id === user.id ? 'mine' : ''}`}>
              <p className="chat-meta">
                <strong>{message.user_id === user.id ? 'You' : message.user_name}</strong>
                {' '}<time dateTime={message.created_at}>
                  {time.format(new Date(message.created_at))}
                </time>
              </p>
              <p>{message.text}</p>
            </div>
          ))}
      </div>

      {isFan ? (
        <form onSubmit={submit} className="chat-form">
          <FormMessage error={error} />
          <label htmlFor="chat-text">Your message</label>
          <div className="input-row">
            <input id="chat-text" value={text} maxLength={MAX_LENGTH}
              autoComplete="off" placeholder="Be kind to other fans"
              onChange={(event) => setText(event.target.value)} />
            <button className="button" type="submit"
              disabled={busy || wait > 0 || !text.trim()}>
              <Send size={16} aria-hidden="true" />
              {wait > 0 ? `Wait ${wait}s` : busy ? 'Sending…' : 'Send'}
            </button>
          </div>
          {text.length > MAX_LENGTH - 100 && (
            <small>{MAX_LENGTH - text.length} characters left</small>
          )}
        </form>
      ) : (
        <p className="hint">Admins can read the chat. Only fans can post.</p>
      )}
    </div>
  )
}
