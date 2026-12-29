export async function api(path, body, signal) {
  const res = await fetch(`/api${path}`, {
    signal,
    ...(body !== undefined && {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  });
  if (!res.ok) {
    let detail;
    try { detail = (await res.json()).detail; } catch { /* not json */ }
    throw new Error(typeof detail === "string" ? detail : `The server returned an error (${res.status}).`);
  }
  return res.json();
}

export const COLORS = {
  person: "#f43f5e", car: "#38bdf8", truck: "#f59e0b", van: "#34d399",
  bus: "#c084fc", machinery: "#f97316", motorcycle: "#facc15", bicycle: "#facc15",
};

export const ZONE_COLORS = {
  "academy entrance": "#2563eb", "main parking": "#0d9488", "lawn walkway": "#65a30d",
  "bus station": "#9333ea", "access road": "#ea580c",
};

export const cap = (s = "") => s.charAt(0).toUpperCase() + s.slice(1);
export const hm = (ts) => ts.slice(11, 16);
export const ruleName = (id) => cap(id.replaceAll("_", " "));

export const lower = (s = "") => s.charAt(0).toLowerCase() + s.slice(1);
export const doing = (o) => cap([o.action, o.place || (o.near ? `near a ${o.near}` : "")].filter(Boolean).join(" "));
export const stay = (s) => (s < 90 ? `${s} sec` : `${Math.round(s / 60)} min`);
export const clockAt = (ts, sec = 0) => new Date(+new Date(ts) + sec * 1000).toTimeString().slice(0, 8);

// Notable objects first: people and unusual vehicles before ordinary parked cars.
const RANK = { bus: 0, truck: 1, person: 2, van: 3, machinery: 4, motorcycle: 4, bicycle: 4, car: 5 };
export const byInterest = (objs) => objs.map((o, i) => ({ ...o, i })).sort((a, b) =>
  (!!b.place - !!a.place) || (RANK[a.type] ?? 5) - (RANK[b.type] ?? 5) || b.confidence - a.confidence);

export function plural(kind, n) {
  if (kind === "machinery") kind = "machine";
  if (n === 1) return kind;
  if (kind === "person") return "people";
  if (kind === "bus") return "buses";
  return `${kind}s`;
}
export const count = (n, kind) => `${n} ${plural(kind, n)}`;

export function tally(counts) {
  const parts = Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([k, n]) => count(n, k));
  return parts.join(", ") || "Nothing detected";
}

export const vehiclesIn = (c) => Object.entries(c).reduce((s, [k, n]) => s + (k === "person" ? 0 : n), 0);

export function downloadCsv(name, rows) {
  if (!rows.length) return;
  const esc = (v) => `"${String(v ?? "").replaceAll('"', '""')}"`;
  const csv = [Object.keys(rows[0]), ...rows.map(Object.values)].map((r) => r.map(esc).join(",")).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}
