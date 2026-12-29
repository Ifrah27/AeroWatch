"""Turn raw 4K keyframes into per-zone observations with telemetry."""
from __future__ import annotations

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import cv2
import numpy as np

from aerowatch import config, detect, llm, track, vision, zones
from aerowatch.vocab import COLORS, DISTINCT_TYPES, describe

VIEW_W = 1120
ASPECT = 3840 / 2160


def _rel(path) -> str:
    return path.relative_to(config.ROOT).as_posix()


def _needs_check(members: list[dict]) -> bool:
    return any(o["type"] not in ("car", "person") or o.get("disputed") for o in members)


def _apply(members: list[dict], verdict: dict | None) -> None:
    if verdict is None:
        votes = Counter(o["type"] for o in members if o["source"] == "aerial")
        kind = votes.most_common(1)[0][0] if votes else "none"
        color = Counter(o["color"] for o in members).most_common(1)[0][0]
        detail = ""
    else:
        kind = verdict["type"]
        color = verdict.get("color") if verdict.get("color") in COLORS else members[0]["color"]
        detail = str(verdict.get("detail", "")).lower().strip()
        for c in COLORS + ["grey", "silver", "dark", "light"]:
            detail = " ".join(w for w in detail.split() if w != c)
        if kind not in DISTINCT_TYPES or len(detail.split()) > 3:
            detail = ""
    for o in members:
        o["type"], o["color"] = kind, color
        if detail and detail != kind:
            o["model"] = detail
        if verdict:
            o["verified"] = True


def _read_flight(flight: dict, log) -> list[dict]:
    ref_img = cv2.imread(str(config.SOURCE / flight["reference"]))
    if ref_img is None:
        raise FileNotFoundError(f"Missing {flight['reference']}. Run scripts/fetch_data.py first.")
    ref = zones.features(ref_img)
    shots = []
    for fr in flight["frames"]:
        path = config.SOURCE / fr["file"]
        img = cv2.imread(str(path))
        H = np.eye(3) if fr["file"] == flight["reference"] else zones.homography(ref, zones.features(img))
        if H is None:
            log(f"skip {fr['file']}: could not align to reference")
            continue
        polys = {k: zones.warp(v, H) for k, v in flight["zones"].items()}
        polys = {k: p for k, p in polys.items() if zones.visible_share(p) >= 0.6}
        h, w = img.shape[:2]
        inv = np.linalg.inv(H)
        kept = []
        for o in detect.detect(path, img):
            x1, y1, x2, y2 = o["bbox"]
            c = ((x1 + x2) / 2 / w, (y1 + y2) / 2 / h)
            zone = zones.zone_of(c, polys)
            if zone:
                rx, ry = zones.warp([c], inv)[0]
                o.update(zone=zone, ref=(float(rx) * ASPECT, float(ry)), size=max(x2 - x1, y2 - y1) / h, path=path)
                kept.append(o)
        shots.append({"path": path, "offset": fr["offset_sec"], "polys": polys, "objects": kept})
        log(f"{flight['id']} {fr['file']}: {len(kept)} objects in zones")
    return shots


def _canonical_details(tracks: list[list[dict]]) -> None:
    """Give one vehicle type and colour a single wording so visits can be matched."""
    # Rare equipment is described inconsistently; trust the majority colour for each kind.
    shades: dict[str, Counter] = {}
    for m in tracks:
        if m[0]["type"] == "machinery" and m[0].get("model"):
            shades.setdefault(m[0]["model"], Counter())[m[0]["color"]] += 1
    for m in tracks:
        if m[0]["type"] == "machinery" and m[0].get("model") in shades:
            for x in m:
                x["color"] = shades[x["model"]].most_common(1)[0][0]
    votes: dict[tuple, Counter] = {}
    for m in tracks:
        o = m[0]
        if o["type"] in DISTINCT_TYPES:
            votes.setdefault((o["type"], o["color"]), Counter())[o.get("model", "")] += len(m)
    for m in tracks:
        o = m[0]
        if (o["type"], o["color"]) in votes:
            best = votes[(o["type"], o["color"])].most_common(1)[0][0]
            for x in m:
                x.pop("model", None)
                if best:
                    x["model"] = best


