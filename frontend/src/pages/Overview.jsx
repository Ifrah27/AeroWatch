import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import VideoPlayer from "../VideoPlayer.jsx";
import { Analysis, Counts, Crop, Empty, FrameView, PageHead, Panel, Severity, SiteMap, Swatch, Thumb, EventList } from "../components.jsx";
import { ZONE_COLORS, cap, count, vehiclesIn } from "../lib.js";
import { useStore } from "../store.js";

export function ActivityChart({ frames, locations }) {
  const [metric, setMetric] = useState("people");
  const split = frames.findIndex((f, i) => i && new Date(f.timestamp) - new Date(frames[i - 1].timestamp) > 2 * 3600e3);
  const [part, setPart] = useState(0);
  const rows = split < 0 ? frames : part === 0 ? frames.slice(0, split) : frames.slice(split);
  const data = rows.map((f) => ({
    t: +new Date(f.timestamp),
    [f.location]: metric === "people" ? f.counts.person || 0 : vehiclesIn(f.counts),
  }));
  const fmt = (t) => new Date(t).toTimeString().slice(0, 5);
  const label = (list) => `${list[0].clock} to ${list.at(-1).clock}`;
  return (
    <Panel title="Activity over time" action={
      <div className="actions">
        {split > 0 && <select aria-label="Session" value={part} onChange={(e) => setPart(+e.target.value)}>
          <option value={0}>{label(frames.slice(0, split))}</option>
          <option value={1}>{label(frames.slice(split))}</option>
        </select>}
        <div className="segmented small">
          {["people", "vehicles"].map((m) => <button key={m} aria-pressed={metric === m} onClick={() => setMetric(m)}>{cap(m)}</button>)}
        </div>
      </div>}>
      <ResponsiveContainer width="100%" height={280}>
        <LineChart data={data} margin={{ left: -20, right: 10, top: 5 }}>
          <CartesianGrid vertical={false} stroke="#eef0f3" />
          <XAxis dataKey="t" type="number" scale="time" domain={["dataMin", "dataMax"]} tickFormatter={fmt} tick={{ fontSize: 12 }} tickLine={false} axisLine={false} />
          <YAxis allowDecimals={false} tick={{ fontSize: 12 }} tickLine={false} axisLine={false} />
          <Tooltip labelFormatter={fmt} />
          <Legend iconType="plainline" wrapperStyle={{ fontSize: 12 }} />
          {locations.map((l) => <Line key={l} dataKey={l} name={cap(l)} stroke={ZONE_COLORS[l]} strokeWidth={2} dot={{ r: 3 }} connectNulls isAnimationActive={false} />)}
        </LineChart>
      </ResponsiveContainer>
    </Panel>
  );
}

