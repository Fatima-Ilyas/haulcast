import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import MapView from "./MapView";
import Why from "./Why";
import { COLORS, LEVELS, ROUTE_COLORS, duration, time, timeZone, worst } from "./shared";
import "./style.css";

const soon = new Date(Date.now() + 36e5 - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 16);
const FIELDS = [["origin", "Origin", "text"], ["destination", "Destination", "text"],
  ["departure", "Departure (your local time)", "datetime-local"], ["load", "Load weight (lb)", "number"]];

const Badge = ({ level }) => <span className={`badge level-${level}`} style={{ background: COLORS[level] }}>{LEVELS[level]}</span>;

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
  const [retry, setRetry] = useState(null); // {body, seconds} while waiting out the weather rate limit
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

  useEffect(() => {
    if (!retry) return;
    if (retry.seconds === 0) {
      setRetry(null);
      requestPlan(retry.body, false);
      return;
    }
    const id = setTimeout(() => setRetry({ ...retry, seconds: retry.seconds - 1 }), 1000);
    return () => clearTimeout(id);
  }, [retry]);

  // The wait happens here, not on the server, so no request comes near the proxy's 120 s limit.
  async function requestPlan(body, mayRetry) {
    setBusy(true); setError(""); setPlaying(false);
    try {
      const res = await fetch("/api/plan", { method: "POST", body });
      const data = await res.json().catch(() => ({ error: `The server returned an error (${res.status}). Try again.` }));
      if (res.status === 429 && data.retry_after) {
        if (mayRetry) return setRetry({ body, seconds: data.retry_after }); // stays busy
        throw new Error(`${data.error} Wait a minute, then try again.`);
      }
      if (!res.ok) throw new Error(data.error);
      setPlan(data); setSelected(data.routes[0].id); setHour(0);
    } catch (err) { setError(err.message); }
    setBusy(false);
  }

  function submit(e) {
    e.preventDefault();
    requestPlan(JSON.stringify({ ...form, departure: new Date(form.departure).toISOString() }), true);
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
            {retry && <p role="status" className="alert">The weather service's per-minute limit was reached. Retrying in {retry.seconds} s.</p>}
            {best?.risk_miles[4] > 0 && <p className="alert">Every route has No Travel conditions. Delay this trip.</p>}
            {plan && plan.routes.length < 3 && <p className="alert">Only {plan.routes.length} distinct truck route(s) found.</p>}
          </div>
          {plan && <div className="results">
            <Why routes={plan.routes} />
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
