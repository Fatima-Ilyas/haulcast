import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import MapView from "./MapView";
import { COLORS, LEVELS, ROUTE_COLORS, duration, time, timeZone, worst } from "./shared";
import "./style.css";

const soon = new Date(Date.now() + 36e5 - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 16);
const FIELDS = [["origin", "Origin", "text"], ["destination", "Destination", "text"],
  ["departure", "Departure (your local time)", "datetime-local"], ["load", "Load weight (lb)", "number"]];

const Badge = ({ level }) => <span className={`badge level-${level}`} style={{ background: COLORS[level] }}>{LEVELS[level]}</span>;

// Same order as rank_key in backend/risk.py. The first difference decides.
const CRITERIA = [
  { name: "No Travel", get: (r) => r.risk_miles[4], show: (v) => `${v} mi`, wins: "has fewer No Travel miles" },
  { name: "Severe", get: (r) => r.risk_miles[3], show: (v) => `${v} mi`, wins: "has fewer Severe miles" },
  { name: "High", get: (r) => r.risk_miles[2], show: (v) => `${v} mi`, wins: "has fewer High miles" },
  { name: "Average risk", get: (r) => r.avg_risk, show: (v) => v.toFixed(3), wins: "has a lower average risk" },
  { name: "Time", get: (r) => r.hours, show: duration, wins: "is faster" },
];

function Why({ first, second }) {
  const decider = CRITERIA.find((c) => c.get(first) !== c.get(second));
  return (
    <div className="card why">
      <p><b>Why Route 1?</b> {decider ? `It ${decider.wins} than Route 2.` : "It ties with Route 2 on every measure."}</p>
      <p className="compare">Route 1 vs Route 2: {CRITERIA.map((c) =>
        <span key={c.name} className={c === decider ? "decider" : undefined}>{c.name} {c.show(c.get(first))} vs {c.show(c.get(second))}</span>)}
      </p>
    </div>
  );
}

function RouteCard({ route, index, pressed, onClick }) {
  return (
    <button type="button" className="card route" aria-pressed={pressed} onClick={onClick}>
      <span className="row"><i className="swatch" style={{ background: ROUTE_COLORS[index] }} /><b>Route {index + 1}</b>{index === 0 && <span className="tag">Recommended</span>}<span className="worst">Worst: <Badge level={worst(route)} /></span></span>
      <span className="stats">
        <span><small>Distance</small>{route.miles} mi</span>
        <span><small>Duration</small>{duration(route.hours)}</span>
        <span><small>Average risk</small>{route.avg_risk.toFixed(2)}</span>
      </span>
      <span className="bar">{route.risk_miles.map((m, l) => <i key={l} style={{ flex: m, background: COLORS[l] }} />)}</span>
      <span className="miles">{route.risk_miles.map((m, l) => m > 0 && <span key={l}><i style={{ background: COLORS[l] }} />{LEVELS[l]} {m} mi</span>)}</span>
    </button>
  );
}

function App() {
  const [form, setForm] = useState({ origin: "Denver, CO", destination: "Cheyenne, WY", departure: soon, load: 35000, interval: 25 });
  const [plan, setPlan] = useState(null), [selected, setSelected] = useState(0), [hour, setHour] = useState(0);
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [playing, setPlaying] = useState(false);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  useEffect(() => {
    if (!playing) return;
    const id = setInterval(() => setHour((h) => Math.min(h + 1, 48)), 600);
    return () => clearInterval(id);
  }, [playing]);
  useEffect(() => { if (hour === 48) setPlaying(false); }, [hour]);

  function togglePlay() {
    if (!playing && hour === 48) setHour(0);
    setPlaying(!playing);
  }

  async function submit(e) {
    e.preventDefault();
    setBusy(true); setError(""); setPlaying(false);
    try {
      const res = await fetch("/api/plan", { method: "POST", body: JSON.stringify({ ...form, departure: new Date(form.departure).toISOString() }) });
      const data = await res.json().catch(() => ({ error: `The server returned an error (${res.status}). Try again.` }));
      if (!res.ok) throw new Error(data.error);
      setPlan(data); setSelected(data.routes[0].id); setHour(0);
    } catch (err) { setError(err.message); }
    setBusy(false);
  }

  const best = plan?.routes[0];
  const route = plan?.routes.find((r) => r.id === selected);
  const zoneDate = new Date(plan?.departure ?? (form.departure || Date.now()));
  return (
    <>
      <header>
        <div><h1>Haulcast</h1><p>Weather-aware truck routing</p></div>
        <p className="zone">Times shown in {timeZone(zoneDate)}</p>
      </header>
      <main>
        <aside>
          <form className="card" onSubmit={submit}>
            {FIELDS.map(([k, label, type]) => <label key={k} className={k}>{label}<input required type={type} value={form[k]} onChange={set(k)} /></label>)}
            <label className="interval">Check weather every
              <select value={form.interval} onChange={set("interval")}>{[10, 25, 50].map((n) => <option key={n} value={n}>{n} miles</option>)}</select>
            </label>
            <button className="primary" disabled={busy}>{busy ? "Checking routes…" : "Compare routes"}</button>
          </form>
          <div className="alerts">
            {error && <p role="alert" className="alert">{error}</p>}
            {best?.risk_miles[4] > 0 && <p className="alert">Every route has No Travel conditions. Delay this trip.</p>}
            {plan && plan.routes.length < 3 && <p className="alert">Only {plan.routes.length} distinct truck route(s) found.</p>}
          </div>
          {plan && <div className="results">
            {plan.routes.length > 1 && <Why first={plan.routes[0]} second={plan.routes[1]} />}
            {plan.routes.map((r, i) => <RouteCard key={r.id} route={r} index={i} pressed={r.id === selected} onClick={() => setSelected(r.id)} />)}
            {route && <div className="card checkpoints">
              <h2>Route {plan.routes.indexOf(route) + 1} checkpoints</h2>
              <div className="scroll">
                <table>
                  <thead><tr><th>Mile</th><th>ETA</th><th>Wind</th><th>Risk</th></tr></thead>
                  <tbody>{route.checkpoints.map((p, i) =>
                    <tr key={i}><td>{p.mile}</td><td>{time(p.eta)}</td><td>{Math.round(p.wind)} mph</td><td><Badge level={p.risk} /></td></tr>)}
                  </tbody>
                </table>
              </div>
            </div>}
          </div>}
        </aside>
        <section>
          <MapView plan={plan} selected={selected} onSelect={setSelected} hour={hour} />
          {plan && <div className="slider">
            <div className="row">
              <button type="button" className="primary play" onClick={togglePlay}>{playing ? "Pause" : "Play"}</button>
              <label>Corridor forecast: +{hour} h, {time(Date.parse(plan.departure) + hour * 36e5)}
                <input type="range" min="0" max="48" value={hour} onChange={(e) => { setPlaying(false); setHour(+e.target.value); }} />
              </label>
            </div>
            <div>Highest in corridor: {["mph wind", "in/hr rain", "in/hr snow"].map((unit, k) =>
              `${Math.max(...plan.heat.map((c) => c.wx[hour][k])).toFixed(k ? 2 : 0)} ${unit}`).join(", ")}</div>
            <div className="legend">
              {LEVELS.map((l, i) => <em key={l} style={{ borderColor: COLORS[i] }}>{l}</em>)}
              <small>Solid line: selected route. Dashed: other routes.</small>
            </div>
          </div>}
        </section>
      </main>
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
