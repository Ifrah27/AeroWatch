"""Streaming analyst: one observation in, events and alerts out."""
from __future__ import annotations

from aerowatch.alerts import AlertEngine, duration_text, load_rules, priority
from aerowatch.context import annotate_objects, doing, frame_context, group_phrase, phrase
from aerowatch.memory import PatrolMemory, is_distinctive, seconds
from aerowatch.vocab import cap, count_phrase, counts, describe, identity, label


def _ordinal(n: int) -> str:
    return {2: "second", 3: "third", 4: "fourth", 5: "fifth"}.get(n, f"{n}th")


class Analyst:
    def __init__(self, zones: dict | None = None, rules: dict | None = None):
        rules = rules or load_rules()
        self.windows = rules.get("windows", {})
        self.last_activity: dict[str, tuple[str, str]] = {}
        mem = rules.get("memory", {})
        self.memory = PatrolMemory(zones, mem.get("visit_gap_sec", 600), mem.get("miss_tolerance", 1))
        self.engine = AlertEngine(rules)
        self.frames: list[dict] = []
        self.events: list[dict] = []
        self.alerts: list[dict] = []

    def _event(self, obs, kind, obj_type, obj_label, count, message, context="", focus=None):
        return {"timestamp": obs["timestamp"], "clock": obs["clock"], "location": obs["location"],
                "kind": kind, "object_type": obj_type, "object_label": obj_label, "count": count,
                "message": message, "frame_id": obs["frame_id"],
                "context": context, "crop": (focus or {}).get("crop", ""), "bbox": (focus or {}).get("bbox")}

    def ingest(self, obs: dict) -> tuple[list[dict], list[dict]]:
        obs = dict(obs)
        obs.setdefault("frame_id", len(self.frames) + 1)
        obs.setdefault("clock", obs["timestamp"][11:16])
        obs.setdefault("objects", [])
        if not obs.get("description"):
            obs["description"] = describe(obs["objects"], obs["location"])
        changes = self.memory.observe(obs)
        obs["context"] = frame_context(obs, self.memory, changes, self.windows)
        obs["objects"] = annotate_objects(obs, self.memory)
        by_key = {identity(o): o for o in reversed(obs["objects"])}
        loc, clock = obs["location"], obs["clock"]
        now = counts(obs["objects"])
        events = []

        for ent, _ in changes["arrivals"]:
            here = self.memory.visits(ent["label"], loc)
            o = by_key[ent["label"]]
            ent["name"] = name = label(o)
            msg = f"{cap(name)} spotted at {loc}, {clock}."
            elsewhere = [v for v in self.memory.visits(ent["label"]) if v["location"] != loc
                         and "parking" not in (self.memory.kind(loc), self.memory.kind(v["location"]))
                         and 0 < seconds(v["last"], obs["timestamp"]) <= 600]
            if len(here) > 1:
                msg += f" This is its {_ordinal(len(here))} visit today (last seen {here[-2]['last'][11:16]})."
            elif elsewhere:
                prev = max(elsewhere, key=lambda v: v["last"])
                msg += f" Earlier seen at {prev['location']}, {prev['last'][11:16]}."
            seen = doing(o)
            bits = [cap(seen) + "."] if seen else []
            if o.get("features"):
                bits.append(f"Visible detail: {o['features']}.")
            if len(here) == 1 and not elsewhere:
                bits.append("First sighting at this zone today.")
            events.append(self._event(obs, "arrival", ent["type"], name, 1, msg, " ".join(bits), o))

        for ent, visit in changes["departures"]:
            name = ent.get("name", ent["label"])
            stay = seconds(visit["first"], visit["last"])
            ctx = f"Arrived at {visit['first'][11:16]}" + (f" and stayed about {duration_text(stay)}." if stay >= 30 else ".")
            events.append(self._event(obs, "departure", ent["type"], name, 1,
                                      f"{cap(name)} left {loc}, last seen {visit['last'][11:16]}.", ctx))

        kind_of_zone = self.memory.kind(loc)
        others = [o for o in obs["objects"] if not is_distinctive(o, kind_of_zone)]
        group = counts(others)
        logged_people = False
        for kind in sorted(changes["new_types"]):
            if group.get(kind):
                members = [o for o in others if o["type"] == kind]
                name = label(members[0]) if len(members) == 1 else kind
                who = cap(name) if len(members) == 1 else count_phrase(group[kind], kind)
                logged_people |= kind == "person"
                events.append(self._event(obs, "sighting", kind, name, group[kind], f"{who} spotted at {loc}, {clock}.",
                                          (cap(phrase(members[0], False)) + "." if len(members) == 1 and doing(members[0]) else group_phrase(members))
                                          or obs.get("description", ""), members[0]))

        people = [o for o in others if o["type"] == "person"]
        activity = obs.get("activity", "")
        about_people = any(w in activity for w in ("people", "person", "pedestrian", "group", "individual", "walking", "standing",
                                                   "waiting", "gathering", "commuters", "crowding", "departing"))
        if people and activity and about_people:
            last = self.last_activity.get(loc)
            if logged_people:
                self.last_activity[loc] = (activity, obs["timestamp"])
            elif not last or (last[0] != activity and seconds(last[1], obs["timestamp"]) >= 150):
                self.last_activity[loc] = (activity, obs["timestamp"])
                events.append(self._event(obs, "activity", "person", "person", len(people), f"{cap(activity)} ({loc}), {clock}.",
                                          group_phrase(people) or obs["description"], people[0]))

        prev = changes["previous"]
        # Counts are only comparable from the same viewpoint.
        if prev and kind_of_zone == "parking" and prev["segment_id"] == obs.get("segment_id"):
            before, after = prev["counts"].get("car", 0), now.get("car", 0)
            if before and abs(after - before) >= max(8, 0.3 * before):
                verb = "rose" if after > before else "fell"
                events.append(self._event(obs, "change", "car", "car", after,
                                          f"Parked cars at {loc} {verb} from {before} to {after} between {prev['timestamp'][11:16]} and {clock}.", obs["description"]))

        alerts = self.engine.evaluate(obs, self.memory, changes)
        for a in alerts:
            a["context"] = " ".join([obs["description"], *obs["context"]["notes"][:2]])
        self.frames.append(obs)
        self.events += events
        self.alerts += alerts
        return events, alerts

    def summary(self) -> str:
        if not self.frames:
            return "No frames have been analysed yet."
        zones = len(self.memory.occupancy)
        start, end = self.frames[0]["clock"], self.frames[-1]["clock"]
        top = sorted(self.alerts, key=priority)
        tail = (f"and raised {count_phrase(len(self.alerts), 'alert')}, led by \"{top[0]['message'].rstrip('.')}\""
                if top else "and raised no alerts")
        return f"Between {start} and {end} the patrol covered {count_phrase(zones, 'zone')} {tail}."
