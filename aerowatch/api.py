"""HTTP API for the React dashboard. Also serves the built frontend."""
from __future__ import annotations

import copy
import json
import mimetypes
import threading
import time
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from aerowatch import agent, config, index, llm, pipeline
from aerowatch.alerts import load_rules, priority
from aerowatch.simulate import make_observation, parse_objects
from aerowatch.vocab import counts, label

# Windows registries sometimes map these wrongly, which stops browsers loading media and modules.
for _ext, _type in ((".js", "text/javascript"), (".css", "text/css"), (".jpg", "image/jpeg"), (".mp4", "video/mp4")):
    mimetypes.add_type(_type, _ext)

Scenario = Literal["patrol", "drill"]
CLOCK = r"^$|^([01]\d|2[0-3]):[0-5]\d$"
DIST = config.ROOT / "frontend" / "dist"

if not config.DB_PATH.exists() or index.get_meta("patrol").get("schema") != pipeline.SCHEMA_VERSION:
    pipeline.run(use_llm=False)

app = FastAPI(title="AeroWatch API")
PATROL = pipeline.load_patrol()
ZONES = PATROL["zones"]


def _url(p: str | None) -> str:
    return "/media/" + p.replace("\\", "/").removeprefix("data/frames/") if p else ""


def _backdrop(f: dict) -> str:
    name = f"night_{f['location'].replace(' ', '-')}.jpg"
    return _url(name) if not f.get("image_path") and (config.FRAMES / name).exists() else ""


@lru_cache(maxsize=1)
def _videos() -> list[dict]:
    path = config.DATA / "videos.json"
    if not path.exists():
        return []
    return [{**v, "src": _url(v["src"]), "poster": _url(v["poster"])}
            for v in json.loads(path.read_text(encoding="utf-8")) if (config.FRAMES / v["src"]).exists()]


def _video_for(f: dict) -> str:
    if not f.get("image_path"):
        return ""
    return next((v["id"] for v in _videos() if v["segment"] == f.get("segment_id")), "")


def _frame(f: dict) -> dict:
    url = _url
    return {
        "backdrop": _backdrop(f), "video": _video_for(f),
        "highlights": f.get("highlights", []), "assessment": f.get("assessment", ""),
        "context": f.get("context", {"period": "", "notes": []}),
        "id": f["frame_id"], "segment": f.get("segment_id", ""), "clip": f.get("clip", ""),
        "image": url(f.get("image_path")), "overview": url(f.get("overview_path")),
        "timestamp": f["timestamp"], "clock": f["clock"], "location": f["location"],
        "altitude": f.get("altitude_m"), "battery": f.get("battery_pct"), "drone": f.get("drone_id", ""),
        "description": f.get("description", ""), "activity": f.get("activity", ""),
        "outline": f.get("outline", []), "counts": dict(counts(f["objects"])),
        "objects": [{**o, "label": label(o), **({"crop": _url(o["crop"])} if o.get("crop") else {})} for o in f["objects"]],
    }


def _clean(rows: list[dict]) -> list[dict]:
    return [{**{k: v for k, v in r.items() if k != "scenario"}, **({"crop": _url(r["crop"])} if r.get("crop") else {})} for r in rows]


@lru_cache(maxsize=2)
def _observations(scenario: str) -> list[dict]:
    return pipeline.load_observations(scenario)


@app.get("/api/meta")
def meta():
    cmp_path = config.DATA / "detector_comparison.json"
    return {
        "property": PATROL["property"], "drone": PATROL["drone_id"], "date": PATROL["patrol_date"],
        "zones": ZONES, "provider": llm.provider_name(), "rules": load_rules(),
        "scenarios": [{"id": s, "title": index.get_meta(s)["title"], "notes": index.get_meta(s)["notes"],
                       "frames": len(_observations(s))} for s in ("patrol", "drill")],
        "verification": json.loads(index.get_meta("patrol").get("verification", "{}")),
        "comparison": json.loads(cmp_path.read_text()) if cmp_path.exists() else None,
        "flights": [{"id": f["id"], "clip": f["clip"], "start": f["clip_start"], "frames": len(f["frames"]),
                     "zones": list(f["zones"])} for f in PATROL["flights"]],
    }


@app.get("/api/{scenario}")
def scenario_data(scenario: Scenario):
    frames = [_frame(f) for f in index.query_frames(scenario)]
    by_id = {f["id"]: f for f in frames}
    vehicles = defaultdict(list)
    for e in index.list_entities(scenario):
        vehicles[e["label"]].append({"location": e["location"], "first": e["first_seen"], "last": e["last_seen"],
                                     "frames": e["frames"], "frame_id": e["frame_id"], "type": e["type"]})
    stats = index.object_stats(scenario)
    kinds = defaultdict(Counter)
    for f in frames:
        for o in f["objects"]:
            kinds[o["type"]][o.get("body") or o.get("model") or o.get("wearing") or o.get("color", "unknown")] += 1
    for st in stats:
        st["breakdown"] = [{"name": k, "n": n} for k, n in kinds[st["type"]].most_common(4) if k not in ("unknown", st["type"])]

    def profile(name, visits):
        seen = [o for f in frames for o in f["objects"] if o["label"] == name]
        pick = lambda k: next((o[k] for o in seen if o.get(k)), "")
        return {k: pick(k) for k in ("color", "body", "make", "model", "features", "crop")}

    for name, visits in vehicles.items():
        for v in visits:
            o = next((o for o in by_id[v["frame_id"]]["objects"] if o["label"] == name), {})
            v.update(action=o.get("action", ""), place=o.get("place", ""), description=by_id[v["frame_id"]]["description"])
    return {
        "summary": index.get_meta(scenario)["summary"],
        "frames": frames,
        "events": _clean(index.query_events(scenario)),
        "alerts": _clean(sorted(index.list_alerts(scenario), key=priority)),
        "stats": stats,
        "videos": _videos() if scenario == "patrol" else [],
        "vehicles": sorted(({"label": k, "type": v[0]["type"], **profile(k, v), "visits": sorted(v, key=lambda x: x["first"])}
                            for k, v in vehicles.items()), key=lambda v: (-len(v["visits"]), v["label"])),
    }


