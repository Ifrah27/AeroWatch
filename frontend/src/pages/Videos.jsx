import { useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Play } from "lucide-react";
import { Empty, EventList, FrameView, PageHead, Panel, Severity, Swatch } from "../components.jsx";
import VideoPlayer from "../VideoPlayer.jsx";
import { cap, clockAt, count } from "../lib.js";
import { useStore } from "../store.js";

export default function Videos() {
  const { data, byId, openFrame } = useStore();
  const [params, setParams] = useSearchParams();
  const [boxes, setBoxes] = useState(true);
  const [zones, setZones] = useState(false);
  const [auto, setAuto] = useState(false);
  const [focus, setFocus] = useState(null);
  const [now, setNow] = useState(0);
  const ref = useRef(null);
  const clips = data.videos;
  const clip = clips.find((c) => c.id === params.get("id")) || clips[0];

  if (!clip) return <>
    <PageHead title="Videos" />
    <Panel><Empty>The night drill is made of text-described frames, so it has no video. Switch to Recorded patrol to watch footage, or open the frames.
      <Link className="btn" to="/frames">Open frames</Link></Empty></Panel>
  </>;

  const pick = (id) => { setFocus(null); setParams({ id }, { replace: true }); };
  const seek = (t) => { if (ref.current) { ref.current.currentTime = Math.min(t, clip.duration - 0.5); ref.current.play().catch(() => {}); } };
  const frames = clip.frames.map((i) => byId[i]);
  const segIds = new Set(data.frames.filter((f) => f.segment === clip.segment).map((f) => f.id));
  const alerts = data.alerts.filter((a) => segIds.has(a.frame_id));
  const events = data.events.filter((e) => segIds.has(e.frame_id));
  const movers = clip.tracks.filter((t) => t.moving).sort((a, b) => (a.type === "person") - (b.type === "person"));
  const notable = [...movers, ...clip.tracks.filter((t) => !t.moving && t.type !== "car")].slice(0, 12);

  return <>
    <PageHead title="Videos" sub={`${count(clips.length, "clip")} from the patrol, one per flight segment`} />
    <div className="grid g-main">
      <div className="stack">
        <Panel title={`${clip.clock} ${cap(clip.title)}`}>
          <div className="detail">
            <VideoPlayer clip={clip} boxes={boxes} zones={zones} videoRef={ref} focus={focus} loop={!auto}
              onTime={(t) => setNow(Math.floor(t))} onEnded={() => auto && pick(clips[(clips.indexOf(clip) + 1) % clips.length].id)} />
            <div className="toolbar">
              <label className="check"><input type="checkbox" checked={boxes} onChange={(e) => setBoxes(e.target.checked)} /> Detections</label>
              <label className="check"><input type="checkbox" checked={zones} onChange={(e) => setZones(e.target.checked)} /> Zones</label>
              <label className="check"><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> Play all clips</label>
            </div>
            <p className="lead">{clip.summary}</p>
            {clip.moments.length > 0 && <ul className="moments">
              {clip.moments.map((m, i) => {
                const t = +m.t || 0, next = +(clip.moments[i + 1]?.t ?? 1e9);
                return <li key={i}><button className={now >= t && now < next ? "active" : ""} onClick={() => seek(t)}>
                  <time>{clockAt(clip.timestamp, t)}</time><span>{m.text}</span></button></li>;
              })}
            </ul>}
          </div>
        </Panel>
        <Panel title="Zones in this clip">
          <div className="zone-cards">
            {frames.map((f) => <button key={f.id} onClick={() => openFrame(f.id)}>
              <FrameView frame={f} thumb outline={false} />
              <strong>{cap(f.location)}</strong>
              <span className="muted">{cap(f.activity) || f.description}</span>
            </button>)}
          </div>
        </Panel>
      </div>
      <div className="stack">
        <Panel title={movers.length ? `${count(movers.length, "moving object")}` : "Tracked objects"} flush>
          {!notable.length ? <Empty>Only parked cars in view.</Empty> :
            <ul className="list scroll">{notable.map((t) => (
              <li key={t.id}><button className={focus === t.id ? "active" : ""} onClick={() => setFocus(focus === t.id ? null : t.id)}>
                <strong><Swatch type={t.type} />{cap(t.label)}</strong>
                <span className="muted">{t.moving ? (t.type === "person" ? "Walking" : "Driving") : "Staying put"} in {t.zone}</span>
              </button></li>))}
            </ul>}
        </Panel>
        {alerts.length > 0 && <Panel title="Alerts on this flight">
          <div className="detail">{alerts.map((a) => <Link key={a.alert_id} className="inline-alert" to={`/alerts?id=${a.alert_id}`}><Severity level={a.severity} /> {a.message}</Link>)}</div>
        </Panel>}
        <Panel title="All clips" flush>
          <ul className="list gallery scroll tall">{clips.map((c) => (
            <li key={c.id}><button className={c === clip ? "active" : ""} onClick={() => pick(c.id)}>
              <span className="poster"><img src={c.poster} alt="" loading="lazy" /><Play size={16} /></span>
              <div><strong>{c.clock} {cap(c.title)}</strong><span className="muted clamp">{cap(c.zones.join(", "))}</span></div>
            </button></li>))}
          </ul>
        </Panel>
      </div>
    </div>
    {events.length > 0 && <Panel title="Events on this flight" flush><EventList events={events} /></Panel>}
  </>;
}
