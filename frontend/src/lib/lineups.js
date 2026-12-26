// Checks line-ups before they are sent. The server checks them again.
export const TEAM_SIZE = 11
export const MIN_BOWLERS = 5
export const TEAMS = ['team1', 'team2']

// The id of a player's name field in the form.
export const fieldId = (team, index) => `lineup-${team}-${index}`
export const focusLineups = () =>
  document.getElementById(fieldId('team1', 0))?.focus()

const forBothTeams = (work) =>
  Object.fromEntries(TEAMS.map((team) => [team, work(team)]))

export const blankLineups = () => forBothTeams(() =>
  Array.from({ length: TEAM_SIZE }, () => ({ name: '', is_bowler: false })))

export const isRegistered = (lineups) =>
  TEAMS.every((team) => lineups[team].length > 0)

export const countBowlers = (players) =>
  players.filter((player) => player.is_bowler).length

const tidy = (name) => name.trim().replace(/\s+/g, ' ')

// What is sent to the server. The order is the batting order.
export const tidyLineups = (lineups) => forBothTeams((team) =>
  lineups[team].map((player) => ({ ...player, name: tidy(player.name) })))

// The problem with each name and with each team's bowlers, or '' if none.
export function checkLineups(lineups) {
  const key = (player) => tidy(player.name).toLowerCase()
  const times = new Map()
  for (const player of TEAMS.flatMap((team) => lineups[team])) {
    times.set(key(player), (times.get(key(player)) || 0) + 1)
  }
  const nameProblem = (player) => {
    if (!key(player)) return 'Enter a name'
    if (!/\p{L}/u.test(player.name)) return 'A name needs letters'
    if (tidy(player.name).length > 100) return 'Use at most 100 characters'
    if (times.get(key(player)) > 1) return 'This name is entered twice'
    return ''
  }
  const names = forBothTeams((team) => lineups[team].map(nameProblem))
  const bowlers = forBothTeams((team) =>
    countBowlers(lineups[team]) < MIN_BOWLERS
      ? `Choose at least ${MIN_BOWLERS} bowlers` : '')
  const count = TEAMS.reduce((total, team) => total +
    names[team].filter(Boolean).length + (bowlers[team] ? 1 : 0), 0)
  return { names, bowlers, count }
}
