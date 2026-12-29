import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Car, User, Video, X } from "lucide-react";
import { COLORS, ZONE_COLORS, byInterest, cap, count, doing, lower, stay } from "./lib.js";
import { useStore } from "./store.js";

const W = 1120, H = 700;

export function PageHead({ title, children, sub }) {
  return (
    <div className="page-head">
      <div><h1>{title}</h1>{sub && <p className="muted">{sub}</p>}</div>
      {children && <div className="actions">{children}</div>}
    </div>
  );
}

export function Panel({ title, action, children, className = "", flush }) {
  return (
    <section className={`panel ${className}`}>
      {(title || action) && <div className="panel-head"><h2>{title}</h2>{action}</div>}
      <div className={flush ? "" : "panel-body"}>{children}</div>
    </section>
  );
}

export const Severity = ({ level }) => <span className={`sev sev-${level}`}>{cap(level)}</span>;
export const Empty = ({ children }) => <div className="empty">{children}</div>;

export function Swatch({ type }) {
  return <i className="swatch" style={{ background: COLORS[type] || "#94a3b8" }} />;
}

export function Counts({ counts }) {
  const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]);
  if (!entries.length) return <span className="muted">Nothing detected</span>;
  return <div className="chips">{entries.map(([k, n]) => <span className="chip" key={k}><Swatch type={k} />{count(n, k)}</span>)}</div>;
}

export function Crop({ src, type }) {
  if (src) return <img className="obj-crop" src={src} alt="" loading="lazy" />;
  const Icon = type === "person" ? User : Car;
  return <span className="obj-crop icon" style={{ color: COLORS[type] }}><Icon size={22} /></span>;
}

function SimView({ frame, thumb }) {
  const groups = {};
  frame.objects.forEach((o) => { (groups[o.label] ||= { ...o, n: 0 }).n++; });
  const list = Object.values(groups).slice(0, 6);
  const fire = /smoke|flames|fire broke|on fire/i.test(frame.description);
  return (
    <div className="frame sim">
      {frame.backdrop && <img src={frame.backdrop} alt={`Illustration of ${frame.location}`} loading={thumb ? "lazy" : "eager"} />}
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMid slice">
        <defs><radialGradient id="glow"><stop offset="0" stopColor="#fb923c" stopOpacity=".9" /><stop offset="1" stopColor="#ef4444" stopOpacity="0" /></radialGradient></defs>
        {fire && <circle cx={W / 2} cy={H / 2} r="190" fill="url(#glow)" className="glow" />}
        {list.map((o, i) => {
          const x = (W / (list.length + 1)) * (i + 1), y = H / 2 + (i % 2 ? 70 : -30);
          const text = (o.n > 1 ? `${o.n} × ` : "") + o.label;
          const tw = text.length * 12 + 20, color = COLORS[o.type] || "#fff";
          const tx = Math.min(Math.max(8, x - tw / 2), W - tw - 8);
          const r = o.type === "person" ? 26 : 44;
          return <g key={o.label}>
            <rect x={x - r} y={y - r} width={r * 2} height={r * 2} fill={color} fillOpacity=".25" stroke={color} strokeWidth="4" rx="6" />
            {!thumb && <><rect x={tx} y={y - r - 42} width={tw} height="34" rx="4" fill={color} />
              <text x={tx + 10} y={y - r - 18} fontSize="21" fontWeight="600" fill="#111">{text}</text></>}
          </g>;
        })}
      </svg>
      {!thumb && <>
        <span className="hud">Simulated view, {frame.timestamp.slice(11)}</span>
        <p className="caption">{frame.description}</p>
      </>}
    </div>
  );
}

