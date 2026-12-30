import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, Search } from "lucide-react";
import { Empty, EventList, FrameDetail, FrameView, PageHead, Panel } from "../components.jsx";
import { api, cap, count, tally } from "../lib.js";
import { useStore } from "../store.js";

export default function Frames() {
  const { data, byId, locations, scenario } = useStore();
  const [params, setParams] = useSearchParams();
  const get = (k) => params.get(k) || "";
  const q = get("q"), start = get("start"), end = get("end"), location = get("location"), id = get("id");
  const [text, setText] = useState(q);
  const [result, setResult] = useState({ frames: data.frames.map((f) => f.id), events: data.events.map((e) => e.event_id) });
  const [error, setError] = useState("");
  const strip = useRef(null);

  const update = (changes) => setParams((p) => {
    const next = new URLSearchParams(p);
    Object.entries(changes).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)));
    return next;
  }, { replace: true });

  useEffect(() => {
    if (text === q) return;
    const t = setTimeout(() => update({ q: text, id: "" }), 300);
    return () => clearTimeout(t);
  }, [text]);

  useEffect(() => {
    const ctl = new AbortController();
    const qs = new URLSearchParams({ q, start, end, location });
    api(`/${scenario}/search?${qs}`, undefined, ctl.signal)
      .then((r) => { setResult(r); setError(""); })
      .catch((e) => e.name !== "AbortError" && setError(e.message));
    return () => ctl.abort();
  }, [scenario, q, start, end, location]);

  const frames = result.frames.map((i) => byId[i]);
  const events = data.events.filter((e) => result.events.includes(e.event_id));
  const at = Math.max(0, frames.findIndex((f) => String(f.id) === id));
  const f = frames[at];
  const filtered = q || start || end || location;
  const clear = () => { setText(""); setParams({}, { replace: true }); };

  useEffect(() => {
    const el = strip.current, item = el?.children[at];
    if (item && (item.offsetTop < el.scrollTop || item.offsetTop + item.offsetHeight > el.scrollTop + el.clientHeight))
      el.scrollTop = item.offsetTop - 8;
  }, [f?.id, frames.length]);


  return <>
    <PageHead title="Frames" sub={filtered ? `${count(frames.length, "frame")} found` : count(data.frames.length, "frame")} />
    <div className="filters">
      <div className="searchbox">
        <Search size={16} />
        <input type="search" maxLength={100} aria-label="Search frames" placeholder="Object or keyword, e.g. red sedan" value={text} onChange={(e) => setText(e.target.value)} />
      </div>
      <select aria-label="Zone" value={location} onChange={(e) => update({ location: e.target.value, id: "" })}>
        <option value="">All zones</option>{locations.map((l) => <option key={l} value={l}>{cap(l)}</option>)}
      </select>
      <label className="inline">From<input type="time" value={start} onChange={(e) => update({ start: e.target.value, id: "" })} /></label>
      <label className="inline">To<input type="time" value={end} onChange={(e) => update({ end: e.target.value, id: "" })} /></label>
      {filtered && <button className="btn" onClick={clear}>Clear</button>}
    </div>
    <div className="chips">{(scenario === "patrol" ? ["truck", "bus", "red sedan", "white SUV", "walking", "backpack"] : ["truck", "person", "smoke"]).map((x) =>
      <button key={x} className="chip" aria-pressed={q === x} onClick={() => { setText(x); update({ q: x, id: "" }); }}>{cap(x)}</button>)}</div>
    {error && <p className="error">{error}</p>}
    {!f ? <Panel><Empty>No frames match. Try fewer words or a wider time range.</Empty></Panel> :
      <div className="split wide-right">
        <ul className="list panel gallery" ref={strip}>
          {frames.map((x) => (
            <li key={x.id}>
              <button className={x === f ? "active" : ""} onClick={() => update({ id: x.id })}>
                <FrameView frame={x} thumb outline={false} />
                <div><strong>{x.clock} {cap(x.location)}</strong><span className="muted clamp">{x.activity ? cap(x.activity) : x.image ? tally(x.counts) : x.description}</span></div>
              </button>
            </li>
          ))}
        </ul>
        <div className="stack">
          <Panel title={`${cap(f.location)} at ${f.clock}`} action={
            <div className="actions">
              <span className="muted num">{at + 1} of {frames.length}</span>
              <button className="icon-btn" aria-label="Previous frame" disabled={!at} onClick={() => update({ id: frames[at - 1].id })}><ChevronLeft size={18} /></button>
              <button className="icon-btn" aria-label="Next frame" disabled={at === frames.length - 1} onClick={() => update({ id: frames[at + 1].id })}><ChevronRight size={18} /></button>
            </div>}>
            <FrameDetail frame={f} />
          </Panel>
        </div>
      </div>}
    {events.length > 0 && <Panel title="Matching events" flush><div className="scroll"><EventList events={events} /></div></Panel>}
  </>;
}
