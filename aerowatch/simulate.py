"""Text-described frames for drills and for live input from the dashboard."""
from __future__ import annotations

import json
import re
from pathlib import Path

from aerowatch.config import SIMULATION_PATH
from aerowatch.vocab import COLORS, SYNONYMS, VEHICLES

WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
         "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12}
KINDS = VEHICLES | {"person"}
ALIASES = {**{k: k for k in KINDS}, **{k: v for k, v in SYNONYMS.items() if v in KINDS},
           "suv": "car", "sedan": "car", "hatchback": "car", "intruder": "person", "intruders": "person", "guard": "person", "worker": "person", "workers": "person"}
COLOR_WORDS = {**{c: c for c in COLORS}, "grey": "gray", "silver": "silver"}
# Sentence starters are capitalised, but they are not vehicle names.
NOT_A_MODEL = {"the", "a", "an", "this", "that", "these", "those", "it", "its", "his", "her", "their",
               "our", "my", "some", "any", "no", "there", "here", "then", "and", "or"}
GONE = re.compile(r"\b(gone|left|departed|no longer)\b", re.I)


BODIES = {"suv": "SUV", "sedan": "sedan", "hatchback": "hatchback", "minivan": "minivan", "pickup": "pickup truck"}
VERBS = ("standing", "waiting", "parked", "driving", "walking", "running", "pacing", "stopped", "sitting", "loitering",
         "idling", "climbing", "lying", "entering", "leaving", "circling", "unloading", "loading", "gathering", "gathered", "moving")


def _details(obj: dict, rest: str, tail: str) -> None:
    """Pick up clothing and action from the words after an object."""
    rest = rest.strip().rstrip(".!")
    if obj["type"] == "person":
        m = re.match(r"(?:wearing|in|dressed in)\s+((?:an?\s+)?[a-z ]+?)(?=\s+(?:" + "|".join(VERBS) + r"|carrying|at|by|on|near)\b|$)", rest)
        if m and len(m.group(1).split()) <= 5 and not m.group(1).startswith(("the ", "front", "this")):
            obj["wearing"] = m.group(1)
        m = re.search(r"carrying\s+((?:an?\s+)?[a-z]+(?:\s[a-z]+)?)", rest)
        if m:
            obj["carrying"] = m.group(1)
    m = re.search(r"\b(" + "|".join(VERBS) + r")\b(.*)", rest)
    if m:
        after = (m.group(2) + tail).strip().rstrip(".!")
        split = re.search(r"\b(at|by|beside|near|in front of|outside|under|along|across|towards?|through|on|in the)\b.*", after)
        verb = (m.group(1) + " " + (after[:split.start()] if split else after)).strip()
        obj["action"] = " ".join(verb.split()[:5])
        if split:
            obj["place"] = " ".join(split.group(0).split()[:7])


def parse_objects(text: str) -> list[dict]:
    """Read objects from text such as 'a blue Ford F150 truck and two people near the gate'."""
    objects = []
    pieces = re.split(r"([,;.]|\band\b|\bwith\b|\bnear\b|\bbeside\b)", text)
    for ci in range(0, len(pieces), 2):
        clause = pieces[ci]
        tail = " " + "".join(pieces[ci + 1:ci + 3]) if ci + 2 < len(pieces) and pieces[ci + 1] in ("near", "beside") else ""
        tokens = re.findall(r"[A-Za-z0-9-]+", clause)
        low = [t.lower() for t in tokens]
        if "no" in low[:2] or GONE.search(clause):
            continue
        for i, t in enumerate(low):
            kind = ALIASES.get(t)
            if i + 1 < len(low) and low[i + 1] in ("station", "stop", "shelter", "park", "parking", "lot", "terminal"):
                continue  # "bus station" names a place
            if not kind or (i + 1 < len(low) and low[i + 1] in ALIASES):
                continue
            n, color, model = 1, "unknown", []
            for j in range(i - 1, max(-1, i - 6), -1):
                w = low[j]
                if w in COLOR_WORDS:
                    color = COLOR_WORDS[w]
                elif w.isdigit():
                    n = min(int(w), 50)
                    break
                elif w in WORDS:
                    n = WORDS[w]
                    break
                elif w not in NOT_A_MODEL and (tokens[j][0].isupper() or any(ch.isdigit() for ch in w)):
                    model.insert(0, tokens[j])
                else:
                    break
            obj = {"type": kind, "color": color if kind != "person" else "unknown", "confidence": 1.0}
            if model and kind != "person":
                obj["model"] = " ".join(model)
            body = BODIES.get(t) or (BODIES.get(low[i - 1]) if i else None)
            if body and not model:
                obj["body"] = body
            words = list(re.finditer(r"[A-Za-z0-9-]+", clause))
            _details(obj, clause[words[i].end():], tail)
            objects += [dict(obj) for _ in range(n)]
    return objects


def make_observation(timestamp: str, location: str, text: str, zones: dict, altitude_m: float = 40,
                     battery_pct: float = 80, segment_id: str = "drill") -> dict:
    z = zones.get(location, {})
    return {"segment_id": segment_id, "clip": "simulated", "timestamp": timestamp, "clock": timestamp[11:16],
            "location": location, "altitude_m": altitude_m, "battery_pct": battery_pct, "drone_id": "dock-1",
            "x": z.get("x"), "y": z.get("y"), "objects": parse_objects(text), "description": text,
            "activity": "", "image_path": ""}


def load_simulation(zones: dict, path: Path = SIMULATION_PATH) -> tuple[dict, list[dict]]:
    sim = json.loads(Path(path).read_text(encoding="utf-8"))
    obs = [make_observation(f["time"], f["location"], f["text"], zones, f.get("altitude_m", 40),
                            f.get("battery_pct", 80), f.get("segment", "drill")) for f in sim["frames"]]
    for i, (o, f) in enumerate(zip(obs, sim["frames"]), 1):
        o["frame_id"] = i
        o.update({k: f[k] for k in ("activity", "highlights", "assessment") if k in f})
    return sim, obs
