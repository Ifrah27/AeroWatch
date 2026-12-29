"""SQLite frame index with structured filters and full-text search."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from aerowatch.config import DB_PATH
from aerowatch.vocab import VEHICLES, attributes, label, normalise, search_text

SCHEMA = """
CREATE TABLE frames (
    scenario TEXT, frame_id INTEGER, segment_id TEXT, clip TEXT, image_path TEXT, overview_path TEXT,
    timestamp TEXT, clock TEXT, location TEXT, altitude_m REAL, battery_pct REAL, drone_id TEXT,
    pos_x REAL, pos_y REAL, description TEXT, activity TEXT, object_text TEXT, objects_json TEXT, outline_json TEXT, extra_json TEXT,
    PRIMARY KEY (scenario, frame_id)
);
CREATE INDEX frames_time ON frames (scenario, timestamp);
CREATE INDEX frames_loc ON frames (scenario, location, timestamp);
CREATE TABLE detections (
    scenario TEXT, frame_id INTEGER, type TEXT, color TEXT, label TEXT, motion TEXT, confidence REAL, attrs TEXT
);
CREATE INDEX det_type ON detections (scenario, type, color);
CREATE INDEX det_frame ON detections (scenario, frame_id);
CREATE VIRTUAL TABLE frames_fts USING fts5(scenario UNINDEXED, frame_id UNINDEXED, body, tokenize='porter');
CREATE TABLE events (
    event_id INTEGER PRIMARY KEY, scenario TEXT, timestamp TEXT, clock TEXT, location TEXT, kind TEXT,
    object_type TEXT, object_label TEXT, count INTEGER, message TEXT, frame_id INTEGER, context TEXT, crop TEXT
);
CREATE INDEX events_obj ON events (scenario, object_type, timestamp);
CREATE TABLE alerts (
    alert_id INTEGER PRIMARY KEY, scenario TEXT, severity TEXT, category TEXT, rule TEXT, timestamp TEXT,
    clock TEXT, location TEXT, frame_id INTEGER, message TEXT, recommendation TEXT, evidence TEXT, context TEXT
);
CREATE TABLE entities (
    scenario TEXT, label TEXT, type TEXT, location TEXT, first_seen TEXT, last_seen TEXT,
    frames INTEGER, frame_id INTEGER
);
CREATE TABLE meta (scenario TEXT, key TEXT, value TEXT, PRIMARY KEY (scenario, key));
"""

EXTRA = ("highlights", "assessment", "context", "simulated_view")
STOP = {"a", "an", "the", "at", "in", "on", "of", "show", "all", "me", "frames", "frame", "events", "event", "near", "with"}


@contextmanager
def connect(path: Path = DB_PATH):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def reset(path: Path = DB_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    with connect(path) as conn:
        conn.executescript(SCHEMA)


def save_scenario(scenario: str, analyst, meta: dict, path: Path = DB_PATH) -> None:
    with connect(path) as conn:
        for f in analyst.frames:
            objs = f["objects"]
            text = search_text(objs)
            conn.execute("INSERT INTO frames VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                scenario, f["frame_id"], f.get("segment_id", ""), f.get("clip", ""), f.get("image_path", ""),
                f.get("overview_path", ""), f["timestamp"], f["clock"], f["location"], f.get("altitude_m"),
                f.get("battery_pct"), f.get("drone_id", ""), f.get("x"), f.get("y"), f["description"],
                f.get("activity", ""), text, json.dumps(objs), json.dumps(f.get("outline", [])),
                json.dumps({k: f[k] for k in EXTRA if f.get(k)})))
            conn.executemany("INSERT INTO detections VALUES (?,?,?,?,?,?,?,?)", [
                (scenario, f["frame_id"], o["type"], o.get("color", "unknown"), label(o), o.get("motion", ""),
                 o.get("confidence"), attributes(o)) for o in objs])
            conn.execute("INSERT INTO frames_fts VALUES (?,?,?)", (
                scenario, f["frame_id"], f"{f['description']} {f.get('activity', '')} {f['location']} {' '.join(f.get('highlights', []))} {text}"))
        conn.executemany(
            "INSERT INTO events (scenario,timestamp,clock,location,kind,object_type,object_label,count,message,frame_id,context,crop)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [(scenario, e["timestamp"], e["clock"], e["location"], e["kind"], e["object_type"], e["object_label"],
              e["count"], e["message"], e["frame_id"], e.get("context", ""), e.get("crop", "")) for e in analyst.events])
        conn.executemany(
            "INSERT INTO alerts (scenario,severity,category,rule,timestamp,clock,location,frame_id,message,recommendation,evidence,context)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [(scenario, a["severity"], a["category"], a["rule"], a["timestamp"], a["clock"], a["location"],
              a["frame_id"], a["message"], a["recommendation"], a["evidence"], a.get("context", "")) for a in analyst.alerts])
        conn.executemany("INSERT INTO entities VALUES (?,?,?,?,?,?,?,?)", [
            (scenario, e.get("name", e["label"]), e["type"], v["location"], v["first"], v["last"], v["frames"], v["frame_id"])
            for e in analyst.memory.entities.values() for v in e["visits"]])
        conn.executemany("INSERT INTO meta VALUES (?,?,?)", [(scenario, k, str(v)) for k, v in meta.items()])


def _rows(sql, params, path):
    with connect(path) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _filters(scenario, start, end, location):
    sql, params = ["scenario = ?"], [scenario]
    if start and end and start > end:  # window crossing midnight
        sql.append("(clock >= ? OR clock <= ?)")
        params += [start, end]
    elif start:
        sql.append("clock >= ?")
        params.append(start)
    if end and not (start and start > end):
        sql.append("clock <= ?")
        params.append(end)
    if location:
        sql.append("location = ?")
        params.append(location)
    return sql, params


def _terms(query: str) -> list[str]:
    return [t for t in normalise(query) if t not in STOP]


def _object_clause(terms: list[str]):
    """All terms must hold for the same object, so 'red truck' is one vehicle."""
    sql, params = [], []
    for t in terms:
        if t in ("vehicle", "vehicles"):
            sql.append(f"type IN ({','.join('?' * len(VEHICLES))})")
            params += sorted(VEHICLES)
        elif t in VEHICLES or t == "person":
            sql.append("type = ?")
            params.append(t)
        elif t == "gray":
            sql.append("color IN ('gray', 'silver')")
        else:
            sql.append("(color = ? OR motion = ? OR (' ' || lower(label) || ' ') LIKE ? OR (' ' || replace(attrs, ',', '') || ' ') LIKE ?)")
            params += [t, t, f"% {t} %", f"% {t} %"]
    return " AND ".join(sql), params


def query_frames(scenario="patrol", query="", start="", end="", location="", limit=1000, path: Path = DB_PATH):
    where, params = _filters(scenario, start, end, location)
    terms = _terms(query)
    base = f"SELECT * FROM frames WHERE {' AND '.join(where)}"
    order = " ORDER BY timestamp, frame_id LIMIT ?"
    if not terms:
        rows = _rows(base + order, params + [limit], path)
    else:
        clause, cparams = _object_clause(terms)
        rows = _rows(base + f" AND frame_id IN (SELECT frame_id FROM detections WHERE scenario = ? AND {clause})" + order,
                     params + [scenario] + cparams + [limit], path)
        if not rows and not any(t in VEHICLES or t == "person" for t in terms):
            match = " AND ".join(f'"{t}"' for t in terms)
            rows = _rows(base + " AND frame_id IN (SELECT frame_id FROM frames_fts WHERE frames_fts MATCH ? AND scenario = ?)" + order,
                         params + [match, scenario, limit], path)
    return [_decode(r) for r in rows]


def _decode(r: dict) -> dict:
    r["objects"] = json.loads(r.pop("objects_json"))
    r["outline"] = json.loads(r.pop("outline_json"))
    r.update(json.loads(r.pop("extra_json") or "{}"))
    return r


def get_frame(scenario, frame_id, path: Path = DB_PATH):
    rows = _rows("SELECT * FROM frames WHERE scenario = ? AND frame_id = ?", (scenario, frame_id), path)
    return _decode(rows[0]) if rows else None


def query_events(scenario="patrol", query="", start="", end="", location="", path: Path = DB_PATH):
    where, params = _filters(scenario, start, end, location)
    for t in _terms(query):
        if t in ("vehicle", "vehicles"):
            where.append(f"object_type IN ({','.join('?' * len(VEHICLES))})")
            params += sorted(VEHICLES)
        elif t in VEHICLES or t == "person":
            where.append("object_type = ?")
            params.append(t)
        else:
            where.append("lower(message || ' ' || coalesce(context, '')) LIKE ?")
            params.append(f"%{t}%")
    return _rows(f"SELECT * FROM events WHERE {' AND '.join(where)} ORDER BY timestamp, event_id", params, path)


def list_alerts(scenario="patrol", path: Path = DB_PATH):
    return _rows("SELECT * FROM alerts WHERE scenario = ? ORDER BY timestamp, alert_id", (scenario,), path)


def list_entities(scenario="patrol", path: Path = DB_PATH):
    return _rows("SELECT * FROM entities WHERE scenario = ? ORDER BY label, first_seen", (scenario,), path)


def object_stats(scenario="patrol", path: Path = DB_PATH):
    return _rows("""
        SELECT type, SUM(n) AS detections, COUNT(*) AS frames, MAX(n) AS peak FROM
        (SELECT type, frame_id, COUNT(*) AS n FROM detections WHERE scenario = ? GROUP BY type, frame_id)
        GROUP BY type ORDER BY detections DESC""", (scenario,), path)


def get_meta(scenario="patrol", path: Path = DB_PATH) -> dict:
    if not Path(path).exists():
        return {}
    return {r["key"]: r["value"] for r in _rows("SELECT key, value FROM meta WHERE scenario = ?", (scenario,), path)}
