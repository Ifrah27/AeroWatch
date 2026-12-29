"""Prepare playable video excerpts with tracked detections and a written summary."""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta
from fractions import Fraction

import av
import cv2
import numpy as np

from aerowatch import config, detect, llm, vision, zones
from aerowatch.vocab import cap, count_phrase, counts, join, label

OUT = config.FRAMES / "video"
W, H = 1280, 720
STEP = 1.5

SUMMARY_PROMPT = """These {n} images are consecutive moments, about {gap:.0f} seconds apart, from one drone video over a campus starting at {clock}.
Zones in view: {zones}. Objects found in the first moment: {found}. Measured movement: {moving}.
Scene notes from the same moment: {notes}
Write like a security log. Describe who and what is present and any movement visible between the images. Name specific vehicles and people from the notes. Do not invent objects or intent. Never use the words drone, aerial, camera, footage, video, clip or image.
Return JSON: {{"title": "3-6 word title about the activity", "summary": "one specific sentence under 35 words", "moments": [{{"t": 0, "text": "what is happening at second t"}}]}} with 3 moments spread over the {dur:.0f} seconds."""


def _transcode(src, dst):
    """Write a browser-friendly H.264 file and return sampled frames."""
    samples, nxt = [], 0.0
    with av.open(str(src)) as inp, av.open(str(dst), "w", options={"movflags": "+faststart"}) as out:
        s = inp.streams.video[0]
        s.thread_type = "AUTO"
        o = out.add_stream("libx264", rate=Fraction(30000, 1001))
        o.width, o.height, o.pix_fmt = W, H, "yuv420p"
        o.options = {"crf": "27", "preset": "veryfast"}
        i = 0
        for fr in inp.decode(s):
            t = i * 1001 / 30000
            if t >= nxt:
                samples.append((round(t, 2), fr.to_ndarray(format="bgr24", width=1920, height=1080)))
                nxt += STEP
            small = fr.reformat(width=W, height=H, format="yuv420p")
            small.pts, small.time_base = i, Fraction(1001, 30000)
            out.mux(o.encode(small))
            i += 1
        out.mux(o.encode(None))
    return samples, i * 1001 / 30000


def _c(b):
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _detect(img):
    m = detect._model(str(config.AERIAL_WEIGHTS))
    raw = {"vis": detect._dump(m, m.predict(img, imgsz=1600, conf=0.25, agnostic_nms=True, verbose=False)[0]), "coco": []}
    k = W / img.shape[1]
    return [{"type": o["type"], "bbox": [round(v * k) for v in o["bbox"]]} for o in detect.merge(raw)]


def _seed(frames, vmap):
    """Objects from the analysed keyframe, in video coordinates."""
    seed = []
    for f in frames:
        _, x1, y1, s = vmap[f["image_path"].split("/")[-1]]
        k = W / 3840
        for o in f["objects"]:
            b = o["bbox"]
            seed.append({"type": o["type"], "label": label(o), "zone": f["location"], "frame_id": f["frame_id"],
                         "bbox": [round((b[0] * s + x1) * k), round((b[1] * s + y1) * k), round((b[2] * s + x1) * k), round((b[3] * s + y1) * k)]})
    return seed


def _match(prev, cur):
    pairs = []
    for i, p in enumerate(prev):
        size = max(p["bbox"][2] - p["bbox"][0], p["bbox"][3] - p["bbox"][1], 12)
        for j, q in enumerate(cur):
            if (p["type"] == "person") != (q["type"] == "person"):
                continue
            d = math.dist(_c(p["bbox"]), _c(q["bbox"])) / size
            if d < (3.0 if p["type"] == "person" else 2.2):
                pairs.append((d, i, j))
    used_i, used_j, res = set(), set(), {}
    for _, i, j in sorted(pairs):
        if i not in used_i and j not in used_j:
            used_i.add(i); used_j.add(j); res[i] = j
    return res


def _shift(a, b):
    """Global camera drift between two samples, in video pixels."""
    g = [np.float32(cv2.cvtColor(cv2.resize(x, (640, 360)), cv2.COLOR_BGR2GRAY)) for x in (a, b)]
    (dx, dy), _ = cv2.phaseCorrelate(*g)
    return dx * 2, dy * 2


