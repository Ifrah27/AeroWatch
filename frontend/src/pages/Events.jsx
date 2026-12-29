import { useState } from "react";
import { Download } from "lucide-react";
import { Crop, Empty, PageHead, Panel, Thumb } from "../components.jsx";
import { cap, count, downloadCsv } from "../lib.js";
import { useStore } from "../store.js";

export default function Events() {
  const { data, byId, locations, openFrame, scenario } = useStore();
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [loc, setLoc] = useState("");
  const [kind, setKind] = useState("");
  const [desc, setDesc] = useState(false);
  const types = [...new Set(data.events.map((e) => e.object_type))].sort();
  const kinds = [...new Set(data.events.map((e) => e.kind))].sort();
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const rows = data.events.filter((e) => (!type || e.object_type === type) && (!loc || e.location === loc) && (!kind || e.kind === kind) &&
    words.every((w) => `${e.message} ${e.context} ${e.object_type}`.toLowerCase().includes(w)));
  if (desc) rows.reverse();

  return <>
    <PageHead title="Event log" sub={`${rows.length} of ${count(data.events.length, "event")}`}>
      <button className="btn" disabled={!rows.length} onClick={() => downloadCsv(`events-${scenario}.csv`, rows.map(({ timestamp, location, kind, object_type, object_label, count, message, context }) => ({ timestamp, location, kind, object_type, object_label, count, message, context })))}>
        <Download size={16} /> Export CSV
      </button>
    </PageHead>
    <div className="filters">
      <input type="search" aria-label="Search events" placeholder="Search events" value={q} onChange={(e) => setQ(e.target.value)} />
      <select aria-label="Object" value={type} onChange={(e) => setType(e.target.value)}>
        <option value="">All objects</option>{types.map((t) => <option key={t} value={t}>{cap(t)}</option>)}
      </select>
      <select aria-label="Zone" value={loc} onChange={(e) => setLoc(e.target.value)}>
        <option value="">All zones</option>{locations.map((t) => <option key={t} value={t}>{cap(t)}</option>)}
      </select>
      <select aria-label="Event type" value={kind} onChange={(e) => setKind(e.target.value)}>
        <option value="">All event types</option>{kinds.map((t) => <option key={t} value={t}>{cap(t)}</option>)}
      </select>
      <select aria-label="Order" value={desc ? "d" : "a"} onChange={(e) => setDesc(e.target.value === "d")}>
        <option value="a">Earliest first</option><option value="d">Latest first</option>
      </select>
    </div>
    <Panel flush>
      {!rows.length ? <Empty>No events match. <button className="link" onClick={() => { setQ(""); setType(""); setLoc(""); setKind(""); }}>Clear filters</button></Empty> :
        <ul className="log">
          {rows.map((e) => (
            <li key={e.event_id}>
              <button onClick={() => openFrame(e.frame_id)}>
                <time>{e.timestamp.slice(11)}</time>
                <Crop src={e.crop} type={e.object_type} />
                <div className="log-text">
                  <strong>{e.message}</strong>
                  {e.context && <p className="muted">{e.context}</p>}
                  <div className="chips"><span className="tag">{cap(e.kind)}</span><span className="tag">{cap(e.location)}</span><span className="tag">{cap(e.object_type)}</span></div>
                </div>
                <Thumb frame={byId[e.frame_id]} />
              </button>
            </li>))}
        </ul>}
    </Panel>
  </>;
}
