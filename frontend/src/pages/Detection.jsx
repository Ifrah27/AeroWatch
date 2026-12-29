import { Link } from "react-router-dom";
import { Empty, PageHead, Panel, Swatch } from "../components.jsx";
import { cap, hm } from "../lib.js";
import { useStore } from "../store.js";

const STEPS = [
  ["Sample keyframes", "Keyframes are read from the 4K drone video about once a minute."],
  ["Detect objects", "A YOLO11s model trained on VisDrone finds people and vehicles. A COCO YOLOv8s adds large-vehicle candidates."],
  ["Assign zones", "Each frame is aligned to a reference view and objects are assigned to campus zones."],
  ["Link tracks", "Objects that stay in place across frames become one track."],
  ["Review with a VLM", "A vision-language model checks one crop per uncertain track."],
  ["Describe objects", "Each track gets attributes: body style, likely make and visible features for vehicles, clothing and pose for people."],
  ["Analyse scenes", "Consecutive views of a zone are read together to describe activity, changes and whether a guard should care."],
  ["Analyse in order", "The analyst reads observations in order, updates its memory and raises alerts as they happen."],
];

export default function Detection() {
  const { meta, data, info } = useStore();
  const v = meta.verification, cmp = meta.comparison;
  const kept = v.checked - v.relabelled - v.rejected;
  const outcome = (e) => (e.before === e.after ? `Kept as ${e.after}` : e.after === "none" ? `Rejected ${e.before} detection` : `${cap(e.before)} changed to ${e.after}`);

  return <>
    <PageHead title="Detection" />
    <div className="grid g-half">
      <div className="stack">
      <Panel title="How frames are analysed">
        <ol className="steps">{STEPS.map(([t, d]) => <li key={t}><strong>{t}</strong><p className="muted">{d}</p></li>)}</ol>
      </Panel>
        {cmp && <Panel title="Detector comparison">
          {[["person", "People"], ["vehicle", "Vehicles"]].map(([k, name]) => (
            <div className="cmp" key={k}>
              <h4>{name} detected</h4>
              {[["aerial", "VisDrone YOLO11s"], ["general", "COCO YOLOv8s"]].map(([m, label]) => (
                <div className="cmp-row" key={m}>
                  <span>{label}</span>
                  <div className={`bar ${m}`}><div style={{ width: `${(cmp[m][k] / Math.max(cmp.aerial[k], cmp.general[k])) * 100}%` }} /></div>
                  <strong className="num">{cmp[m][k]}</strong>
                </div>))}
            </div>))}
          <p className="muted">Raw detections over {cmp.frames} keyframes at confidence {cmp.min_confidence} or higher.</p>
        </Panel>}
      </div>
        <Panel title="Objects in this patrol" flush>
          <div className="table-wrap"><table>
            <thead><tr><th>Type</th><th>Frames</th><th>Most in one frame</th></tr></thead>
            <tbody>{data.stats.map((s) => <tr key={s.type}><td><Link to={`/frames?q=${s.type}`}><Swatch type={s.type} />{cap(s.type)}</Link></td><td className="num">{s.frames}</td><td className="num">{s.peak}</td></tr>)}</tbody>
          </table></div>
        </Panel>
    </div>

    <Panel title="Review of uncertain tracks">
      {!v.checked ? <Empty>This run did not use model review.</Empty> : <div className="detail">
        <div className="stats three">
          <div className="stat"><span>Kept</span><strong>{kept}</strong></div>
          <div className="stat"><span>Relabelled</span><strong>{v.relabelled}</strong></div>
          <div className="stat"><span>Rejected</span><strong>{v.rejected}</strong></div>
        </div>
        <div className="crops">
          {v.examples.map((e, i) => (
            <figure key={i}>
              <div className="crop" role="img" aria-label={`${e.color} ${e.detail}`}
                style={{ backgroundImage: "url(/media/verify_sheet.jpg)", backgroundPosition: `${((i % 4) / 3) * 100}% ${(Math.floor(i / 4) / 2) * 100}%` }} />
              <figcaption>
                <strong>{cap(`${e.color} ${e.detail}`.trim())}</strong>
                <span className="muted">{outcome(e)}</span>
              </figcaption>
            </figure>))}
        </div>
      </div>}
    </Panel>

    <Panel title="Source footage" flush>
      <div className="table-wrap"><table>
        <thead><tr><th>Start</th><th>MEVA clip</th><th>Keyframes</th><th>Zones</th></tr></thead>
        <tbody>{meta.flights.map((f) => <tr key={f.id}><td className="num">{hm(f.start)}</td><td className="nowrap">{f.clip}</td><td className="num">{f.frames}</td><td>{cap(f.zones.join(", "))}</td></tr>)}</tbody>
      </table></div>
    </Panel>
    <p className="muted">{info.notes} Footage from <a href="https://mevadata.org/" target="_blank" rel="noreferrer">MEVA</a>, Kitware and IARPA, CC BY 4.0.</p>
  </>;
}
