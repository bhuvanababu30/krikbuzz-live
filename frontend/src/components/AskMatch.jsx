import { useState } from 'react'
import { CircleHelp } from 'lucide-react'
import { api, errorMessage, matchPath } from '../lib/api'
import { FormMessage, Loading } from './States'

const IDEAS = [
  'Who is batting?', 'What is the target?', 'Who is the top scorer?',
  'Who won the previous match?',
]

// How the server begins when the stored data has no answer.
// See NOT_AVAILABLE and CANNOT_ANSWER_NOW in backend/app/services/ask.py.
const isUnavailable = (answer) =>
  /^(The stored data for this match does not include|I cannot answer that|There is no)/
    .test(answer)

export default function AskMatch({ matchId }) {
  const [question, setQuestion] = useState('')
  const [pending, setPending] = useState('')
  const [error, setError] = useState('')
  const [answers, setAnswers] = useState([])

  async function ask(asked) {
    if (pending) return
    setPending(asked)
    setError('')
    try {
      const { data } = await api.post(matchPath(matchId, '/ask'), { question: asked })
      setAnswers((current) => [
        { id: current.length, question: asked, answer: data.answer }, ...current])
      setQuestion('')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setPending('')
    }
  }

  function submit(event) {
    event.preventDefault()
    ask(question.trim())
  }

  return (
    <>
      <p className="hint">
        <CircleHelp size={14} aria-hidden="true" /> Answers come only from the
        recorded balls of this match.
      </p>
      <form onSubmit={submit} className="panel-form">
        <label htmlFor="question">Your question</label>
        <div className="input-row">
          <input id="question" value={question} minLength={3} maxLength={300}
            required autoComplete="off" placeholder="How many runs has…"
            onChange={(event) => setQuestion(event.target.value)} />
          <button className="button" type="submit"
            disabled={Boolean(pending) || question.trim().length < 3}>
            {pending ? 'Asking…' : 'Ask'}
          </button>
        </div>
        <div className="ideas" role="group" aria-label="Example questions">
          {IDEAS.map((idea) => (
            <button key={idea} type="button" className="idea"
              disabled={Boolean(pending)} onClick={() => ask(idea)}>
              {idea}
            </button>
          ))}
        </div>
      </form>
      <FormMessage error={error} />
      {pending && <Loading text={`Looking up: ${pending}`} />}
      <div className="answers" role="log" aria-label="Answers">
        {answers.map((item) => (
          <article key={item.id}
            className={`answer ${isUnavailable(item.answer) ? 'unavailable' : ''}`}>
            <h3>{item.question}</h3>
            {isUnavailable(item.answer) && <span className="tag">No answer in the data</span>}
            <p>{item.answer}</p>
          </article>
        ))}
      </div>
    </>
  )
}