@app.get("/api/{scenario}/search")
def search(scenario: Scenario, q: str = Query("", max_length=100), start: str = Query("", pattern=CLOCK),
           end: str = Query("", pattern=CLOCK), location: str = ""):
    return {"frames": [f["frame_id"] for f in index.query_frames(scenario, q, start, end, location)],
            "events": [e["event_id"] for e in index.query_events(scenario, q, start, end, location)]}


class Injected(BaseModel):
    after: int = Field(ge=0)
    time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    location: str
    text: str = Field(min_length=1, max_length=300)
    hold: int = Field(0, ge=0, le=30)
    altitude: float = Field(40, ge=0, le=500)
    battery: float = Field(80, ge=0, le=100)


class Overrides(BaseModel):
    disabled: list[str] = []
    closes: str = Field("", pattern=CLOCK)
    thresholds: dict[str, float] = {}


class Replay(BaseModel):
    position: int = Field(ge=0)
    injected: list[Injected] = Field([], max_length=50)
    overrides: Overrides = Overrides()


TUNABLE = ("min_count", "min_sec", "min_visits", "below")


def _rules(o: Overrides) -> dict:
    rules = copy.deepcopy(load_rules())
    if o.closes:
        rules["windows"]["after_hours"][0] = o.closes
    for r in rules["rules"]:
        r["enabled"] = r["id"] not in o.disabled
        key = next((k for k in TUNABLE if k in r), None)
        if key and r["id"] in o.thresholds:
            value = max(0, min(o.thresholds[r["id"]], 100000))
            r[key] = int(value) if key in ("min_count", "min_visits") else value
    return rules


@app.post("/api/{scenario}/replay")
def replay(scenario: Scenario, body: Replay):
    """Stateless replay: analysis is cheap, so each call rebuilds state from the inputs."""
    source = _observations(scenario)
    pos = min(body.position, len(source))
    analyst = pipeline.analyse([], ZONES, _rules(body.overrides))
    extra = 10000
    pending = sorted(body.injected, key=lambda i: i.after)

    def inject(upto: int):
        nonlocal extra
        while pending and pending[0].after <= upto:
            i = pending.pop(0)
            if i.location not in ZONES:
                raise HTTPException(422, "Unknown zone")
            ref = datetime.fromisoformat((analyst.frames[-1] if analyst.frames else source[0])["timestamp"])
            h, m = map(int, i.time.split(":"))
            start = ref.replace(hour=h, minute=m, second=0)
            if start < ref - timedelta(hours=12):
                start += timedelta(days=1)
            for k in range(i.hold + 1):
                extra += 1
                obs = make_observation((start + timedelta(minutes=k)).isoformat(), i.location, i.text, ZONES,
                                       i.altitude, i.battery, "custom")
                obs["frame_id"] = extra
                analyst.ingest(obs)

    for n, obs in enumerate(source[:pos]):
        inject(n)
        analyst.ingest(obs)
    inject(pos)
    return {
        "position": pos, "total": len(source),
        "current": _frame(analyst.frames[-1]) if analyst.frames else None,
        "events": _clean(analyst.events), "alerts": analyst.alerts,
        "track": [{"id": f["frame_id"], "clock": f["clock"], "location": f["location"],
                   "altitude": f.get("altitude_m"), "battery": f.get("battery_pct")} for f in analyst.frames],
    }


class Text(BaseModel):
    text: str = Field(max_length=300)


@app.post("/api/parse")
def parse(body: Text):
    found = defaultdict(int)
    for o in parse_objects(body.text):
        found[label(o)] += 1
    return [{"label": k, "count": v} for k, v in found.items()]


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    history: list[Message] = Field([], max_length=20)


_calls: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def _limit(request: Request, per_minute: int = 12):
    """Protect the free-tier quota on a public deployment."""
    who, now = request.client.host if request.client else "?", time.time()
    who = request.headers.get("x-vercel-forwarded-for") or who
    with _lock:
        q = _calls[who]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= per_minute:
            raise HTTPException(429, "Too many questions. Wait a minute and try again.")
        q.append(now)


@app.post("/api/{scenario}/ask")
def ask(scenario: Scenario, body: Question, request: Request):
    _limit(request)
    return agent.answer(body.question, scenario, [m.model_dump() for m in body.history])


app.mount("/media", StaticFiles(directory=config.FRAMES), name="media")

if (DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        target = (DIST / path).resolve()
        if path and target.is_file() and DIST.resolve() in target.parents:
            return FileResponse(target)
        return FileResponse(DIST / "index.html")
