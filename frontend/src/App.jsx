import { useEffect, useMemo, useState } from "react";
import { NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { Bell, Car, Images, LayoutDashboard, List, Menu, MessageSquare, Radar, ScanEye, SlidersHorizontal, Crosshair, Video } from "lucide-react";
import { api } from "./lib.js";
import { EMPTY_OVERRIDES, EMPTY_REPLAY, Store } from "./store.js";
import { FrameDrawer } from "./components.jsx";
import Overview from "./pages/Overview.jsx";
import Videos from "./pages/Videos.jsx";
import Live from "./pages/Live.jsx";
import Alerts from "./pages/Alerts.jsx";
import Events from "./pages/Events.jsx";
import Frames from "./pages/Frames.jsx";
import Vehicles from "./pages/Vehicles.jsx";
import Assistant from "./pages/Assistant.jsx";
import Rules from "./pages/Rules.jsx";
import Detection from "./pages/Detection.jsx";

const NAV = [
  ["/", "Overview", LayoutDashboard, Overview],
  ["/videos", "Videos", Video, Videos],
  ["/live", "Live replay", Radar, Live],
  ["/alerts", "Alerts", Bell, Alerts],
  ["/events", "Event log", List, Events],
  ["/frames", "Frames", Images, Frames],
  ["/vehicles", "Vehicles", Car, Vehicles],
  ["/assistant", "Assistant", MessageSquare, Assistant],
  ["/rules", "Rules", SlidersHorizontal, Rules],
  ["/detection", "Detection", ScanEye, Detection],
];
const GROUPS = [
  ["", ["/", "/alerts", "/assistant"]],
  ["Watch", ["/videos", "/live"]],
  ["Search", ["/frames", "/events", "/vehicles"]],
  ["Setup", ["/rules", "/detection"]],
];
const PAGES = Object.fromEntries(NAV.map((item) => [item[0], item]));

function useStored(key, initial) {
  const [value, setValue] = useState(() => {
    try { return JSON.parse(localStorage.getItem(key)) ?? initial; } catch { return initial; }
  });
  useEffect(() => localStorage.setItem(key, JSON.stringify(value)), [key, value]);
  return [value, setValue];
}

export default function App() {
  const [meta, setMeta] = useState(null);
  const [cache, setCache] = useState({});
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [scenario, setScenario] = useStored("aw.scenario", "patrol");
  const [overrides, setOverrides] = useStored("aw.overrides", EMPTY_OVERRIDES);
  const [reviewed, setReviewed] = useStored("aw.reviewed2", {});
  const [replays, setReplays] = useState({ patrol: EMPTY_REPLAY, drill: EMPTY_REPLAY });
  const [chats, setChats] = useState({ patrol: [], drill: [] });
  const [openFrame, setOpenFrame] = useState(null);
  const [menu, setMenu] = useState(false);
  const { pathname, search } = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    setError("");
    Promise.all([api("/meta"), api("/patrol"), api("/drill")])
      .then(([m, patrol, drill]) => { setMeta(m); setCache({ patrol, drill }); })
      .catch((e) => setError(e.message));
  }, [attempt]);

  useEffect(() => {
    setMenu(false);
    setOpenFrame(null);
    window.scrollTo(0, 0);
    const page = NAV.find((n) => n[0] === pathname);
    document.title = page ? `${page[1]} | AeroWatch` : "AeroWatch";
  }, [pathname]);

  const store = useMemo(() => {
    if (!meta) return null;
    const id = cache[scenario] ? scenario : "patrol";
    const data = cache[id];
    const byId = Object.fromEntries(data.frames.map((f) => [f.id, f]));
    const setter = (set) => (fn) => set((all) => ({ ...all, [id]: typeof fn === "function" ? fn(all[id]) : fn }));
    return {
      meta, data, byId, scenario: id,
      info: meta.scenarios.find((s) => s.id === id),
      locations: [...new Set(data.frames.map((f) => f.location))].sort(),
      overrides, setOverrides,
      isReviewed: (a) => !!reviewed[`${id}:${a.alert_id}`],
      toggleReviewed: (a) => setReviewed((r) => ({ ...r, [`${id}:${a.alert_id}`]: !r[`${id}:${a.alert_id}`] })),
      replay: replays[id], setReplay: setter(setReplays),
      chat: chats[id], setChat: setter(setChats),
      openFrame: setOpenFrame,
    };
  }, [meta, cache, scenario, overrides, reviewed, replays, chats, setOverrides, setReviewed]);

  if (error) return (
    <div className="center-screen">
      <h1>Could not load the patrol data</h1>
      <p>{error}</p>
      <button className="btn primary" onClick={() => setAttempt(attempt + 1)}>Try again</button>
    </div>
  );
  if (!store) return <div className="center-screen"><p>Loading patrol data</p></div>;

  const open = store.data.alerts.filter((a) => !store.isReviewed(a)).length;

  return (
    <Store.Provider value={store}>
      <div className="shell">
        <aside className={`sidebar ${menu ? "open" : ""}`}>
          <div className="brand"><Crosshair size={22} /> AeroWatch</div>
          <nav>
            {GROUPS.map(([label, paths]) => (
              <div className="nav-group" key={label || "main"}>
                {label && <p className="nav-label">{label}</p>}
                {paths.map((to) => {
                  const [, name, Icon] = PAGES[to];
                  return (
                    <NavLink key={to} to={to} end={to === "/"} onClick={() => setMenu(false)}>
                      <Icon size={18} /> <span>{name}</span>
                      {to === "/alerts" && open > 0 && <em>{open}</em>}
                    </NavLink>
                  );
                })}
              </div>
            ))}
          </nav>
          <div className="side-foot">
            <strong>{store.meta.property}</strong>
            <span>Drone {store.meta.drone}</span>
            <a href="https://mevadata.org/" target="_blank" rel="noreferrer">Footage: MEVA, CC BY 4.0</a>
          </div>
        </aside>
        {menu && <div className="scrim" onClick={() => setMenu(false)} />}
        <div className="main">
          <header className="topbar">
            <button className="icon-btn menu-btn" aria-label="Open menu" onClick={() => setMenu(true)}><Menu size={20} /></button>
            <div className="segmented" role="group" aria-label="Patrol">
              {meta.scenarios.map((s) => (
                <button key={s.id} aria-pressed={store.scenario === s.id}
                  onClick={() => { if (s.id !== store.scenario && search) navigate(pathname, { replace: true }); setScenario(s.id); setOpenFrame(null); }}>
                  {s.id === "patrol" ? "Recorded patrol" : "Night drill (simulated)"}
                </button>
              ))}
            </div>
            <span className="muted topbar-span">
              {store.data.frames[0].timestamp.slice(0, 10)}, {store.data.frames[0].clock} to {store.data.frames.at(-1).clock}
            </span>
          </header>
          <main key={store.scenario}>
            <Routes>
              {NAV.map(([to, , , Page]) => <Route key={to} path={to} element={<Page />} />)}
              <Route path="*" element={<div className="empty"><h2>Page not found</h2><NavLink className="btn" to="/">Go to overview</NavLink></div>} />
            </Routes>
          </main>
        </div>
        {openFrame && <FrameDrawer id={openFrame} onClose={() => setOpenFrame(null)} />}
      </div>
    </Store.Provider>
  );
}
