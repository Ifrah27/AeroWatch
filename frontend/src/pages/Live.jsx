import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Pause, Play, RotateCcw, SkipForward, FastForward } from "lucide-react";
import { Line, LineChart, ResponsiveContainer, YAxis } from "recharts";
import VideoPlayer from "../VideoPlayer.jsx";
import { Analysis, Counts, Empty, ObjectList, EventList, FrameView, PageHead, Panel, Severity, SiteMap } from "../components.jsx";
import { api, cap, count } from "../lib.js";
import { EMPTY_REPLAY, useStore } from "../store.js";

function nextMinute(ts) {
  const d = new Date(ts);
  d.setMinutes(d.getMinutes() + 1);
  return d.toTimeString().slice(0, 5);
}

function Inject({ total, current, onSend }) {
  const { meta, data } = useStore();
  const [form, setForm] = useState({ location: Object.keys(meta.zones)[0], time: "", text: "A blue Ford F150 truck and two people", hold: 2, altitude: 40, battery: 80 });
  const [parsed, setParsed] = useState([]);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const time = form.time || nextMinute((current || data.frames[0]).timestamp);

  useEffect(() => {
    const ctl = new AbortController();
    const t = setTimeout(() => api("/parse", { text: form.text }, ctl.signal).then(setParsed).catch(() => {}), 250);
    return () => { clearTimeout(t); ctl.abort(); };
  }, [form.text]);

  const submit = (e) => {
    e.preventDefault();
    onSend({ ...form, time, after: total, hold: +form.hold, altitude: +form.altitude, battery: +form.battery });
    setForm({ ...form, time: "" });
  };
  return (
    <form className="form" onSubmit={submit}>
      <label className="full">What the drone sees
        <input required maxLength={300} value={form.text} onChange={set("text")} />
        <small className="muted">Recognised: {parsed.map((p) => `${p.count} × ${p.label}`).join(", ") || "no objects"}</small>
      </label>
      <label>Zone<select value={form.location} onChange={set("location")}>{Object.keys(meta.zones).map((z) => <option key={z} value={z}>{cap(z)}</option>)}</select></label>
      <label>Time<input type="time" required value={time} onChange={set("time")} /></label>
      <label>Stays (min)<input type="number" min="0" max="30" required value={form.hold} onChange={set("hold")} /></label>
      <label>Altitude (m)<input type="number" min="0" max="500" required value={form.altitude} onChange={set("altitude")} /></label>
      <label>Battery (%)<input type="number" min="0" max="100" required value={form.battery} onChange={set("battery")} /></label>
      <div className="full"><button className="btn primary">Send frame</button></div>
    </form>
  );
}

