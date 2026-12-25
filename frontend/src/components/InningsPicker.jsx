import { useState } from 'react'

// Follows the innings being played until the user picks one.
export default function InningsPicker({ game, children }) {
  const [picked, setPicked] = useState(null)
  const number = picked ?? game.currentInnings

  return (
    <>
      <div className="segmented" role="group" aria-label="Innings">
        {game.innings.map((innings) => (
          <button key={innings.number} type="button"
            aria-pressed={innings.number === number}
            onClick={() => setPicked(
              innings.number === game.currentInnings ? null : innings.number)}>
            {innings.battingTeam}
          </button>
        ))}
      </div>
      {children(game.innings[number - 1])}
    </>
  )
}