export function FrameView({ frame, boxes = true, outline = true, filter, labels = true, wide = false, thumb = false, focus, onFocus }) {
  const [hover, setHover] = useState(null);
  if (!frame.image) return <SimView frame={frame} thumb={thumb} />;
  if (wide) return <div className="frame wide"><img src={frame.overview} alt={`Full drone view near ${frame.location}`} /></div>;
  const pts = frame.outline.map((p) => p.join(",")).join(" ");
  const active = focus ?? hover;
  const shown = frame.objects.map((o, i) => ({ ...o, i })).filter((o) => o.bbox && (!filter || filter(o) || o.i === active));
  const named = shown.filter((o) => labels && !thumb && (o.i === active || filter || (!["car", "person"].includes(o.type) && shown.length < 60 && (frame.location !== "main parking" || o.type === "truck"))));
  const placed = [];
  const tags = named.sort((a, b) => (b.i === active) - (a.i === active)).map((o) => {
    const [x1, y1, , y2] = o.bbox;
    const tw = o.label.length * 10 + 14;
    const tx = Math.min(Math.max(0, x1), W - tw), ty = y1 > 36 ? y1 - 32 : y2 + 6;
    if (placed.some((p) => tx < p.tx + p.tw && tx + tw > p.tx && Math.abs(ty - p.ty) < 28)) return null;
    placed.push({ tx, ty, tw });
    return <g key={o.i} pointerEvents="none">
      <rect x={tx} y={ty} width={tw} height="26" rx="3" fill={COLORS[o.type] || "#fff"} />
      <text x={tx + 7} y={ty + 19} fontSize="18" fontWeight="600" fill="#111">{o.label}</text>
    </g>;
  });
  return (
    <div className="frame">
      <img src={frame.image} alt={`${frame.location} at ${frame.clock}`} loading={thumb ? "lazy" : "eager"} />
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none">
        {outline && pts && <>
          <path d={`M0 0H${W}V${H}H0Z M${frame.outline.map((p) => p.join(" ")).join("L")}Z`} fill="rgba(0,0,0,.38)" fillRule="evenodd" />
          <polygon points={pts} fill="none" stroke="rgba(255,255,255,.8)" strokeWidth="2" strokeDasharray="8 6" />
        </>}
        {boxes && shown.map((o) => {
          const on = o.i === active;
          const pad = (o.type === "person" ? 5 : 0) + (on ? 8 : 0);
          const [x1, y1, x2, y2] = o.bbox;
          return <rect key={o.i} x={x1 - pad} y={y1 - pad} width={x2 - x1 + 2 * pad} height={y2 - y1 + 2 * pad}
            fill="transparent" stroke={on ? "#fff" : COLORS[o.type] || "#fff"} opacity={active != null && !on ? 0.35 : 1}
            strokeWidth={thumb || on ? 5 : o.type === "car" ? 2.5 : 3.5} style={onFocus ? { cursor: "pointer" } : undefined}
            onMouseEnter={() => setHover(o.i)} onMouseLeave={() => setHover(null)} onClick={() => onFocus?.(o.i)} />;
        })}
        {boxes && tags}
      </svg>
    </div>
  );
}

