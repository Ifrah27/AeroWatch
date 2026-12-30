"""Declarative alert rules, evaluated as each observation arrives."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from aerowatch.config import RULES_PATH
from aerowatch.context import group_phrase
from aerowatch.memory import PatrolMemory, seconds
from aerowatch.vocab import cap, count_phrase, label, plural


def load_rules(path: Path = RULES_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def priority(alert: dict) -> tuple:
    rank = {"high": 0, "medium": 1, "low": 2}.get(alert["severity"], 3)
    return rank, alert["rule"] not in ("fire_or_smoke", "person_down"), alert["timestamp"]


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def in_window(timestamp: str, window: list[str]) -> bool:
    t = datetime.fromisoformat(timestamp)
    now, start, end = t.hour * 60 + t.minute, _minutes(window[0]), _minutes(window[1])
    return start <= now < end if start <= end else now >= start or now < end


def duration_text(sec: float) -> str:
    if sec < 90:
        return f"{int(sec)} seconds"
    if sec >= 3600:
        h, m = divmod(round(sec / 60), 60)
        return f"{h} h {m} min" if m else f"{h} h"
    return f"{round(sec / 60)} minutes"


class AlertEngine:
    def __init__(self, config: dict | None = None):
        self.config = config or load_rules()
        self.last_fired: dict[tuple, str] = {}

    def evaluate(self, obs: dict, memory: PatrolMemory, changes: dict) -> list[dict]:
        fired = []
        for rule in self.config["rules"]:
            if not rule.get("enabled", True) or not self._applies(rule, obs, memory):
                continue
            hit = getattr(self, "_" + rule["type"])(rule, obs, memory, changes)
            if not hit:
                continue
            key = (rule["id"], obs["location"], hit.get("key", ""))
            last = self.last_fired.get(key)
            cooldown = rule.get("cooldown_sec", self.config.get("cooldown_sec", 900))
            if last and seconds(last, obs["timestamp"]) < cooldown:
                continue
            self.last_fired[key] = obs["timestamp"]
            fields = {"location": obs["location"], "clock": obs["clock"],
                      "altitude": f"{obs.get('altitude_m') or 0:g}", "battery": f"{obs.get('battery_pct') or 0:g}",
                      **hit}
            fired.append({
                "rule": rule["id"],
                "severity": rule["severity"],
                "category": rule.get("category", "security"),
                "timestamp": obs["timestamp"],
                "clock": obs["clock"],
                "location": obs["location"],
                "frame_id": obs["frame_id"],
                "message": cap(rule["message"].format(**fields)),
                "recommendation": cap(rule["recommendation"].format(**fields)),
                "evidence": hit.get("evidence", ""),
            })
        return fired

    def _applies(self, rule, obs, memory) -> bool:
        if "locations" in rule and obs["location"] not in rule["locations"]:
            return False
        if obs["location"] in rule.get("except_locations", []):
            return False
        if "zone_kinds" in rule and memory.kind(obs["location"]) not in rule["zone_kinds"]:
            return False
        if "window" in rule:
            window = self.config["windows"][rule["window"]]
            if not in_window(obs["timestamp"], window):
                return False
        return True

    @staticmethod
    def _matching(rule, obs):
        types = rule.get("objects")
        return [o for o in obs.get("objects", []) if not types or o["type"] in types]

    def _presence(self, rule, obs, memory, changes):
        found = self._matching(rule, obs)
        skip = rule.get("unless_action")
        if skip:
            # People who are only walking past are not the hazard this rule is for.
            found = [o for o in found if skip not in f"{o.get('action', '')} {o.get('pose', '')}".lower()
                     or "stand" in f"{o.get('action', '')} {o.get('pose', '')}".lower()]
        if len(found) < rule.get("min_count", 1):
            return None
        kind = found[0]["type"]
        subject = label(found[0]) if len(found) == 1 else count_phrase(len(found), kind if len({o['type'] for o in found}) == 1 else "vehicle")
        need = f" (rule threshold {rule['min_count']})" if rule.get("min_count", 1) > 1 else ""
        return {"subject": subject, "count": len(found),
                "evidence": f"{len(found)} detected in this frame{need}. {group_phrase(found)}".strip()}

    def _dwell(self, rule, obs, memory, changes):
        found = self._matching(rule, obs)
        if not found:
            return None
        kind = found[0]["type"]
        span = memory.presence.get((obs["location"], kind))
        subject = label(found[0]) if len(found) == 1 else plural(kind, 2)
        involved = [o for o in found if o["type"] == kind]
        if rule.get("per_object") and any(o.get("track_id") is not None for o in found):
            spans = [(memory.tracks[(obs.get("segment_id", ""), o["track_id"])], o) for o in found if o.get("track_id") is not None]
            span, obj = max(spans, key=lambda s: seconds(s[0]["first"], s[0]["last"]))
            subject, involved = label(obj), [obj]
        if not span:
            return None
        sec = seconds(span["first"], span["last"])
        if sec < rule["min_sec"] or span["frames"] < rule.get("min_frames", 2):
            return None
        return {"subject": subject, "duration": duration_text(sec),
                "evidence": f"Present for {duration_text(sec)} in {span['frames']} frames since {span['first'][11:16]} "
                            f"(rule threshold {duration_text(rule['min_sec'])}). {group_phrase(involved)}".strip()}

    def _repeat(self, rule, obs, memory, changes):
        for ent, visit in changes["arrivals"]:
            if rule.get("objects") and ent["type"] not in rule["objects"]:
                continue
            visits = memory.visits(ent["label"], None if rule.get("anywhere") else obs["location"])
            if len(visits) >= rule["min_visits"]:
                times = ", ".join(v["first"][11:16] for v in visits)
                return {"key": ent["label"], "subject": ent.get("name", ent["label"]), "count": len(visits),
                        "evidence": f"Visits at {times}."}
        return None

    def _telemetry(self, rule, obs, memory, changes):
        value = obs.get(rule["field"])
        if value is None or value >= rule["below"]:
            return None
        name, unit = {"altitude_m": ("Altitude", " m"), "battery_pct": ("Battery", "%")}.get(rule["field"], (rule["field"], ""))
        return {"evidence": f"{name} is {value:g}{unit}, below the safe minimum of {rule['below']:g}{unit}."}

    def _keyword(self, rule, obs, memory, changes):
        text = f"{obs.get('activity', '')} {obs.get('description', '')}".lower()
        for word in rule["keywords"]:
            if word in text:
                return {"subject": word, "evidence": f"Frame description mentions '{word}': \"{obs.get('description', '')}\""}
        return None
