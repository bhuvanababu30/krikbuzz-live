import { useState } from 'react'
import { api, errorMessage, matchPath } from '../lib/api'
import {
  blankLineups, checkLineups, countBowlers, fieldId, isRegistered, MIN_BOWLERS,
  TEAMS, tidyLineups,
} from '../lib/lineups'
import { FormMessage } from './States'

function SavedTeam({ name, players }) {
  return (
    <div className="lineup">
      <h4>{name}</h4>
      <ol>
        {players.map((player) => (
          <li key={player.name}>
            {player.name} {player.is_bowler && <span className="tag">Bowler</span>}
          </li>
        ))}
      </ol>
    </div>
  )
}

function TeamFields({ team, name, players, problems, onChange }) {
  const change = (index, fields) => onChange(players.map(
    (player, at) => (at === index ? { ...player, ...fields } : player)))
  const bowlerProblem = problems?.bowlers[team]

  return (
    <fieldset className="field lineup">
      <legend>{name}</legend>
      <p className={`hint ${bowlerProblem ? 'problem' : ''}`}>
        Bowlers: {countBowlers(players)} of at least {MIN_BOWLERS}.
        {bowlerProblem && ` ${bowlerProblem}.`}
      </p>
      <ol>
        {players.map((player, index) => {
          const id = fieldId(team, index)
          const problem = problems?.names[team][index]
          return (
            <li key={id} className="lineup-row">
              <span aria-hidden="true">{index + 1}</span>
              <label htmlFor={id} className="visually-hidden">{`${name} player ${index + 1}`}</label>
              <input id={id} value={player.name} maxLength={100}
                autoComplete="off" aria-invalid={problem ? 'true' : undefined}
                aria-describedby={problem ? `${id}-problem` : undefined}
                onChange={(event) => change(index, { name: event.target.value })} />
              <label className="check">
                <input type="checkbox" checked={player.is_bowler}
                  aria-label={`Bowls: ${name} player ${index + 1}`}
                  onChange={(event) => change(index, { is_bowler: event.target.checked })} />
                Bowls
              </label>
              {problem && <small id={`${id}-problem`} className="problem">{problem}</small>}
            </li>
          )
        })}
      </ol>
    </fieldset>
  )
}

// `draft` holds unsaved changes, or null. `lockedReason` says why the line-ups
// cannot change, or is ''.
export default function Lineups({
  match, saved, lockedReason, draft, onDraft, onSaved,
}) {
  const [busy, setBusy] = useState(false)
  const [checked, setChecked] = useState(false)
  const [message, setMessage] = useState({})
  const registered = isRegistered(saved)
  const editing = !lockedReason && (draft !== null || !registered)
  const lineups = draft ?? blankLineups()
  const problems = checked ? checkLineups(lineups) : null

  function edit(next) {
    setMessage({})
    setChecked(false)
    onDraft(next)
  }

  async function submit(event) {
    event.preventDefault()
    const { names, count } = checkLineups(lineups)
    setChecked(true)
    if (count) {
      setMessage({ error: `The line-ups are not saved. ${count === 1
        ? 'One thing needs' : `${count} things need`} to be corrected above.` })
      const wrong = TEAMS.flatMap((team) => names[team].map(
        (problem, index) => problem && fieldId(team, index))).find(Boolean)
      if (wrong) document.getElementById(wrong).focus()
      return
    }
    setBusy(true)
    setMessage({})
    try {
      const { data } = await api.put(
        matchPath(match.id, '/lineups'), tidyLineups(lineups))
      onSaved(data)
      setChecked(false)
      setMessage({ success: 'The line-ups are saved. Please check them.' })
    } catch (error) {
      setMessage({ error: errorMessage(error) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section>
      <h3>Line-ups</h3>
      {editing ? (
        <form onSubmit={submit} noValidate>
          <p className="hint">
            Enter both teams in batting order and tick everyone who may bowl.
            Line-ups cannot change after the first ball.
          </p>
          <fieldset className="field lineups" disabled={busy}>
            <legend className="visually-hidden">Both teams</legend>
            {TEAMS.map((team) => (
              <TeamFields key={team} team={team} name={match[team]}
                players={lineups[team]} problems={problems}
                onChange={(players) => onDraft({ ...lineups, [team]: players })} />
            ))}
          </fieldset>
          <FormMessage {...message} />
          <div className="actions">
            <button className="button" type="submit" disabled={busy}>
              {busy ? 'Saving…' : 'Save line-ups'}
            </button>
            {registered && (
              <button className="button secondary" type="button" disabled={busy}
                onClick={() => edit(null)}>
                Cancel
              </button>
            )}
          </div>
        </form>
      ) : (
        <>
          <FormMessage {...message} />
          {registered ? (
            <div className="lineups">
              {TEAMS.map((team) => (
                <SavedTeam key={team} name={match[team]} players={saved[team]} />
              ))}
            </div>
          ) : (
            <p className="hint">This match has no line-ups.</p>
          )}
          {lockedReason ? <p className="hint">{lockedReason}</p> : (
            <button className="button secondary" type="button"
              onClick={() => edit(saved)}>
              Change line-ups
            </button>
          )}
        </>
      )}
    </section>
  )
}