def _same(a, ba, b, bb) -> bool:
    def cut(img, box):
        x1, y1, x2, y2 = [max(0, int(v * 1.5)) for v in box]
        c = img[y1:y2, x1:x2]
        return cv2.resize(c, (24, 24)).astype(float) if c.size else None
    p, q = cut(a, ba), cut(b, bb)
    return p is not None and q is not None and np.abs(p - q).mean() < 22


def detections(src, samples):
    path = config.CACHE / f"vid_{src.stem}.json"
    if path.exists():
        return json.loads(path.read_text())
    found = [_detect(img) for _, img in samples[1:]]
    path.write_text(json.dumps(found))
    return found


def _track(seed, samples, found):
    tracks = [{**{k: v for k, v in o.items() if k != "bbox"}, "id": i + 1, "path": [[0, *o["bbox"]]]} for i, o in enumerate(seed)]
    live = {t["id"]: {"type": t["type"], "bbox": t["path"][0][1:]} for t in tracks}
    drift = {}
    acc = np.zeros(2)
    for (_, a), (t, b), cur in zip(samples, samples[1:], found):
        d = np.array(_shift(a, b))
        acc += d
        drift[t] = acc.copy()
        ids = list(live)
        prev = [{"type": live[i]["type"], "bbox": [v + d[n % 2] for n, v in enumerate(live[i]["bbox"])]} for i in ids]
        m = _match(prev, cur)
        nxt = {}
        for n, i in enumerate(ids):
            if n in m:
                box = cur[m[n]]["bbox"]
                tracks[i - 1]["path"].append([t, *box])
                nxt[i] = {"type": live[i]["type"], "bbox": box, "miss": 0}
            elif live[i]["type"] not in ("car", "person") and _same(samples[0][1], tracks[i - 1]["path"][0][1:], b, prev[n]["bbox"]):
                box = [round(float(v)) for v in prev[n]["bbox"]]  # large vehicles the aerial model misses
                tracks[i - 1]["path"].append([t, *box])
                nxt[i] = {"type": live[i]["type"], "bbox": box, "miss": 0}
            elif live[i].get("miss", 0) < 1:
                nxt[i] = {**live[i], "bbox": prev[n]["bbox"], "miss": 1}
        live = nxt
    for tr in tracks:
        (ta, *a), (tb, *b) = tr["path"][0], tr["path"][-1]
        size = max(a[2] - a[0], a[3] - a[1], 10)
        moved = np.linalg.norm(np.subtract(_c(b), _c(a)) - drift.get(tb, np.zeros(2)))
        tr["moving"] = bool(tb - ta >= 3 and moved > max(size * (1.5 if tr["type"] == "person" else 1.2), 14))
        if tr["moving"] and tr["type"] != "person" and len(tr["path"]) > 3:
            # A parked car whose box hopped to a neighbour still fills its original spot.
            last = next(img for t, img in samples if t == tb)
            d = drift[tb]
            steps = sum(math.dist(_c(p[1:]), _c(q[1:])) for p, q in zip(tr["path"], tr["path"][1:]))
            straight = math.dist(_c(a), _c(b)) / max(steps, 1)
            tr["moving"] = bool(straight > 0.7 and not _same(samples[0][1], a, last, [v + d[i % 2] for i, v in enumerate(a)]))
    return tracks


def narrate(v: dict, frames: list[dict]) -> None:
    """Title and summary grounded in measured movement."""
    from collections import Counter

    movers = [t for t in v["tracks"] if t["moving"]]
    cars = [t for t in movers if t["type"] != "person"]
    walkers = Counter(t["zone"] for t in movers if t["type"] == "person")
    still = [t for t in v["tracks"] if not t["moving"] and t["type"] not in ("car", "person")]
    parked = sum(1 for t in v["tracks"] if not t["moving"] and t["type"] != "person")
    cars.sort(key=lambda t: t["type"] == "car")
    parts = [f"a {t['label']} is driving at the {t['zone']}" for t in cars[:2]]
    parts += [f"{'one person walks' if n == 1 else f'{n} people walk'} through the {z}" for z, n in walkers.most_common(2)]
    if cars:
        v["title"] = f"{cap(cars[0]['label'])} on the move"
    elif walkers:
        z, n = walkers.most_common(1)[0]
        v["title"] = f"{'Person' if n == 1 else 'People'} walking at the {z}"
    else:
        v["title"] = f"Quiet at the {frames[0]['location']}"
    rest = f"{count_phrase(parked, 'vehicle')} {'stays' if parked == 1 else 'stay'} parked"
    if still:
        rest += f", including the {join(list(dict.fromkeys(t['label'] for t in sorted(still, key=lambda t: t['type'] not in ('bus', 'truck'))))[:2])}"
    v["summary"] = cap(join(parts)) + (f", while {rest}." if parked else ".") if parts else f"Nothing moves in view and {rest}."
    for m in v["moments"]:
        m["text"] = cap(re.sub(r"^(At|By) \d\d:\d\d(:\d\d)?,?\s*", "", m["text"]).replace("—", ", "))