export function ObjectList({ frame, limit = 6, focus, onFocus, only }) {
  const [all, setAll] = useState(false);
  let objs = byInterest(frame.objects);
  if (only) objs = objs.filter((o) => o.type === only);
  if (!objs.length) return null;
  if (!frame.image) {
    const merged = {};
    objs.forEach((o) => { (merged[o.label] ||= { ...o, n: 0 }).n++; });
    objs = Object.values(merged);
  }
  const rows = all ? objs : objs.slice(0, limit);
  if (focus != null && !rows.some((o) => o.i === focus)) rows.unshift(...objs.filter((o) => o.i === focus));
  return (
    <div>
      <ul className="objects">
        {rows.map((o) => {
          const facts = [
            o.type !== "person" && (o.make || o.model) && cap(o.body || o.model && o.make && o.model || o.type),
            o.features && cap(o.features),
            o.carrying && `Carrying ${o.carrying}`,
            o.group > 1 && `Group of ${o.group}`,
            o.since && `Here since ${o.since} (${stay(o.dwell)})`,
            o.visits > 1 && `${o.visits} sightings today`,
            frame.image && `${Math.round(o.confidence * 100)}% confidence`,
          ].filter(Boolean);
          return <li key={o.i}>
            <button className={focus === o.i ? "active" : ""} disabled={!onFocus || !o.bbox} onClick={() => onFocus(focus === o.i ? null : o.i)}>
              <Crop src={o.crop} type={o.type} />
              <div>
                <strong><Swatch type={o.type} />{o.n > 1 ? `${o.n} × ` : ""}{cap(o.label)}</strong>
                {doing(o) && <span>{doing(o)}</span>}
                {facts.length > 0 && <small className="muted">{facts.map((x, i) => (i ? lower(x) : cap(x))).join(", ")}</small>}
              </div>
            </button>
          </li>;
        })}
      </ul>
      {objs.length > limit && <button className="link more" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${objs.length} objects`}</button>}
      {frame.image && objs.some((o) => o.make) && <small className="muted">Vehicle makes are visual estimates from the vision model.</small>}
    </div>
  );
}

export function Analysis({ frame, compact }) {
  const notes = frame.context?.notes || [];
  return (
    <div className="analysis">
      {frame.activity && <h3>{cap(frame.activity)}</h3>}
      {frame.image && <p className="lead">{frame.description}</p>}
      {!compact && <div className="analysis-cols">
        {frame.highlights?.length > 0 && <div><h4>Observations</h4><ul>{frame.highlights.map((h) => <li key={h}>{cap(h)}</li>)}</ul></div>}
        {notes.length > 0 && <div><h4>Context from earlier</h4><ul>{notes.map((h) => <li key={h}>{h}</li>)}</ul></div>}
      </div>}
      {compact && notes.length > 0 && <p className="muted">{notes.slice(0, 2).join(" ")}</p>}
      {!compact && frame.assessment && <div className="reco"><h4>Analyst assessment</h4><p>{frame.assessment}</p></div>}
    </div>
  );
}

export function FrameDetail({ frame }) {
  const { data } = useStore();
  const [boxes, setBoxes] = useState(true);
  const [outline, setOutline] = useState(true);
  const [wide, setWide] = useState(false);
  const [only, setOnly] = useState("");
  const [pick, setPick] = useState(null);
  const active = frame.counts[only] ? only : "";
  const focus = pick?.id === frame.id ? pick.i : null;
  const onFocus = (i) => setPick(i == null ? null : { id: frame.id, i });
  const alerts = data.alerts.filter((a) => a.frame_id === frame.id);
  return (
    <div className="detail">
      <FrameView frame={frame} boxes={boxes} outline={outline} wide={wide} focus={focus} onFocus={onFocus} filter={active ? (o) => o.type === active : null} />
      {frame.image && (
        <div className="toolbar">
          <label className="check"><input type="checkbox" checked={boxes} onChange={(e) => setBoxes(e.target.checked)} /> Detections</label>
          <label className="check"><input type="checkbox" checked={outline} onChange={(e) => setOutline(e.target.checked)} /> Zone outline</label>
          <label className="check"><input type="checkbox" checked={wide} onChange={(e) => setWide(e.target.checked)} /> Full drone view</label>
          <select aria-label="Highlight object type" value={active} onChange={(e) => { setOnly(e.target.value); setPick(null); }}>
            <option value="">All objects</option>
            {Object.keys(frame.counts).map((k) => <option key={k} value={k}>{cap(k)}</option>)}
          </select>
          {frame.video && <Link className="btn small" to={`/videos?id=${frame.video}`}><Video size={15} /> Watch video</Link>}
        </div>
      )}
      {alerts.map((a) => <Link key={a.alert_id} className="inline-alert" to={`/alerts?id=${a.alert_id}`}><Severity level={a.severity} /> {a.message}</Link>)}
      <Analysis frame={frame} />
      <Counts counts={frame.counts} />
      <ObjectList key={frame.id} frame={frame} focus={focus} onFocus={onFocus} only={active} />
      <dl className="facts">
        <div><dt>Time</dt><dd>{frame.timestamp.replace("T", " ")}</dd></div>
        <div><dt>Zone</dt><dd>{cap(frame.location)}</dd></div>
        {frame.context?.period && <div><dt>Period</dt><dd>{cap(frame.context.period)}</dd></div>}
        <div><dt>Altitude</dt><dd>{frame.altitude} m</dd></div>
        <div><dt>Battery</dt><dd>{frame.battery}%</dd></div>
        <div><dt>Drone</dt><dd>{frame.drone}</dd></div>
      </dl>
    </div>
  );
}

export function FrameDrawer({ id, onClose }) {
  const { byId } = useStore();
  const frame = byId[id];
  useEffect(() => {
    const key = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [onClose]);
  if (!frame) return null;
  return (
    <div className="overlay" onClick={onClose}>
      <div className="drawer" role="dialog" aria-modal="true" aria-label="Frame details" onClick={(e) => e.stopPropagation()}>
        <div className="panel-head">
          <h2>{cap(frame.location)} at {frame.clock}</h2>
          <div className="actions">
            <Link className="btn small" to={`/frames?id=${id}`} onClick={onClose}>Open in Frames</Link>
            <button className="icon-btn" aria-label="Close" onClick={onClose} autoFocus><X size={18} /></button>
          </div>
        </div>
        <div className="panel-body"><FrameDetail frame={frame} /></div>
      </div>
    </div>
  );
}

export function SiteMap({ active, alertCounts = {}, onSelect, selected }) {
  const { meta } = useStore();
  const zones = Object.entries(meta.zones).map(([name, z]) => ({ name, x: 60 + (z.x - 0.25) * 520, y: 40 + (z.y - 0.2) * 400 }));
  const at = Object.fromEntries(zones.map((z) => [z.name, z]));
  const links = [["academy entrance", "main parking"], ["academy entrance", "lawn walkway"], ["lawn walkway", "bus station"],
    ["main parking", "access road"], ["main parking", "bus station"], ["access road", "bus station"]];
  return (
    <svg className="sitemap" viewBox="0 0 460 290" role="img" aria-label="Schematic map of campus zones">
      {links.map(([a, b]) => at[a] && at[b] && <line key={a + b} x1={at[a].x} y1={at[a].y} x2={at[b].x} y2={at[b].y} />)}
      {zones.map((z) => {
        const n = alertCounts[z.name] || 0;
        return (
          <g key={z.name} transform={`translate(${z.x},${z.y})`} className={onSelect ? "node clickable" : "node"}
            onClick={() => onSelect?.(z.name)} tabIndex={onSelect ? 0 : undefined} role={onSelect ? "button" : undefined}
            aria-label={`${z.name}, ${count(n, "alert")}`}
            onKeyDown={(e) => onSelect && (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onSelect(z.name))}>
            {(active === z.name || selected === z.name) && <circle r="22" fill="none" stroke="#0f766e" strokeWidth="3" />}
            <circle r="15" fill={n ? "#dc2626" : ZONE_COLORS[z.name]} />
            {n > 0 && <text y="5" textAnchor="middle" className="node-n">{n}</text>}
            <text y="40" textAnchor="middle" className="node-label">{cap(z.name)}</text>
          </g>
        );
      })}
    </svg>
  );
}

export function EventList({ events, limit }) {
  const { openFrame, byId } = useStore();
  const rows = limit ? events.slice(0, limit) : events;
  if (!rows.length) return <Empty>No events yet.</Empty>;
  return (
    <ul className="feed">
      {rows.map((e, i) => (
        <li key={e.event_id ?? i}>
          <button disabled={!byId[e.frame_id]} onClick={() => openFrame(e.frame_id)}>
            <Crop src={e.crop} type={e.object_type} />
            <div><strong>{e.message}</strong>{e.context && <span className="muted clamp">{e.context}</span>}</div>
          </button>
        </li>
      ))}
    </ul>
  );
}

export function Thumb({ frame }) {
  return frame ? <div className="thumb"><FrameView frame={frame} thumb outline={false} /></div> : null;
}
