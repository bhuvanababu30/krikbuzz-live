import { useCallback, useEffect, useRef, useState } from 'react'
import { errorMessage } from './api'

// Loads something from the server: at the start, when `refreshKey` changes,
// every `everyMs`, and when `reload` is called. After an error the last good
// data stays. `fetcher` must be wrapped in useCallback.
export function useRemote(fetcher, { refreshKey = '', everyMs = 0 } = {}) {
  const [state, setState] = useState({ data: null, error: '' })
  const newest = useRef(0)

  const reload = useCallback(() => {
    const request = ++newest.current
    // A slow old answer must not replace a newer one.
    const finish = (change) => {
      if (request === newest.current) setState(change)
    }
    return fetcher().then(
      (data) => finish({ data, error: '' }),
      (error) => finish(
        (before) => ({ ...before, error: errorMessage(error) })))
  }, [fetcher])

  useEffect(() => { reload() }, [reload, refreshKey])

  useEffect(() => {
    if (!everyMs) return undefined
    const timer = setInterval(reload, everyMs)
    return () => clearInterval(timer)
  }, [reload, everyMs])

  const setData = useCallback((data) => {
    newest.current += 1
    setState({ data, error: '' })
  }, [])
  return { ...state, reload, setData }
}
