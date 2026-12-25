import { CircleAlert, LoaderCircle } from 'lucide-react'

export function Loading({ text = 'Loading…' }) {
  return (
    <p className="state" role="status">
      <LoaderCircle className="spin" size={20} aria-hidden="true" /> {text}
    </p>
  )
}

export function Empty({ children }) {
  return <p className="state">{children}</p>
}

export function ErrorState({ message, onRetry }) {
  return (
    <div className="state state-error" role="alert">
      <CircleAlert size={22} aria-hidden="true" />
      <p>{message}</p>
      {onRetry && (
        <button className="button secondary" type="button" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  )
}

// Keeps its place in the page, so screen readers notice when text appears.
export function FormMessage({ error, success }) {
  return (
    <div aria-live="polite">
      {error && <p className="message error">{error}</p>}
      {!error && success && <p className="message success">{success}</p>}
    </div>
  )
}