def build_observations(patrol: dict, use_vlm: bool = True, log=print) -> dict:
    use_vlm = use_vlm and bool(llm.providers())
    config.FRAMES.mkdir(parents=True, exist_ok=True)
    for old in config.FRAMES.glob("*.jpg"):
        old.unlink()

    flights, all_tracks, to_check = [], [], []
    for flight in patrol["flights"]:
        shots = _read_flight(flight, log)
        tracks = track.link([s["objects"] for s in shots])
        flights.append((flight, shots))
        for members in tracks.values():
            if members[0]["type"] == "person":
                continue
            all_tracks.append(members)
            if _needs_check(members):
                to_check.append(members)
            else:
                _apply(members, None)

    stats = {"checked": 0, "relabelled": 0, "rejected": 0, "examples": []}
    verdicts: list = [None] * len(to_check)
    if use_vlm and to_check:
        log(f"verifying {len(to_check)} ambiguous tracks")
        reps = [max(m, key=lambda o: (o["type"] != "car", o["confidence"])) for m in to_check]
        tiles, images = [], {}
        for o in reps:
            if o["path"] not in images:
                images[o["path"]] = cv2.imread(str(o["path"]))
            tiles.append(vision.crop(images[o["path"]], o["bbox"]))
        images.clear()
        cv2.imwrite(str(config.FRAMES / "verify_sheet.jpg"), vision.contact_sheet(tiles[:12]))
        verdicts = vision.verify(tiles)
        for o, v in zip(reps, verdicts):
            if not v:
                continue
            stats["checked"] += 1
            stats["rejected"] += v["type"] == "none"
            stats["relabelled"] += v["type"] not in ("none", o["type"])
            if len(stats["examples"]) < 12:
                stats["examples"].append({"before": o["type"], "after": v["type"], "detail": v.get("detail", ""),
                                          "color": v.get("color", "")})
    for members, v in zip(to_check, verdicts):
        _apply(members, v)
    _canonical_details(all_tracks)

    observations, jobs = [], []
    for flight, shots in flights:
        t0 = datetime.fromisoformat(flight["clip_start"])
        for n, shot in enumerate(shots):
            img = cv2.imread(str(shot["path"]))
            h, w = img.shape[:2]
            overview = config.FRAMES / f"{flight['id']}_{n}_wide.jpg"
            cv2.imwrite(str(overview), cv2.resize(img, (1280, 720), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 80])
            when = t0 + timedelta(seconds=shot["offset"])
            for k, (zone, poly) in enumerate(shot["polys"].items()):
                x1, y1, x2, y2 = zones.view_box(poly, w, h)
                scale = VIEW_W / (x2 - x1)
                view = cv2.resize(img[y1:y2, x1:x2], (VIEW_W, round((y2 - y1) * scale)), interpolation=cv2.INTER_AREA)
                path = config.FRAMES / f"{flight['id']}_{n}_{zone.replace(' ', '-')}.jpg"
                cv2.imwrite(str(path), view, [cv2.IMWRITE_JPEG_QUALITY, 82])
                objs = []
                ignored = patrol["zones"][zone].get("ignore", [])
                for o in shot["objects"]:
                    if o["zone"] != zone or o["type"] == "none" or o["type"] in ignored:
                        continue
                    b = o["bbox"]
                    item = {key: o[key] for key in ("type", "color", "confidence", "track_id", "motion", "model", "verified") if key in o}
                    item["bbox"] = [round((b[0] - x1) * scale), round((b[1] - y1) * scale),
                                    round((b[2] - x1) * scale), round((b[3] - y1) * scale)]
                    objs.append(item)
                meta = patrol["zones"][zone]
                ts = when + timedelta(seconds=k * 5)  # the camera dwells on each zone in turn
                obs = {
                    "segment_id": flight["id"], "clip": flight["clip"], "image_path": _rel(path),
                    "overview_path": _rel(overview), "timestamp": ts.isoformat(timespec="seconds"),
                    "clock": ts.strftime("%H:%M"), "location": zone, "drone_id": patrol["drone_id"],
                    "altitude_m": round(flight["altitude_m"] + 0.6 * np.sin(n + k), 1),
                    "battery_pct": round(max(25, 96 - shot["offset"] / 12), 0),
                    "x": meta["x"], "y": meta["y"], "objects": objs,
                    "description": describe(objs, zone), "activity": "",
                    "outline": [[round((px * w - x1) * scale), round((py * h - y1) * scale)] for px, py in poly],
                }
                observations.append(obs)
                jobs.append((path, meta["description"]))

    if use_vlm:
        # Describe the busiest view of each zone per flight to stay inside free-tier limits.
        best: dict[tuple, int] = {}
        for i, o in enumerate(observations):
            key = (o["segment_id"], o["location"])
            score = lambda j: sum(3 if x["type"] != "car" else 0.1 for x in observations[j]["objects"])
            if key not in best or score(i) > score(best[key]):
                best[key] = i
        log(f"describing {len(best)} scenes")

        def run(i):
            o = observations[i]
            return i, vision.describe_scene(vision.focus(cv2.imread(str(jobs[i][0])), o["outline"]), o["location"], jobs[i][1], o["clock"], o["objects"])

        with ThreadPoolExecutor(3) as ex:
            for i, scene in ex.map(run, best.values()):
                if scene:
                    observations[i].update(scene)

    observations.sort(key=lambda o: o["timestamp"])
    for i, o in enumerate(observations, 1):
        o["frame_id"] = i
    result = {"verification": stats, "observations": observations}
    config.OBSERVATIONS_PATH.write_text(json.dumps(result), encoding="utf-8")
    return result
