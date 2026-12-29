import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Crop, Empty, FrameView, PageHead, Panel, SiteMap } from "../components.jsx";
import { cap, count, doing, hm, stay } from "../lib.js";
import { useStore } from "../store.js";

const span = (v) => (hm(v.first) === hm(v.last) ? hm(v.first) : `${hm(v.first)} to ${hm(v.last)}`);
const secs = (v) => (new Date(v.last) - new Date(v.first)) / 1000;

export default function Vehicles() {
  const { data, byId, openFrame } = useStore();
  const [params] = useSearchParams();
  const [name, setName] = useState(params.get("v") || data.vehicles[0]?.label);
  const [visit, setVisit] = useState(0);
  const [type, setType] = useState("");
  const types = [...new Set(data.vehicles.map((v) => v.type))].sort();
  const list = data.vehicles.filter((v) => !type || v.type === type);
  const veh = list.find((v) => v.label === name) || list[0];

  if (!veh) return <><PageHead title="Vehicles" /><Panel><Empty>No vehicles were followed on this patrol.</Empty></Panel></>;
  const v = veh.visits[visit] || veh.visits[0];
  const f = byId[v.frame_id];
  const alerts = data.alerts.filter((a) => a.message.toLowerCase().includes(veh.label.toLowerCase()));
  const zones = [...new Set(veh.visits.map((x) => x.location))];
  const facts = [["Type", cap(veh.body || (veh.make && veh.model) || veh.type)], ["Colour", cap(veh.color || "")],
    [f.image ? "Likely make" : "Model", veh.make || (!f.image && veh.model)], ["Details", cap(veh.features || "")],
    ["First seen", hm(veh.visits[0].first)], ["Last seen", hm(veh.visits.map((x) => x.last).sort().at(-1))]].filter((x) => x[1]);

  return <>
    <PageHead title="Vehicles" sub="Vehicles are matched by colour and type, so two similar vehicles can share one history.">
      {types.length > 1 && <select aria-label="Vehicle type" value={type} onChange={(e) => { setType(e.target.value); setVisit(0); }}>
        <option value="">All types</option>{types.map((t) => <option key={t} value={t}>{cap(t)}</option>)}
      </select>}
    </PageHead>
    <div className="split">
      <ul className="list panel gallery">
        {list.map((x) => (
          <li key={x.label}>
            <button className={x === veh ? "active" : ""} onClick={() => { setName(x.label); setVisit(0); }}>
              <Crop src={x.crop} type={x.type} />
              <div><strong>{cap(x.label)}</strong>
                <span className="muted clamp">{count(x.visits.length, "sighting")} at {[...new Set(x.visits.map((y) => y.location))].join(", ")}</span></div>
            </button>
          </li>
        ))}
      </ul>
      <div className="stack">
        <Panel title={cap(veh.label)}>
          <div className="profile">
            <Crop src={veh.crop} type={veh.type} />
            <div className="detail">
              <p className="lead">Seen {["", "once", "twice"][veh.visits.length] || `${veh.visits.length} times`} today at {zones.join(" and ")}.</p>
              <dl className="facts">{facts.map(([k, val]) => <div key={k}><dt>{k}</dt><dd>{val}</dd></div>)}</dl>
            </div>
          </div>
        </Panel>
        <Panel title={`${cap(v.location)}, ${span(v)}`} action={<button className="btn small" onClick={() => openFrame(f.id)}>Inspect frame</button>}>
          <div className="detail">
            <FrameView frame={f} filter={(o) => o.label === veh.label} />
            {doing(v) && <strong>{doing(v)}</strong>}
            {f.image && <p className="muted">{f.description}</p>}
          </div>
        </Panel>
        <div className="grid g-half">
          <Panel title="Sighting history" flush>
            <ul className="list">
              {veh.visits.map((x, i) => (
                <li key={i}>
                  <button className={x === v ? "active" : ""} onClick={() => setVisit(i)}>
                    <strong>{cap(x.location)}</strong>
                    <span className="muted">{span(x)}{secs(x) >= 30 ? ` (${stay(secs(x))})` : ""}, in {count(x.frames, "frame")}</span>
                    {doing(x) && <span>{doing(x)}</span>}
                  </button>
                </li>
              ))}
            </ul>
          </Panel>
          <Panel title="Location"><SiteMap active={v.location} /></Panel>
        </div>
        {alerts.length > 0 && <Panel title="Related alerts">
          <ul className="plain-list">{alerts.map((a) => <li key={a.alert_id}><Link to={`/alerts?id=${a.alert_id}`}>{a.message}</Link></li>)}</ul>
        </Panel>}
      </div>
    </div>
  </>;
}