def build(patrol: dict, log=print) -> list[dict]:
    OUT.mkdir(parents=True, exist_ok=True)
    obs = json.loads(config.OBSERVATIONS_PATH.read_text(encoding="utf-8"))["observations"]
    vmap = json.loads((config.CACHE / "views.json").read_text())
    index_path = config.DATA / "videos.json"
    done = {v["id"]: v for v in json.loads(index_path.read_text(encoding="utf-8"))} if index_path.exists() else {}
    flights = {f["id"]: f for f in patrol["flights"]}
    for src in sorted(config.SOURCE.glob("f*_*.mp4")):
        if ".part" in src.name or src.stem in done:
            continue
        fid, n = src.stem.split("_")
        flight = flights[fid]
        frames = [f for f in obs if f["overview_path"].endswith(f"/{src.stem}_wide.jpg")]
        dst = OUT / f"{src.stem}.mp4"
        samples, dur = _transcode(src, dst)
        cv2.imwrite(str(OUT / f"{src.stem}.jpg"), cv2.resize(samples[0][1], (W, H), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 80])
        tracks = _track(_seed(frames, vmap), samples, detections(src, samples))

        ref = zones.features(cv2.imread(str(config.SOURCE / flight["reference"])))
        Hm = zones.homography(ref, zones.features(samples[0][1]))
        outlines = {z: [[round(float(x) * W), round(float(y) * H)] for x, y in zones.warp(p, Hm)]
                    for z, p in flight["zones"].items()} if Hm is not None else {}

        when = datetime.fromisoformat(flight["clip_start"]) + timedelta(seconds=flight["frames"][int(n)]["offset_sec"])
        found = join([count_phrase(c, k) for k, c in counts(tracks).most_common()]) or "nothing"
        movers = [t for t in tracks if t["moving"]]
        moving = join([f"{t['label']} in the {t['zone']}" for t in movers[:6]]) or "none"
        picks = [samples[i][1] for i in (0, len(samples) // 3, 2 * len(samples) // 3, len(samples) - 1)]
        reply = llm.ask_json(SUMMARY_PROMPT.format(n=4, gap=dur / 3, clock=when.strftime("%H:%M"), zones=", ".join(f["location"] for f in frames),
                                                   found=found, moving=moving, dur=dur, notes=" ".join(f"{f['location']}: {f['description']}" for f in frames)),
                             image=[vision._jpeg(cv2.resize(p, (1024, 576), interpolation=cv2.INTER_AREA), 85) for p in picks], cache=True) or {}
        done[src.stem] = {
            "id": src.stem, "segment": fid, "clip": flight["clip"], "timestamp": when.isoformat(timespec="seconds"),
            "clock": when.strftime("%H:%M"), "duration": round(dur, 1), "src": f"video/{src.stem}.mp4", "poster": f"video/{src.stem}.jpg",
            "title": reply.get("title") or f"Flight over {frames[0]['location']}",
            "summary": reply.get("summary") or f"{found.capitalize()} seen across {len(frames)} zones.",
            "moments": [m for m in reply.get("moments", []) if isinstance(m, dict) and m.get("text")][:4],
            "altitude": frames[0]["altitude_m"], "battery": frames[0]["battery_pct"],
            "frames": [f["frame_id"] for f in frames], "zones": [f["location"] for f in frames],
            "outlines": outlines, "tracks": tracks,
        }
        narrate(done[src.stem], frames)
        log(f"{src.stem}: {len(tracks)} tracks, {len(movers)} moving. {done[src.stem]['summary']}")
        index_path.write_text(json.dumps(sorted(done.values(), key=lambda v: v["timestamp"])), encoding="utf-8")
    return list(done.values())
