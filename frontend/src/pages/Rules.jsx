import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { PageHead, Panel, Severity } from "../components.jsx";
import { api, count, plural, ruleName } from "../lib.js";
import { EMPTY_OVERRIDES, useStore } from "../store.js";

const TUNE = {
  min_count: ["Minimum count", ""], min_sec: ["Minimum stay", "sec"],
  min_visits: ["Minimum visits", ""], below: ["Below", ""],
};

function describe(r, windows) {
  const who = (r.objects || []).map((o) => plural(o, 2)).join(", ");
  let s = {
    keyword: `Frame description mentions ${(r.keywords || []).join(", ")}`,
    presence: `Seen: ${who}`,
    dwell: `Staying in place: ${who}`,
    repeat: `Returning to the same zone: ${who}`,
    telemetry: r.field === "altitude_m" ? "Drone flies too low" : "Drone battery runs low",
  }[r.type];
  if (r.window) s += `. Between ${windows[r.window].join(" and ")}`;
  if (r.zone_kinds) s += `. Only in ${r.zone_kinds.join(", ")} ${r.zone_kinds.length > 1 ? "zones" : "zone"}`;
  if (r.locations) s += `. Only at ${r.locations.join(", ")}`;
  if (r.except_locations) s += `. Except at ${r.except_locations.join(", ")}`;
  return s + ".";
}

function Threshold({ value, disabled, onCommit }) {
  const [draft, setDraft] = useState(null);
  return <input type="number" min="1" max="100000" disabled={disabled} value={draft ?? value} onBlur={() => setDraft(null)}
    onChange={(e) => { setDraft(e.target.value); if (+e.target.value >= 1) onCommit(e.target.value); }} />;
}

export default function Rules() {
  const { meta, data, scenario, overrides, setOverrides } = useStore();
  const { rules, windows, cooldown_sec } = meta.rules;
  const closes = overrides.closes || windows.after_hours[0];
  const win = { ...windows, after_hours: [closes, windows.after_hours[1]] };
  const changed = overrides.disabled.length > 0 || !!overrides.closes || Object.keys(overrides.thresholds).length > 0;
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!changed) return setPreview(null);
    const ctl = new AbortController();
    const t = setTimeout(() => api(`/${scenario}/replay`, { position: data.frames.length, overrides }, ctl.signal)
      .then((r) => { setPreview(r.alerts); setError(""); })
      .catch((e) => e.name !== "AbortError" && setError(e.message)), 300);
    return () => { clearTimeout(t); ctl.abort(); };
  }, [overrides, scenario]);

  const tally = (list, id) => list.filter((a) => a.rule === id).length;
  const toggle = (id) => setOverrides((o) => ({ ...o, disabled: o.disabled.includes(id) ? o.disabled.filter((d) => d !== id) : [...o.disabled, id] }));
  const tune = (r, key, raw) => setOverrides((o) => {
    const thresholds = { ...o.thresholds };
    const n = Math.min(100000, Math.max(1, Math.round(+raw)));
    if (raw === "" || n === r[key]) delete thresholds[r.id]; else thresholds[r.id] = n;
    return { ...o, thresholds };
  });

  return <>
    <PageHead title="Rules" sub={`Changes apply to the live replay. Each rule waits ${cooldown_sec / 60} minutes before firing again in the same zone.`}>
      <button className="btn" disabled={!changed} onClick={() => setOverrides(EMPTY_OVERRIDES)}>Reset</button>
      <Link className="btn primary" to="/live">Open live replay</Link>
    </PageHead>
    {error && <p className="error">{error}</p>}
    <div className="panel player">
      <label className="inline">Site closes at
        <input type="time" value={closes} onChange={(e) => setOverrides((o) => ({ ...o, closes: e.target.value === windows.after_hours[0] ? "" : e.target.value }))} />
      </label>
      <span className="grow" />
      <span>{preview ? <>With these changes: <strong>{count(preview.length, "alert")}</strong> <span className="muted">(was {data.alerts.length})</span></> : <><strong>{count(data.alerts.length, "alert")}</strong> on this patrol</>}</span>
    </div>
    <Panel flush>
      <ul className="rules">
        {rules.map((r) => {
          const key = Object.keys(TUNE).find((k) => k in r);
          const on = !overrides.disabled.includes(r.id);
          const before = tally(data.alerts, r.id), after = preview ? tally(preview, r.id) : before;
          return (
            <li key={r.id} className={on ? "" : "off"}>
              <input type="checkbox" role="switch" className="switch" aria-label={`Enable ${ruleName(r.id)}`} checked={on} onChange={() => toggle(r.id)} />
              <div className="rule-text">
                <div className="actions"><strong>{ruleName(r.id)}</strong><Severity level={r.severity} /></div>
                <p className="muted">{describe(r, win)}</p>
              </div>
              <div className="rule-tune">
                {key && <label className="inline">{TUNE[key][0]}
                  <Threshold disabled={!on} value={overrides.thresholds[r.id] ?? r[key]} onCommit={(n) => tune(r, key, n)} /><span className="unit">{key === "below" ? (r.field === "altitude_m" ? "m" : "%") : TUNE[key][1]}</span>
                </label>}
              </div>
              <span className={`rule-n ${after !== before ? "changed" : "muted"}`}>{after !== before ? `${before} to ${after}` : count(after, "alert")}</span>
            </li>
          );
        })}
      </ul>
    </Panel>
  </>;
}
