import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Check, Download } from "lucide-react";
import { Analysis, Empty, EventList, FrameView, ObjectList, PageHead, Panel, Severity } from "../components.jsx";
import { cap, downloadCsv, ruleName } from "../lib.js";
import { useStore } from "../store.js";

export default function Alerts() {
  const { data, byId, isReviewed, toggleReviewed, openFrame, scenario, meta } = useStore();
  const [params, setParams] = useSearchParams();
  const [sev, setSev] = useState("all");
  const [status, setStatus] = useState("all");
  const [sort, setSort] = useState("priority");

  let list = data.alerts.filter((a) => (sev === "all" || a.severity === sev) &&
    (status === "all" || (status === "reviewed") === isReviewed(a)));
  if (sort === "time") list = [...list].sort((a, b) => a.timestamp.localeCompare(b.timestamp));
  const sel = list.find((a) => String(a.alert_id) === params.get("id")) || list[0];
  const frame = sel && byId[sel.frame_id];
  const rule = meta.rules.rules.find((r) => r.id === sel?.rule);
  const related = sel ? data.events.filter((e) => e.location === sel.location && e.timestamp <= sel.timestamp).slice(-4).reverse() : [];

  return <>
    <PageHead title="Alerts">
      <button className="btn" onClick={() => downloadCsv(`alerts-${scenario}.csv`, list.map(({ timestamp, severity, location, rule, message, recommendation, evidence }) => ({ timestamp, severity, location, rule, message, recommendation, evidence })))}>
        <Download size={16} /> Export CSV
      </button>
    </PageHead>
    <div className="filters">
      <div className="segmented">
        {["all", "high", "medium", "low"].map((s) => (
          <button key={s} aria-pressed={sev === s} onClick={() => setSev(s)}>
            {cap(s)} <span className="muted">{s === "all" ? data.alerts.length : data.alerts.filter((a) => a.severity === s).length}</span>
          </button>
        ))}
      </div>
      <select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
        <option value="all">Any status</option><option value="open">Open</option><option value="reviewed">Reviewed</option>
      </select>
      <select aria-label="Sort" value={sort} onChange={(e) => setSort(e.target.value)}>
        <option value="priority">Highest priority first</option><option value="time">Earliest first</option>
      </select>
    </div>
    {!sel ? <Panel><Empty>No alerts match these filters.</Empty></Panel> :
      <div className="split">
        <ul className="list panel">
          {list.map((a) => (
            <li key={a.alert_id}>
              <button className={a === sel ? "active" : ""} onClick={() => setParams({ id: a.alert_id }, { replace: true })}>
                <div className="between"><Severity level={a.severity} />{isReviewed(a) && <span className="muted done"><Check size={14} /> Reviewed</span>}</div>
                <strong>{a.message}</strong>
                <span className="muted">{cap(byId[a.frame_id]?.activity || ruleName(a.rule))}</span>
              </button>
            </li>
          ))}
        </ul>
        <Panel title={ruleName(sel.rule)} action={
          <button className={`btn small ${isReviewed(sel) ? "" : "primary"}`} onClick={() => toggleReviewed(sel)}>
            {isReviewed(sel) ? "Reopen" : <><Check size={15} /> Mark reviewed</>}
          </button>}>
          <div className="detail">
            <h3 className="alert-title">{sel.message}</h3>
            <div className="reco"><h4>Recommended action</h4><p>{sel.recommendation}</p></div>
            <dl className="facts">
              <div><dt>Severity</dt><dd><Severity level={sel.severity} /></dd></div>
              <div><dt>Category</dt><dd>{cap(sel.category)}</dd></div>
              <div><dt>Zone</dt><dd>{cap(sel.location)}</dd></div>
              <div><dt>Time</dt><dd>{sel.timestamp.slice(11)}</dd></div>
              <div className="span4"><dt>Evidence</dt><dd>{sel.evidence}</dd></div>
            </dl>
            {frame && <FrameView frame={frame} />}
            {frame && <Analysis frame={frame} />}
            {frame && rule?.objects && <ObjectList key={sel.alert_id} limit={4} frame={{ ...frame, objects: frame.objects.filter((o) => rule.objects.includes(o.type)) }} />}
            <div className="actions">
              <button className="btn" onClick={() => openFrame(sel.frame_id)}>Inspect frame</button>
              {frame?.video && <Link className="btn" to={`/videos?id=${frame.video}`}>Watch video</Link>}
              <Link className="btn" to={`/assistant?q=${encodeURIComponent(`What else happened at ${sel.location}?`)}`}>Ask about this zone</Link>
            </div>
            {related.length > 0 && <div className="related"><h4>Earlier in this zone</h4><EventList events={related} /></div>}
          </div>
        </Panel>
      </div>}
  </>;
}
