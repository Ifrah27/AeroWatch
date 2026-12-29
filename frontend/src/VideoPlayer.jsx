import { useEffect, useRef, useState } from "react";
import { COLORS, ZONE_COLORS, cap, clockAt } from "./lib.js";

function boxAt(path, t) {
  if (t > path.at(-1)[0] + 1.2) return null;
  for (let i = 0; i < path.length - 1; i++) {
    const a = path[i], b = path[i + 1];
    if (t <= b[0]) {
      const k = Math.max(0, (t - a[0]) / (b[0] - a[0]));
      return [1, 2, 3, 4].map((j) => a[j] + (b[j] - a[j]) * k);
    }
  }
  return path.at(-1).slice(1);
}

export default function VideoPlayer({ clip, boxes = true, zones = false, autoPlay = true, loop = true, controls = true, videoRef, onTime, onEnded, focus }) {
  const own = useRef(null);
  const ref = videoRef || own;
  const [t, setT] = useState(0);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false); setT(0);
    let raf, last = -1;
    const tick = () => {
      const now = ref.current?.currentTime ?? 0;
      if (Math.abs(now - last) > 0.05) { last = now; setT(now); onTime?.(now); }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [clip.id]);

  const shown = boxes ? clip.tracks.map((tr) => ({ tr, b: boxAt(tr.path, t) })).filter((x) => x.b) : [];
  const tags = [];
  for (const { tr, b } of [...shown].sort((x, y) => (y.tr.id === focus) - (x.tr.id === focus) || y.tr.moving - x.tr.moving || (x.tr.type === "person") - (y.tr.type === "person"))) {
    if (tr.id !== focus && (tags.length >= 4 || !(tr.moving || ["bus", "truck"].includes(tr.type)))) continue;
    const text = tr.label.split(" and ")[0];
    const w = text.length * 8.6 + 12, x = Math.min(Math.max(0, b[0]), 1280 - w), y = Math.max(0, b[1] - 26);
    if (tags.some((g) => x < g.x + g.w && x + w > g.x && Math.abs(y - g.y) < 60)) continue;
    tags.push({ tr, x, y, w, text });
  }

  return (
    <div className="video" style={{ backgroundImage: `url(${clip.poster})` }}>
      <video ref={ref} key={clip.id} src={clip.src} poster={clip.poster} autoPlay={autoPlay} loop={loop} controls={controls}
        muted playsInline preload="auto" onEnded={onEnded} onError={() => setFailed(true)} />
      {failed && <img src={clip.poster} alt={clip.title} />}
      <svg viewBox="0 0 1280 720" preserveAspectRatio="none">
        {zones && Object.entries(clip.outlines).map(([z, pts]) => (
          <g key={z}>
            <polygon points={pts.map((p) => p.join(",")).join(" ")} fill={ZONE_COLORS[z]} fillOpacity=".12" stroke={ZONE_COLORS[z]} strokeWidth="3" />
            <text x={Math.max(10, Math.min(...pts.map((p) => p[0])) + 10)} y={Math.max(70, Math.min(...pts.map((p) => p[1])) + 24)} className="zone-tag">{cap(z)}</text>
          </g>))}
        {shown.map(({ tr, b }) => {
          const pad = tr.type === "person" ? 4 : 0, on = tr.id === focus;
          return <rect key={tr.id} x={b[0] - pad} y={b[1] - pad} width={b[2] - b[0] + pad * 2} height={b[3] - b[1] + pad * 2}
            fill="none" stroke={on ? "#fff" : COLORS[tr.type]} strokeWidth={on ? 4 : tr.moving ? 3 : 1.8} />;
        })}
        {tags.map(({ tr, x, y, w, text }) => <g key={tr.id}>
          <rect x={x} y={y} width={w} height="22" rx="3" fill={COLORS[tr.type]} />
          <text x={x + 6} y={y + 16} fontSize="15" fontWeight="600" fill="#111">{text}</text>
        </g>)}
      </svg>
      <div className="hud"><span className="num">{clockAt(clip.timestamp, t)}</span><span>{clip.altitude} m</span><span>{clip.battery}%</span></div>
    </div>
  );
}
