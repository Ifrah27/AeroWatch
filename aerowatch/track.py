"""Link objects across sparsely sampled frames of one flight."""
from __future__ import annotations

import math


def _family(kind: str) -> str:
    return "person" if kind == "person" else "vehicle"


def link(frames: list[list[dict]], radius: float = 0.8) -> dict[int, list[dict]]:
    """Assign track ids using positions in shared reference coordinates.

    Each object needs `ref` (x, y) and `size` in the same units. Frames are about a
    minute apart, so a link means the object stayed in place.
    """
    tracks: dict[int, list[dict]] = {}
    last: dict[int, dict] = {}
    for objects in frames:
        pairs = []
        for i, o in enumerate(objects):
            for tid, prev in last.items():
                if _family(prev["type"]) != _family(o["type"]):
                    continue
                d = math.dist(o["ref"], prev["ref"]) / max(o["size"], prev["size"], 1e-6)
                if d <= radius:
                    pairs.append((d, i, tid))
        used_o, used_t = set(), set()
        for _, i, tid in sorted(pairs):
            if i in used_o or tid in used_t:
                continue
            used_o.add(i)
            used_t.add(tid)
            objects[i]["track_id"] = tid
        for i, o in enumerate(objects):
            if i not in used_o:
                o["track_id"] = len(tracks) + 1
                tracks[o["track_id"]] = []
            tracks[o["track_id"]].append(o)
            last[o["track_id"]] = o
    for members in tracks.values():
        if len(members) > 1:
            for o in members:
                o["motion"] = "stationary" if o["type"] == "person" else "parked"
    return tracks
