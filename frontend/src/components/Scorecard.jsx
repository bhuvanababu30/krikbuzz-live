import InningsPicker from './InningsPicker'
import { Empty } from './States'

function CardTable({ title, columns, rows }) {
  return (
    <div className="table-scroll" tabIndex={0} role="group" aria-label={title}>
      <table>
        <caption>{title}</caption>
        <thead>
          <tr>
            {columns.map(([heading, full]) => (
              <th key={heading} scope="col">
                {full ? <abbr title={full}>{heading}</abbr> : heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(([name, note, ...cells]) => (
            <tr key={name}>
              <th scope="row">{name}{note && <small>{note}</small>}</th>
              {cells.map((cell, index) => <td key={index}>{cell}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const BATTING = [
  ['Batter'], ['R', 'Runs'], ['B', 'Balls'], ['4s', 'Fours'], ['6s', 'Sixes'],
  ['SR', 'Strike rate'],
]
const BOWLING = [
  ['Bowler'], ['O', 'Overs'], ['R', 'Runs'], ['W', 'Wickets'], ['Wd', 'Wides'],
  ['Nb', 'No-balls'], ['Econ', 'Economy'],
]

export default function Scorecard({ game }) {
  return (
    <InningsPicker game={game}>
      {(innings) => innings.balls.length === 0 ? (
        <Empty>{innings.battingTeam} have not batted yet.</Empty>
      ) : (
        <>
          <p className="card-total">
            <strong>{innings.runs}/{innings.wickets}</strong> in {innings.overs} overs
            {' '}· extras {innings.extras}{innings.ended && ` · ${innings.ended}`}
          </p>
          <CardTable title={`${innings.battingTeam} batting`} columns={BATTING}
            rows={innings.batting.map((p) => [
              p.name, p.out || 'not out', p.runs, p.balls, p.fours, p.sixes,
              p.strikeRate,
            ])} />
          <CardTable title={`${innings.bowlingTeam} bowling`} columns={BOWLING}
            rows={innings.bowling.map((p) => [
              p.name, null, p.overs, p.runs, p.wickets, p.wides, p.noBalls,
              p.economy,
            ])} />
        </>
      )}
    </InningsPicker>
  )
}
