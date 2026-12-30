"""Turn object attributes and patrol memory into readable context."""
from __future__ import annotations

from collections import Counter

import re

from aerowatch.memory import is_distinctive, seconds
from aerowatch.vocab import cap, count_phrase, counts, identity, join, label

DEFAULT_ACTION = {"parked": "parked", "stationary": "staying in one spot", "walking": "walking",
                  "standing": "standing", "sitting": "sitting"}


def action_of(o: dict) -> str:
    if o.get("action"):
        return o["action"]
    if o["type"] == "person":
        if o.get("group", 1) >= 3:
            return "gathered with others"
        return DEFAULT_ACTION.get(o.get("pose")) or DEFAULT_ACTION.get(o.get("motion"), "")
    return DEFAULT_ACTION.get(o.get("motion"), "")


def doing(o: dict) -> str:
    place = o.get("place") or (f"near a {o['near']}" if o.get("near") else "")
    return " ".join(x for x in (action_of(o), place) if x)


def phrase(o: dict, named: bool = True) -> str:
    """'person in a red jacket carrying a bag, waiting beside the doors'."""
    s = label(o) if named else ""
    if o.get("carrying"):
        s += f" carrying {o['carrying']}"
    text = f"{s} {doing(o)}".strip()
    return re.sub(r"\b(\w+)( \1\b)+", r"\1", text, flags=re.I)


def group_phrase(objs: list[dict], limit: int = 3) -> str:
    if not objs:
        return ""
    if len(objs) == 1:
        return cap(phrase(objs[0])) + "." if doing(objs[0]) else ""
    if objs[0]["type"] == "person":
        # Prefer the most distinctive people and never repeat a description.
        order = sorted(objs, key=lambda o: (o.get("wearing", "dark clothing") == "dark clothing", not o.get("place")))
        parts = list(dict.fromkeys(phrase(o) for o in order if phrase(o) != "person"))[:limit]
        if not parts:
            return ""
        more = len(objs) - len(parts)
        return cap("; ".join(parts)) + (f"; and {more} more." if more else ".")
    c = Counter(label(o) for o in objs)
    if set(c) == {objs[0]["type"]}:
        return ""
    top = [f"{n} × {k}" if n > 1 else k for k, n in c.most_common(limit)]
    more = sum(c.values()) - sum(n for _, n in c.most_common(limit))
    return "Includes " + join(top + ([f"{more} other" + ("s" if more > 1 else "")] if more else [])) + "."


def period(ts: str, windows: dict) -> str:
    from aerowatch.alerts import in_window

    if "night" in windows and in_window(ts, windows["night"]):
        return "night"
    if "after_hours" in windows and in_window(ts, windows["after_hours"]):
        return "after hours"
    return "opening hours"


def frame_context(obs: dict, memory, changes: dict, windows: dict) -> dict:
    """What the analyst knows about this zone at the moment the frame arrives."""
    from aerowatch.alerts import duration_text

    loc, ts = obs["location"], obs["timestamp"]
    now, prev = counts(obs["objects"]), changes["previous"]
    notes = []
    if prev is None:
        notes.append(f"First look at {loc} today.")
    else:
        gap = duration_text(seconds(prev["timestamp"], ts))
        diffs = [f"{count_phrase(now.get(k, 0), k)} (was {prev['counts'].get(k, 0)})"
                 for k in sorted(set(now) | set(prev["counts"])) if now.get(k, 0) != prev["counts"].get(k, 0)]
        notes.append(f"Since the last look {gap} earlier: {join(diffs[:3])}." if diffs else f"No change in numbers since the last look {gap} earlier.")
    span = memory.presence.get((loc, "person"))
    if span and now.get("person") and span["frames"] > 1:
        notes.append(f"People have been here for {duration_text(seconds(span['first'], ts))} across {span['frames']} frames.")
    hist = memory.occupancy[loc]
    if now.get("person", 0) >= 3 and len(hist) > 2 and now["person"] > max(h["counts"].get("person", 0) for h in hist[:-1]):
        notes.append("This is the most people seen here so far today.")
    for o in obs["objects"]:
        if is_distinctive(o, memory.kind(loc)):
            visits = memory.visits(identity(o))
            here = [v for v in visits if v["location"] == loc]
            if len(here) > 1:
                notes.append(f"{cap(label(o))} is on visit {len(here)} to this zone today.")
            elif len(visits) > 1:
                other = [v for v in visits if v["location"] != loc][-1]
                notes.append(f"{cap(label(o))} was also seen at {other['location']} at {other['first'][11:16]}.")
    return {"period": period(ts, windows), "notes": list(dict.fromkeys(notes))[:4]}


def annotate_objects(obs: dict, memory) -> list[dict]:
    """Copy objects with per-frame history attached."""
    out = []
    for o in obs["objects"]:
        o = dict(o)
        tr = memory.tracks.get((obs.get("segment_id", ""), o.get("track_id")))
        if tr and tr["frames"] > 1:
            o["since"] = tr["first"][11:16]
            o["dwell"] = int(seconds(tr["first"], tr["last"]))
        if is_distinctive(o, memory.kind(obs["location"])):
            o["visits"] = len(memory.visits(identity(o)))
        if not o.get("action") and action_of(o):
            o["action"] = action_of(o)
        out.append(o)
    return out