export default function Live() {
  const { scenario, data, replay, setReplay, overrides } = useStore();
  const [state, setState] = useState(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1500);
  const [error, setError] = useState("");
  const total = data.frames.length;
  const pos = replay.position;
  const go = (n) => setReplay((r) => ({ ...r, position: Math.min(total, Math.max(0, n)), injected: r.injected.filter((i) => i.after <= n) }));

  useEffect(() => {
    const ctl = new AbortController();
    api(`/${scenario}/replay`, { ...replay, overrides }, ctl.signal)
      .then((s) => { setState(s); setError(""); })
      .catch((e) => e.name !== "AbortError" && (setError(e.message), setPlaying(false)));
    return () => ctl.abort();
  }, [scenario, replay, overrides]);

  useEffect(() => {
    if (!playing) return;
    if (pos >= total) return setPlaying(false);
    const t = setTimeout(() => go(pos + 1), speed);
    return () => clearTimeout(t);
  }, [playing, pos, speed]);

  const seen = useRef(null);
  const [fresh, setFresh] = useState(null);
  useEffect(() => {
    if (!state) return;
    const n = state.alerts.length;
    if (seen.current !== null && n > seen.current && n - seen.current <= 3) setFresh(state.alerts[n - 1]);
    if (n === 0) setFresh(null);
    seen.current = n;
  }, [state]);
  useEffect(() => {
    if (!fresh) return;
    const t = setTimeout(() => setFresh(null), 5000);
    return () => clearTimeout(t);
  }, [fresh]);

  const [mode, setMode] = useState("frame");
  const f = state?.current;
  const clip = f && data.videos.find((v) => v.id === f.video);
  const alertCounts = {};
  state?.alerts.forEach((a) => (alertCounts[a.location] = (alertCounts[a.location] || 0) + 1));
  const changed = overrides.disabled.length + Object.keys(overrides.thresholds).length + (overrides.closes ? 1 : 0);

  return <>
    <PageHead title="Live replay">
      {changed > 0 && <Link className="btn" to="/rules">{count(changed, "rule change")} active</Link>}
    </PageHead>

    <div className="player panel">
      <button className="btn primary" onClick={() => { if (pos >= total) go(1); setPlaying(!playing); }}>
        {playing ? <><Pause size={16} /> Pause</> : <><Play size={16} /> Play</>}
      </button>
      <button className="btn" disabled={pos >= total} onClick={() => go(pos + 1)}><SkipForward size={16} /> Next</button>
      <button className="btn" disabled={pos >= total} onClick={() => go(total)}><FastForward size={16} /> End</button>
      <button className="icon-btn" aria-label="Restart" title="Restart" onClick={() => { setPlaying(false); setReplay(EMPTY_REPLAY); }}><RotateCcw size={17} /></button>
      <input type="range" aria-label="Replay position" min="0" max={total} value={pos} onChange={(e) => go(+e.target.value)} />
      <span className="num nowrap">{pos} / {total}</span>
      <select aria-label="Speed" value={speed} onChange={(e) => setSpeed(+e.target.value)}>
        <option value={3000}>0.5×</option><option value={1500}>1×</option><option value={600}>2.5×</option>
      </select>
    </div>
    {error && <p className="error">{error}</p>}

    <div className="grid g-main">
      <div className="stack">
        <Panel title={f ? `${cap(f.location)} at ${f.clock}` : "Camera feed"} action={f?.segment === "custom" ? <span className="tag">Custom frame</span> : clip && <div className="segmented small">{["frame", "video"].map((m) => <button key={m} aria-pressed={mode === m} onClick={() => setMode(m)}>{cap(m)}</button>)}</div>}>
          {f ? <div className="detail">
            <div className="feed-wrap">
              {mode === "video" && clip ? <VideoPlayer clip={clip} /> : <FrameView frame={f} />}
              {fresh && <button className={`toast sev-bg-${fresh.severity}`} onClick={() => setFresh(null)}>{fresh.message}</button>}
            </div>
            <Analysis frame={f} />
            <Counts counts={f.counts} />
            <ObjectList key={f.id} frame={f} limit={4} />
          </div> : <Empty>Press Play to start feeding frames to the analyst.</Empty>}
        </Panel>
        {f && <div className="telemetry">
          {[["Altitude", f.altitude, "m", "altitude", "#2563eb"], ["Battery", f.battery, "%", "battery", "#0d9488"]].map(([n, v, u, k, c]) => (
            <div className="stat" key={k}>
              <span>{n}</span><strong>{v}{u === "%" ? u : ` ${u}`}</strong>
              <ResponsiveContainer width="100%" height={40}>
                <LineChart data={state.track}><YAxis hide domain={["dataMin - 2", "dataMax + 2"]} /><Line dataKey={k} stroke={c} dot={false} strokeWidth={2} isAnimationActive={false} /></LineChart>
              </ResponsiveContainer>
            </div>
          ))}
          <div className="stat"><span>Objects in view</span><strong>{f.objects.length}</strong><small>{cap(f.context.period)}</small></div>
        </div>}
        <Panel title="Send a custom frame">
          <Inject total={pos} current={f} onSend={(i) => { setPlaying(false); if (replay.injected.length >= 50) return setError("Limit of 50 custom frames reached. Restart the replay to add more."); setReplay((r) => ({ ...r, injected: [...r.injected, i] })); }} />
        </Panel>
      </div>
      <div className="stack">
        <Panel title="Drone position"><SiteMap active={f?.location} alertCounts={alertCounts} /></Panel>
        <Panel title={`Alerts (${state?.alerts.length || 0})`} flush>
          {!state?.alerts.length ? <Empty>No alerts so far.</Empty> :
            <ul className="alert-rows scroll">
              {[...state.alerts].reverse().map((a, i) => (
                <li key={i}><div className="row-pad"><div><Severity level={a.severity} /><strong>{a.message}</strong><p className="muted">{a.recommendation}</p></div></div></li>
              ))}
            </ul>}
        </Panel>
        <Panel title="Log" flush><div className="scroll"><EventList events={[...(state?.events || [])].reverse()} /></div></Panel>
      </div>
    </div>
  </>;
}