export default function Overview() {
  const { data, byId, locations, openFrame, isReviewed, meta } = useStore();
  const nav = useNavigate();
  const [zone, setZone] = useState(null);
  const alertCounts = {};
  data.alerts.forEach((a) => (alertCounts[a.location] = (alertCounts[a.location] || 0) + 1));
  const open = data.alerts.filter((a) => !isReviewed(a));
  const high = data.alerts.filter((a) => a.severity === "high").length;
  const peakPeople = Math.max(0, ...data.frames.map((f) => f.counts.person || 0));
  const peakVehicles = Math.max(0, ...data.frames.map((f) => vehiclesIn(f.counts)));

  const busiest = (loc) => data.frames.filter((f) => f.location === loc)
    .reduce((best, f) => (!best || score(f) > score(best) ? f : best), null);
  const score = (f) => (f.counts.person || 0) * 3 + vehiclesIn(f.counts) * 0.2 + (f.activity ? 5 : 0);
  const focus = busiest(zone || data.alerts[0]?.location || locations[0]);
  const [ci, setCi] = useState(() => Math.max(0, data.videos.findIndex((v) => v.id === byId[data.alerts[0]?.frame_id]?.video)));
  const clip = data.videos[ci];
  const [fi, setFi] = useState(() => Math.max(0, data.frames.findIndex((f) => f.id === data.alerts[0]?.frame_id)));
  const shown = clip ? clip.frames.map((i) => byId[i]).sort((a, b) => score(b) - score(a))[0] : data.frames[fi];
  const maxPeak = Math.max(...data.stats.map((s) => s.frames), 0);

  return <>
    <PageHead title="Overview">
      <Link className="btn primary" to="/live">Replay patrol</Link>
    </PageHead>
    <p className="summary">{data.summary}</p>

    <section className="panel hero">
      <div className="hero-media">
        {clip ? <VideoPlayer clip={clip} loop={false} onEnded={() => setCi((ci + 1) % data.videos.length)} /> : <FrameView frame={shown} />}
      </div>
      <div className="hero-side">
        {clip ? <>
          <h2>{clip.clock} {cap(clip.title)}</h2>
          <p>{clip.summary}</p>
          <div><h4>{cap(shown.location)}</h4><Analysis frame={{ ...shown, activity: "" }} compact /></div>
          <div className="actions">
            <Link className="btn small primary" to={`/videos?id=${clip.id}`}>Open video</Link>
            <button className="btn small" onClick={() => setCi((ci + 1) % data.videos.length)}>Next clip</button>
            <button className="btn small" onClick={() => openFrame(shown.id)}>Frame details</button>
          </div>
        </> : <>
          <h2>{cap(shown.location)} at {shown.clock}</h2>
          <Analysis frame={shown} />
          <div className="actions">
            <button className="btn small primary" onClick={() => openFrame(shown.id)}>Frame details</button>
            <button className="btn small" onClick={() => setFi((fi + 1) % data.frames.length)}>Next frame</button>
          </div>
        </>}
      </div>
    </section>

    <div className="stats">
      <Link to="/alerts" className="stat"><span>Open alerts</span><strong>{open.length}</strong><small>{high ? `${high} high severity` : `${data.alerts.length - open.length} reviewed`}</small></Link>
      <Link to="/events" className="stat"><span>Events logged</span><strong>{data.events.length}</strong><small>across {count(locations.length, "zone")}</small></Link>
      <Link to="/frames" className="stat"><span>Frames indexed</span><strong>{data.frames.length}</strong><small>{count(data.stats.length, "object type")}</small></Link>
      <div className="stat"><span>Peak vehicles in view</span><strong>{peakVehicles}</strong><small>Peak people: {peakPeople}</small></div>
    </div>

    <div className="grid g-main">
      <Panel title="Priority alerts" flush action={<Link to="/alerts">All alerts</Link>}>
        {!open.length ? <Empty>All alerts have been reviewed.</Empty> :
          <ul className="alert-rows">
            {open.slice(0, 4).map((a) => (
              <li key={a.alert_id}>
                <button onClick={() => nav(`/alerts?id=${a.alert_id}`)}>
                  <Thumb frame={byId[a.frame_id]} />
                  <div><Severity level={a.severity} /><strong>{a.message}</strong><p className="muted clamp">{byId[a.frame_id]?.description}</p><p>{a.recommendation}</p></div>
                </button>
              </li>
            ))}
          </ul>}
      </Panel>
      <Panel title="Campus zones">
        <SiteMap alertCounts={alertCounts} selected={focus?.location} onSelect={(z) => busiest(z) && setZone(z)} />
        {focus && <button className="zone-peek" onClick={() => openFrame(focus.id)}>
          <FrameView frame={focus} thumb />
          <div><strong>{cap(focus.location)} at {focus.clock}</strong><p className="muted">{focus.activity ? cap(focus.activity) : meta.zones[focus.location].description}</p><Counts counts={focus.counts} /></div>
        </button>}
      </Panel>
    </div>

    <div className="grid g-main">
      <ActivityChart frames={data.frames} locations={locations} />
      <Panel title="Objects seen">
        <ul className="bars">
          {data.stats.map((s) => (
            <li key={s.type}>
              <Link to={`/frames?q=${s.type}`}>
                <span><Swatch type={s.type} />{cap(s.type)}</span>
                <span className="muted">{count(s.frames, "frame")}</span>
                <div className="bar"><div style={{ width: `${(s.frames / maxPeak) * 100}%` }} /></div>
                {s.breakdown?.length > 0 && <small className="muted span2">{s.breakdown.slice(0, 3).map((b) => b.name).join(", ")}</small>}
              </Link>
            </li>
          ))}
        </ul>
      </Panel>
    </div>

    {data.vehicles.length > 0 && <Panel title="Followed vehicles" action={<Link to="/vehicles">All vehicles</Link>}>
      <div className="veh-strip">{data.vehicles.slice(0, 6).map((v) => (
        <Link key={v.label} to={`/vehicles?v=${encodeURIComponent(v.label)}`}>
          <Crop src={v.crop} type={v.type} />
          <div><strong>{cap(v.label)}</strong><span className="muted">{count(v.visits.length, "sighting")}, last at {v.visits.at(-1).location}</span></div>
        </Link>))}
      </div>
    </Panel>}

    <Panel title="Latest events" flush action={<Link to="/events">Full log</Link>}>
      <EventList events={[...data.events].reverse()} limit={6} />
    </Panel>
  </>;
}
