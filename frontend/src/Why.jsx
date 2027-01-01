import { duration } from "./shared";

// Same order as rank_key in backend/risk.py. The first difference decides.
const CRITERIA = [
  { name: "No Travel miles", get: (r) => r.risk_miles[4], show: (v) => `${v} mi`, wins: "has fewer No Travel miles" },
  { name: "Severe miles", get: (r) => r.risk_miles[3], show: (v) => `${v} mi`, wins: "has fewer Severe miles" },
  { name: "High miles", get: (r) => r.risk_miles[2], show: (v) => `${v} mi`, wins: "has fewer High miles" },
  { name: "Average risk", get: (r) => r.avg_risk, show: (v) => v.toFixed(3), wins: "has a lower average risk" },
  { name: "Driving time", get: (r) => r.hours, show: duration, wins: "is faster" },
];

function reason(first, other, decider) {
  if (!decider) return "the two tie on every measure.";
  // Times can differ by seconds and still display the same.
  const close = decider.show(decider.get(first)) === decider.show(decider.get(other));
  return `Route 1 ${decider.wins}${close ? " (by under a minute)" : ""}.`;
}

/** Route 1 beside every other route. `routes` is in ranking order. */
export default function Why({ routes }) {
  const [first, ...others] = routes;
  const deciders = others.map((o) => CRITERIA.find((c) => c.get(first) !== c.get(o)));
  return (
    <div className="card why">
      <h2>Why Route 1?</h2>
      {others.length === 0
        ? <p>Only one route was found, so there is nothing to compare it with.</p>
        : <ul>{others.map((o, i) => <li key={o.id}><b>vs Route {i + 2}:</b> {reason(first, o, deciders[i])}</li>)}</ul>}
      <table>
        <thead>
          <tr><th scope="col">Measure</th>{routes.map((r, i) => <th scope="col" key={r.id}>Route {i + 1}</th>)}</tr>
        </thead>
        <tbody>{CRITERIA.map((c) =>
          <tr key={c.name}>
            <th scope="row">{c.name}</th>
            {routes.map((r, i) => <td key={r.id} className={i && deciders[i - 1] === c ? "decider" : undefined}>{c.show(c.get(r))}</td>)}
          </tr>)}
        </tbody>
      </table>
      {deciders.some(Boolean) && <p className="note">Highlighted: the first measure where that route differs from Route 1.</p>}
    </div>
  );
}
