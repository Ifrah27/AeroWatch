"""Context kept across the whole patrol."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from aerowatch.vocab import DISTINCT_TYPES, counts, identity as label


def seconds(a: str, b: str) -> float:
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()


def is_distinctive(obj: dict, zone_kind: str) -> bool:
    """Whether an object is specific enough to follow as an individual."""
    # Ordinary cars look too alike from the air to follow by colour alone.
    return obj["type"] in DISTINCT_TYPES or (bool(obj.get("model")) and obj["type"] != "person")


class PatrolMemory:
    def __init__(self, zones: dict | None = None, visit_gap_sec: float = 600, miss_tolerance: int = 1, dwell_gap_sec: float = 300):
        self.zones = zones or {}
        self.dwell_gap_sec = dwell_gap_sec
        self.visit_gap_sec = visit_gap_sec
        self.miss_tolerance = miss_tolerance
        self.entities: dict[str, dict] = {}
        self.occupancy: dict[str, list[dict]] = defaultdict(list)
        self.presence: dict[tuple[str, str], dict] = {}
        self.tracks: dict[tuple[str, int], dict] = {}

    def kind(self, location: str) -> str:
        return self.zones.get(location, {}).get("kind", "area")

    def observe(self, obs: dict) -> dict:
        """Fold one observation into memory and report what changed."""
        loc, ts = obs["location"], obs["timestamp"]
        objects = obs.get("objects", [])
        now = counts(objects)
        history = self.occupancy[loc]
        previous = history[-1] if history else None
        history.append({"timestamp": ts, "counts": dict(now), "frame_id": obs["frame_id"],
                        "segment_id": obs.get("segment_id")})

        changes = {"previous": previous, "arrivals": [], "departures": [], "new_types": []}

        # Presence spans per object type in this zone.
        for kind in set(now) | {k for (l, k) in self.presence if l == loc}:
            key = (loc, kind)
            span = self.presence.get(key)
            if span and seconds(span["last"], ts) > self.visit_gap_sec:
                del self.presence[key]
                span = None
            if now.get(kind):
                if span is None:
                    span = self.presence[key] = {"first": ts, "last": ts, "frames": 0, "misses": 0, "peak": 0}
                    changes["new_types"].append(kind)
                elif seconds(span["last"], ts) > self.dwell_gap_sec:
                    # Too long unobserved to claim continuous presence.
                    span.update(first=ts, frames=0)
                span.update(last=ts, frames=span["frames"] + 1, misses=0, peak=max(span["peak"], now[kind]))
            elif span:
                span["misses"] += 1
                if span["misses"] > self.miss_tolerance:
                    del self.presence[key]

        # Individually followed vehicles.
        seen = {}
        for obj in objects:
            if is_distinctive(obj, self.kind(loc)):
                seen.setdefault(label(obj), obj)
        parking = self.kind(loc) == "parking"
        seg = obs.get("segment_id")
        for name, obj in seen.items():
            ent = self.entities.setdefault(name, {"label": name, "type": obj["type"], "visits": []})
            visit = next((v for v in reversed(ent["visits"]) if v["location"] == loc and v["open"]), None)
            # A parked vehicle is assumed to have stayed through a gap in coverage.
            if visit and not parking and seconds(visit["last"], ts) > self.visit_gap_sec:
                visit["open"] = False
                visit = None
            if visit is None:
                visit = {"location": loc, "first": ts, "last": ts, "frames": 0, "misses": 0,
                         "open": True, "frame_id": obs["frame_id"]}
                ent["visits"].append(visit)
                changes["arrivals"].append((ent, visit))
            visit.update(last=ts, frames=visit["frames"] + 1, misses=0, segment=seg)
        for name, ent in self.entities.items():
            if name in seen:
                continue
            for visit in ent["visits"]:
                if visit["open"] and visit["location"] == loc:
                    if not parking and seconds(visit["last"], ts) > self.visit_gap_sec:
                        visit["open"] = False  # gone at some unknown time during the gap
                        continue
                    # Another viewpoint may simply not cover the vehicle.
                    if visit.get("segment") != seg and (parking or seconds(visit["last"], ts) < 300):
                        continue
                    visit["misses"] += 1
                    if visit["misses"] > self.miss_tolerance + (2 if parking else 0):
                        visit["open"] = False
                        changes["departures"].append((ent, visit))

        # Stationary tracks inside one flight.
        for obj in objects:
            if obj.get("track_id") is None:
                continue
            key = (obs.get("segment_id", ""), obj["track_id"])
            tr = self.tracks.setdefault(key, {"first": ts, "last": ts, "frames": 0, "type": obj["type"]})
            tr.update(last=ts, frames=tr["frames"] + 1)
        return changes

    def visits(self, name: str, location: str | None = None) -> list[dict]:
        visits = self.entities.get(name, {}).get("visits", [])
        return [v for v in visits if location is None or v["location"] == location]
