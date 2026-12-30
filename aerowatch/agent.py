"""Question answering over the index through a small set of tools."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from aerowatch import index, llm
from aerowatch.config import DB_PATH
from aerowatch.vocab import VEHICLES, count_phrase, counts, join, label, normalise

TOOLS = {
    "search_events": "Logged events. Args: query (e.g. 'truck', 'blue truck'), start, end (HH:MM), location.",
    "search_frames": "Indexed frames. Args: query, start, end, location.",
    "list_alerts": "Alerts with evidence and recommendations. Args: location.",
    "vehicle_history": "Visits of individually followed vehicles. Args: query.",
    "object_stats": "Which objects were seen, with examples of specific vehicles and people. No args.",
    "zone_report": "Peak and latest counts and activity for one zone. Args: location.",
    "timeline": "Chronological overview of the whole patrol with what happened in each period. No args.",
}


class Tools:
    def __init__(self, scenario: str, path: Path = DB_PATH):
        self.scenario, self.path = scenario, path
        self.frames = index.query_frames(scenario, path=path)
        self.locations = sorted({f["location"] for f in self.frames})

    def _loc(self, location: str) -> str:
        location = (location or "").lower().strip()
        if not location or location in self.locations:
            return location
        for loc in self.locations:
            if location in loc or any(w in loc.split() for w in location.split() if len(w) > 3):
                return loc
        return location

    def _args(self, a: dict) -> dict:
        return {"query": str(a.get("query") or ""), "start": _clock(a.get("start")), "end": _clock(a.get("end")),
                "location": self._loc(a.get("location")), "path": self.path}

    def call(self, name: str, args: dict | None = None):
        if name not in TOOLS:
            return {"error": f"unknown tool {name}"}
        return getattr(self, name)(args if isinstance(args, dict) else {})

    def search_events(self, a):
        rows = index.query_events(self.scenario, **self._args(a))
        return {"total": len(rows), "events": [{"frame_id": r["frame_id"], "log": r["message"], "context": r.get("context") or ""} for r in rows[:20]]}

    def search_frames(self, a):
        rows = index.query_frames(self.scenario, **self._args(a))
        step = max(1, len(rows) // 10)
        return {"total": len(rows), "frames": [
            {"frame_id": r["frame_id"], "time": r["clock"], "location": r["location"],
             "counts": dict(counts(r["objects"])), "activity": r.get("activity", ""), "description": r["description"],
             "context": r.get("context", {}).get("notes", [])[:2]} for r in rows[::step][:10]]}

    def list_alerts(self, a):
        loc = self._loc(a.get("location"))
        return [{k: r[k] for k in ("clock", "severity", "location", "message", "evidence", "context", "recommendation", "frame_id")}
                for r in index.list_alerts(self.scenario, self.path) if not loc or r["location"] == loc]

    def vehicle_history(self, a):
        terms = normalise(str(a.get("query") or ""))
        out = defaultdict(list)
        for r in index.list_entities(self.scenario, self.path):
            words = set(normalise(r["label"])) | {r["type"], "vehicle", "vehicles"}
            if all(t in words for t in terms):
                out[r["label"]].append(f"{r['location']} {r['first_seen'][11:16]}-{r['last_seen'][11:16]}")
        trips = {}
        for name, rows in out.items():
            times = sorted(r.split()[-1].split("-")[0] for r in rows)
            groups, cur = [], []
            for t in times:
                if cur:
                    prev = cur[-1]
                    gap = (int(t[:2]) * 60 + int(t[3:])) - (int(prev[:2]) * 60 + int(prev[3:]))
                    gap += 24 * 60 if gap < 0 else 0
                    if gap > 40:
                        groups.append(cur); cur = []
                cur.append(t)
            if cur:
                groups.append(cur)
            trips[name] = {"visits": len(groups), "visit_times": [" to ".join((g[0], g[-1])) if g[0] != g[-1] else g[0] for g in groups]}
        return {"note": "Vehicles are matched by colour and type. A visit is one trip: sightings within 40 minutes count as the same visit, even if the vehicle moved between zones.",
                "vehicles": dict(list(out.items())[:15]), "trips": trips}

    def object_stats(self, a):
        seen = defaultdict(Counter)
        for f in self.frames:
            for o in f["objects"]:
                if label(o) != o["type"]:
                    seen[o["type"]][label(o)] += 1
        return [{"type": r["type"], "frames_seen": r["frames"], "max_in_one_frame": r["peak"],
                 "examples": [k for k, _ in seen[r["type"]].most_common(5)]}
                for r in index.object_stats(self.scenario, self.path)]

    def timeline(self, a):
        rows = index.query_events(self.scenario, path=self.path)
        step = max(1, len(rows) // 20)
        return [{"frame_id": r["frame_id"], "log": r["message"]} for r in rows[::step][:20]]

    def zone_report(self, a):
        loc = self._loc(a.get("location"))
        rows = [f for f in self.frames if f["location"] == loc]
        if not rows:
            return {"error": f"no frames for '{loc}'", "zones": self.locations}
        peak = {}
        for f in rows:
            for k, n in counts(f["objects"]).items():
                if n > peak.get(k, (0, ""))[0]:
                    peak[k] = (n, f["clock"])
        last = rows[-1]
        return {"location": loc, "frames": len(rows), "covered": f"{rows[0]['clock']}-{last['clock']}",
                "peak": {k: f"{n} at {t}" for k, (n, t) in peak.items()},
                "activities": [f"{f['clock']} {f['activity']}" for f in rows if f.get("activity")][-8:],
                "latest": {"time": last["clock"], "counts": dict(counts(last["objects"])), "description": last["description"]}}


def _clock(v) -> str:
    m = re.match(r"^(\d{1,2})(?::(\d{2}))?", str(v or "").strip())
    return f"{int(m.group(1)):02d}:{m.group(2) or '00'}" if m else ""


def plan_locally(question: str, tools: Tools) -> list[dict]:
    q = question.lower()
    words = normalise(q)
    loc = next((l for l in tools.locations if l in q), "") or next(
        (l for l in tools.locations if any(w in words for w in l.split() if w not in ("main", "road"))), "")
    times = re.findall(r"\b\d{1,2}:\d{2}\b", q)
    if "midnight" in q:
        times = ["00:00", "00:59"]
    span = {}
    if len(times) >= 2:
        span = {"start": times[0], "end": times[1]}
    elif times:
        t = _clock(times[0])
        span = {"start": t} if "after" in q else {"end": t} if "before" in q else {"start": t[:2] + ":00", "end": t[:2] + ":59"}
    kinds = [w for w in words if w in VEHICLES or w in ("person", "vehicle", "vehicles")]
    colors = [w for w in words if w in ("white", "black", "gray", "silver", "red", "orange", "yellow", "green", "blue")]
    query = " ".join(colors[:1] + kinds[:1])
    if any(w in q for w in ("alert", "alarm", "incident", "recommend", "should i", "warning", "suspicious")):
        return [{"tool": "list_alerts", "args": {"location": loc}}]
    if kinds and any(w in q for w in ("again", "twice", "times", "history", "visit", "return")):
        return [{"tool": "vehicle_history", "args": {"query": query}}]
    if kinds or colors:
        args = {"query": query, "location": loc, **span}
        return [{"tool": "search_events", "args": args}, {"tool": "search_frames", "args": args}]
    if loc:
        return [{"tool": "zone_report", "args": {"location": loc}}, {"tool": "list_alerts", "args": {"location": loc}}]
    if span:
        return [{"tool": "search_events", "args": span}]
    return [{"tool": "object_stats", "args": {}}, {"tool": "list_alerts", "args": {}}]


def render_locally(results: list[tuple[str, object]]) -> str:
    parts = []
    for name, r in results:
        if name == "list_alerts":
            parts.append(" ".join(f"{a['message']} {a['recommendation']}" for a in r[:4]) or "No alerts were raised.")
        elif name == "object_stats":
            parts.append("Objects seen: " + join([f"{s['type']} (in {s['frames_seen']} frames, up to {s['max_in_one_frame']} at once" + (f", such as {s['examples'][0]}" if s.get("examples") else "") + ")" for s in r]) + "."
                         if r else "No objects were seen.")
        elif name == "search_events":
            parts.append(f"{count_phrase(r['total'], 'event')} found. " + " ".join(e["log"] for e in r["events"][:5])
                         if r["total"] else "No matching events.")
        elif name == "timeline":
            parts.append(" ".join(e["log"] for e in r[:6]))
        elif name == "search_frames":
            if r["total"]:
                parts.append(f"Seen in {count_phrase(r['total'], 'frame')}, for example at "
                             + join([f"{f['time']} ({f['location']})" for f in r["frames"][:4]]) + ".")
        elif name == "vehicle_history":
            v = r["vehicles"]
            trips = r.get("trips") or {}
            parts.append(" ".join(
                (f"{k}: {count_phrase(trips[k]['visits'], 'visit')} ({'; '.join(trips[k]['visit_times'])})." if k in trips
                 else f"{k}: {count_phrase(len(x), 'visit')} ({'; '.join(x[:5])}).")
                for k, x in list(v.items())[:4]) or "No followed vehicle matches that.")
        elif name == "zone_report":
            parts.append(r.get("error") or f"{r['location'].capitalize()} was covered {r['covered']}. Peaks: "
                         + (join([f"{k} {p}" for k, p in r["peak"].items()]) or "nothing seen") + ".")
    return " ".join(parts)


def _mentioned(location: str, text: str) -> bool:
    words = set(re.findall(r"[a-z0-9]+", text.lower()))
    keys = [w for w in location.split() if w not in ("main", "road", "the")]
    return location in text.lower() or any(w in words for w in keys)


def ground_plan(plan: list[dict], question: str, history: list[dict] | None, locations: list[str]) -> list[dict]:
    """Drop zone and time filters the question never asked for. The model sometimes invents them."""
    said = question + " " + " ".join(m.get("content", "") for m in (history or [])[-4:])
    asked_time = bool(re.search(r"\b\d{1,2}:\d{2}\b|midnight|morning|evening|afternoon|night|after|before", said, re.I))
    cleaned = []
    for call in plan:
        args = dict(call.get("args") or {})
        loc = str(args.get("location") or "").strip()
        if loc and loc.lower() not in ("all", "any", "none") and loc in locations and not _mentioned(loc, said):
            args.pop("location", None)
        elif loc.lower() in ("all", "any", "none", ""):
            args.pop("location", None)
        if not asked_time:
            args.pop("start", None)
            args.pop("end", None)
        cleaned.append({"tool": call["tool"], "args": args})
    q = question.lower()
    if any(w in q for w in ("fire", "smoke", "flame")) and not any(c["tool"] == "list_alerts" for c in cleaned):
        cleaned = [{"tool": "list_alerts", "args": {}}] + cleaned
    if any(w in q for w in ("how many times", "twice", "visit", "come back", "return")) and not any(c["tool"] == "vehicle_history" for c in cleaned):
        query = " ".join(w for w in ("blue", "white", "black", "red", "truck", "van", "bus", "ford", "f150") if w in q or w in said.lower())
        cleaned = [{"tool": "vehicle_history", "args": {"query": query or "truck"}}] + [c for c in cleaned if c["tool"] != "vehicle_history"]
    return cleaned[:3]


def focus_alerts(results: list, question: str, history: list[dict] | None) -> list:
    """Keep a follow-up about one vehicle from listing unrelated alerts."""
    said = (question + " " + " ".join(m.get("content", "") for m in (history or [])[-4:])).lower()
    marks = [w for w in ("truck", "van", "bus", "ford", "f150", "pickup") if w in said]
    if not marks or not any(w in question.lower() for w in ("alert", "recommend", "action", "that")):
        return results
    focused = []
    for name, r in results:
        if name == "list_alerts" and isinstance(r, list):
            kept = [a for a in r if any(m in a.get("message", "").lower() for m in marks + ["ford", "f150"])]
            r = kept or r
        focused.append((name, r))
    return focused


def answer(question: str, scenario: str = "patrol", history: list[dict] | None = None, path: Path = DB_PATH) -> dict:
    """Return {'text', 'tools', 'frame_ids', 'source'}."""
    question = question.strip()
    if not question:
        return {"text": "Ask about a time, a place, or an object.", "tools": [], "frame_ids": [], "source": "local"}
    tools = Tools(scenario, path)
    summary = index.get_meta(scenario, path).get("summary", "")
    convo = "\n".join(f"{m['role']}: {m['content']}" for m in (history or [])[-6:])
    span = f"{tools.frames[0]['clock']} to {tools.frames[-1]['clock']}" if tools.frames else "empty"

    plan = None
    if llm.providers():
        reply = llm.ask_json(
            "You plan lookups for a drone security analyst. Choose 1-3 tool calls that gather what is needed.\n"
            f"Tools:\n" + "\n".join(f"- {k}: {v}" for k, v in TOOLS.items()) +
            f"\nZones: {', '.join(tools.locations)}. Coverage: {span}.\n"
            "Keep query to one or two words: an object type, colour, body style (suv, sedan), make or action. "
            "Set location only when the question or the conversation names that zone. Set start or end only when a time is asked. "
            "Use vehicle_history for how many times a vehicle came. Use list_alerts for fire, smoke or what to do.\n"
            f"Conversation so far:\n{convo or '(none)'}\nQuestion: {question}\n"
            'Return JSON: {"calls": [{"tool": "...", "args": {}}]}', max_tokens=1500)
        calls = reply.get("calls") if isinstance(reply, dict) else None
        if isinstance(calls, list):
            plan = [c for c in calls[:3] if isinstance(c, dict) and c.get("tool") in TOOLS] or None
    planned = plan is not None
    plan = ground_plan(plan or plan_locally(question, tools), question, history, tools.locations)
    results = focus_alerts([(c["tool"], tools.call(c["tool"], c.get("args"))) for c in plan], question, history)

    frame_ids: list[int] = []
    for name, r in results:
        rows = {"list_alerts": lambda: r, "search_events": lambda: r["events"],
                "search_frames": lambda: r["frames"], "timeline": lambda: r}.get(name, list)()
        frame_ids += [x["frame_id"] for x in rows if isinstance(x, dict) and "frame_id" in x]
    frame_ids = list(dict.fromkeys(frame_ids))[:3]

    text, source = None, "local"
    if planned:
        text = llm.ask(
            "You are AeroWatch, a drone security analyst talking to the property owner. Answer only from the "
            "tool results. If they do not contain the answer, say so. Be concise: at most five sentences or a short list. "
            "Give times, places and the specific details available (which vehicle, what people were doing, earlier history). "
            "When the results include trips, use that visit count. Sightings a few minutes apart in different zones are one visit. Do not mention tools or frame ids.\n"
            f"Patrol summary: {summary}\nConversation so far:\n{convo or '(none)'}\n"
            f"Tool results: {json.dumps(results)[:12000]}\nQuestion: {question}", max_tokens=2000)
        if text:
            source = llm.provider_name()
    return {"text": text or render_locally(results), "tools": [c["tool"] for c in plan],
            "frame_ids": frame_ids, "source": source}
