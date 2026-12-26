import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  blankLineups, checkLineups, isRegistered, tidyLineups,
} from './lineups.js'

const team = (letter) => Array.from({ length: 11 }, (_, index) => ({
  name: `${letter} Player ${index + 1}`, is_bowler: index >= 6,
}))
const lineups = () => ({ team1: team('A'), team2: team('B') })

test('complete line-ups have no problems', () => {
  assert.equal(checkLineups(lineups()).count, 0)
  assert.equal(isRegistered(lineups()), true)
  assert.equal(isRegistered({ team1: [], team2: [] }), false)
})

test('an empty form names every problem', () => {
  const { names, bowlers, count } = checkLineups(blankLineups())
  assert.deepEqual([names.team1.length, names.team2.length], [11, 11])
  assert.equal(names.team2[10], 'Enter a name')
  assert.equal(bowlers.team1, 'Choose at least 5 bowlers')
  assert.equal(count, 24)
})

test('bad names are refused', () => {
  for (const [name, problem] of [
    ['   ', 'Enter a name'], ['1234', 'A name needs letters'],
    ['x'.repeat(101), 'Use at most 100 characters'],
  ]) {
    const teams = lineups()
    teams.team1[2].name = name
    const { names, count } = checkLineups(teams)
    assert.deepEqual([names.team1[2], count], [problem, 1])
  }
  const teams = lineups()
  teams.team1[0].name = 'ரவி'
  teams.team1[1].name = "K. L. O'Neil-Rao"
  assert.equal(checkLineups(teams).count, 0)
})

test('the same name is found in one team, across teams, in any case', () => {
  for (const [side, index] of [['team1', 5], ['team2', 0]]) {
    const teams = lineups()
    teams[side][index].name = '  a  PLAYER 1 '
    const { names, count } = checkLineups(teams)
    assert.equal(count, 2)
    assert.equal(names.team1[0], 'This name is entered twice')
    assert.equal(names[side][index], 'This name is entered twice')
  }
})

test('each team needs five bowlers', () => {
  const teams = lineups()
  teams.team2[10].is_bowler = false
  const { bowlers, count } = checkLineups(teams)
  assert.deepEqual([bowlers.team1, bowlers.team2, count],
    ['', 'Choose at least 5 bowlers', 1])
})

test('names are tidied and keep their order', () => {
  const teams = lineups()
  teams.team1[0].name = '  Asha   Rao '
  const { team1 } = tidyLineups(teams)
  assert.equal(team1[0].name, 'Asha Rao')
  assert.deepEqual(team1.slice(1), teams.team1.slice(1))
})
