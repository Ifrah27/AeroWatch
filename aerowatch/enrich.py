"""Second perception pass: detailed attributes per object and a written analysis per frame."""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from aerowatch import config, llm, vision, zones
from aerowatch.vocab import COLORS, DISTINCT_TYPES, count_phrase, counts, identity, join, label

CROPS = config.FRAMES / "crops"
TILE, COLS, PER_SHEET = 224, 5, 20
BODIES = ["sedan", "SUV", "hatchback", "wagon", "minivan", "coupe"]
MAKES = {"Ford", "Chevrolet", "Toyota", "Honda", "GMC", "Dodge", "Jeep", "Nissan", "Hyundai", "Kia", "Subaru",
         "Chrysler", "Buick", "Cadillac", "Volkswagen", "Mercedes-Benz", "BMW", "Mazda", "Ram", "Lexus", "Acura",
         "Lincoln", "Infiniti", "Audi", "Volvo", "Mitsubishi", "Pontiac", "Saturn", "Mercury", "MCI", "Prevost"}

VEHICLE_PROMPT = """This sheet has {n} numbered crops from drone footage. Describe only the vehicle inside the thin yellow box of each crop. The detector's class for each crop is: {hints}.
color: main body colour, one of {colors}, silver.
body: for cars one of sedan, SUV, hatchback, wagon, minivan, coupe. For other classes a 1-3 word subtype such as "crew cab pickup", "cargo van", "coach bus", "boom lift".
make: the most likely manufacturer and model judged from body shape, grille and lights (for example "Ford F-150", "Jeep Wrangler", "Toyota Camry"). Give your best estimate whenever the vehicle is clear enough to have a recognisable shape; use "" for small, blurry or occluded crops and for machinery.
features: up to 5 words of visible detail such as "sunroof and roof rails" or "open bed with cargo", or "".
Return JSON: {{"items": [{{"id": 1, "color": "", "body": "", "make": "", "features": ""}}]}}"""

PERSON_PROMPT = """This sheet has {n} numbered crops from drone footage. Describe only the person inside the thin yellow box of each crop.
wearing: a short phrase completing "person in ...", such as "a red jacket", "dark clothing", "a white top and jeans". Use "" if unclear.
carrying: a visible carried item such as "a backpack" or "a bag", otherwise "".
pose: one of walking, standing, sitting.
Do not guess age, gender, ethnicity or identity.
Return JSON: {{"items": [{{"id": 1, "wearing": "", "carrying": "", "pose": ""}}]}}"""

SCENE_PROMPT = """You are a security analyst reviewing {n} drone images of the {location} ({about}) on a campus that closes at 17:00.
The images are in time order. Only the bright region is the zone; ignore the darkened surroundings.
Detector findings for each image:
{facts}

For every image write:
description: 2-3 specific sentences (35-60 words) on what is happening. Say who and what is there, where exactly they are relative to visible landmarks (doors, curb, shelter, footpath, parked rows), what people appear to be doing, and how this compares with the previous image. Use the detector's counts and names. Do not invent people, vehicles, makes or intent. Start with the subject and never mention the drone, camera or image.
activity: 3-7 lowercase words naming the main activity.
highlights: up to 3 short observations (under 12 words each) a guard would note.
assessment: one sentence on whether anything here deserves a guard's attention and why, or why it looks routine.
subjects: for each numbered subject listed, "action" (2-5 words, e.g. "walking towards the shelter", "waiting at the curb", "talking in a group") and "place" (2-6 words starting with a preposition, e.g. "beside the front doors").
Avoid the words smoke, flames, injured, collapsed and fighting unless clearly visible.
Return JSON: {{"frames": [{{"id": 1, "description": "", "activity": "", "highlights": [], "assessment": "", "subjects": [{{"n": 1, "action": "", "place": ""}}]}}]}}"""


def _clean(v, words=8) -> str:
    s = " ".join(str(v or "").replace('"', "").split()).strip(" .,;")
    return "" if s.lower() in ("none", "unknown", "n/a", "unclear") or len(s.split()) > words else s


def _sheet(tiles):
    tiles = [t.copy() for t in tiles]
    for i, t in enumerate(tiles):
        cv2.rectangle(t, (0, 0), (40, 26), (0, 0, 0), -1)
        cv2.putText(t, str(i + 1), (4, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.rectangle(t, (0, 0), (TILE - 1, TILE - 1), (0, 0, 0), 2)
    tiles += [np.zeros_like(tiles[0])] * (-len(tiles) % COLS)
    return np.vstack([np.hstack(tiles[i:i + COLS]) for i in range(0, len(tiles), COLS)])


def _items(reply, key="items", id_key="id") -> dict:
    rows = reply if isinstance(reply, list) else (reply or {}).get(key, []) if isinstance(reply, dict) else []
    out = {}
    for r in rows or []:
        try:
            out[int(r.get(id_key))] = r
        except (TypeError, ValueError, AttributeError):
            pass
    return out


def _tile(img, box, pad, mark=True, size=TILE):
    x1, y1, x2, y2 = [int(v) for v in box]
    h, w = img.shape[:2]
    side = min(int(max(x2 - x1, y2 - y1, 24) * (1 + pad)), h, w)
    a = int(np.clip((x1 + x2) // 2 - side // 2, 0, w - side))
    b = int(np.clip((y1 + y2) // 2 - side // 2, 0, h - side))
    t = cv2.resize(img[b:b + side, a:a + side], (size, size), interpolation=cv2.INTER_CUBIC)
    if mark:
        s = size / side
        cv2.rectangle(t, (int((x1 - a) * s), int((y1 - b) * s)), (int((x2 - a) * s), int((y2 - b) * s)), (0, 255, 255), 1)
    return t


def views(patrol: dict) -> dict:
    """Map each stored zone view back to its 4K source and crop window."""
    out = {}
    for flight in patrol["flights"]:
        ref = zones.features(cv2.imread(str(config.SOURCE / flight["reference"])))
        n = 0
        for fr in flight["frames"]:
            path = config.SOURCE / fr["file"]
            img = cv2.imread(str(path))
            H = np.eye(3) if fr["file"] == flight["reference"] else zones.homography(ref, zones.features(img))
            if H is None:
                continue
            h, w = img.shape[:2]
            for zone, poly in flight["zones"].items():
                p = zones.warp(poly, H)
                if zones.visible_share(p) >= 0.6:
                    x1, y1, x2, _ = zones.view_box(p, w, h)
                    out[f"{flight['id']}_{n}_{zone.replace(' ', '-')}.jpg"] = (path.name, x1, y1, (x2 - x1) / 1120)
            n += 1
    return out


def _centre(o):
    b = o["bbox"]
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _geometry(frame):
    """Facts that follow from positions alone: grouping and nearby vehicles."""
    objs = frame["objects"]
    people = [o for o in objs if o["type"] == "person"]
    vehicles = [o for o in objs if o["type"] != "person"]
    for p in people:
        size = max(p["bbox"][3] - p["bbox"][1], 14)
        near = sum(1 for q in people if q is not p and math.dist(_centre(p), _centre(q)) < size * 3)
        p["group"] = near + 1
        close = [(math.dist(_centre(p), _centre(v)) - (v["bbox"][2] - v["bbox"][0]) / 2, i) for i, v in enumerate(vehicles)]
        if close and min(close)[0] < size * 2.5:
            p["near"] = label(vehicles[min(close)[1]])


def subjects_of(frame, limit=6):
    """The objects worth describing one by one in this frame."""
    objs = frame["objects"]
    rank = lambda o: (0 if o["type"] in ("bus", "truck") else 1 if o["type"] == "person" else 2 if o["type"] in DISTINCT_TYPES else 3,
                      -o.get("group", 0), -o["confidence"])
    chosen = sorted(objs, key=rank)
    if frame["location"] == "main parking" or len(objs) > limit:
        chosen = [o for o in chosen if o["type"] != "car"]
    return chosen[:limit]


def _describe_tracks(reps, kind, log):
    batches = [reps[i:i + PER_SHEET] for i in range(0, len(reps), PER_SHEET)]

    def run(batch):
        if kind == "person":
            prompt = PERSON_PROMPT.format(n=len(batch))
        else:
            prompt = VEHICLE_PROMPT.format(n=len(batch), colors=", ".join(COLORS),
                                           hints=", ".join(f"{i + 1}={r['obj']['type']}" for i, r in enumerate(batch)))
        return _items(llm.ask_json(prompt, image=vision._jpeg(_sheet([r["tile"] for r in batch])),
                                   max_tokens=4000, cache=True, prefer="gemini"))

    done = 0
    with ThreadPoolExecutor(2) as ex:
        for batch, res in zip(batches, ex.map(run, batches)):
            for i, r in enumerate(batch):
                r["attrs"] = res.get(i + 1, {})
                done += bool(r["attrs"])
            log(f"{kind} attributes: {done}/{len(reps)}")


def _make(v) -> str:
    s = _clean(v, 3)
    return s if s.split(" ")[0] in MAKES else ""


def _apply_attrs(members, r):
    a, kind = r.get("attrs", {}), members[0]["type"]
    extra = {"crop": r["crop"]}
    if kind == "person":
        wearing = _clean(a.get("wearing"), 7).lower()
        wearing = re.sub(r"^(wearing|in)\s+", "", wearing)
        if wearing:
            extra["wearing"] = wearing
        if _clean(a.get("carrying"), 4) and r["box"][3] - r["box"][1] >= 45:  # too small to trust otherwise
            extra["carrying"] = _clean(a.get("carrying"), 4).lower()
        if a.get("pose") in ("walking", "standing", "sitting"):
            extra["pose"] = a["pose"]
    else:
        body = _clean(a.get("body"), 3)
        if kind == "car":
            body = next((b for b in BODIES if b.lower() in body.lower()), "")
            if a.get("color") in COLORS + ["silver"]:
                extra["color"] = a["color"]
        else:
            body = body.lower()
        if body and body != kind:
            extra["body"] = body
        b = r["box"]
        if _make(a.get("make")) and kind != "machinery" and max(b[2] - b[0], b[3] - b[1]) >= 110:
            extra["make"] = _make(a.get("make"))
        if _clean(a.get("features"), 7):
            extra["features"] = _clean(a.get("features"), 7).lower()
    for o in members:
        o.update(extra)


def _scene_batch(batch, about):
    facts, images, subs = [], [], []
    for i, f in enumerate(batch, 1):
        img = vision.focus(cv2.imread(str(config.ROOT / f["image_path"])), f["outline"])
        images.append(vision._jpeg(cv2.resize(img, (960, 600), interpolation=cv2.INTER_AREA), 85))
        c = counts(f["objects"])
        line = f"Image {i} at {f['clock']}: " + (join([count_phrase(n, k) for k, n in c.most_common()]) or "no people or vehicles")
        cars = Counter(label(o) for o in f["objects"] if o["type"] == "car")
        if cars:
            line += ". Cars include " + ", ".join(n for n, _ in cars.most_common(3))
        chosen = subjects_of(f)
        subs.append(chosen)
        for n, o in enumerate(chosen, 1):
            x, y = _centre(o)
            state = o.get("motion", "")
            line += f"\n  subject {n}: {label(o)}, at x={x / 11.2:.0f}% y={y / 7:.0f}% of the image" + (f", {state}" if state else "")
        facts.append(line)
    prompt = SCENE_PROMPT.format(n=len(batch), location=batch[0]["location"], about=about, facts="\n".join(facts))
    res = _items(llm.ask_json(prompt, image=images, max_tokens=4000, cache=True), "frames")
    for i, (f, chosen) in enumerate(zip(batch, subs), 1):
        r = res.get(i)
        if not r or not r.get("description"):
            continue
        f["description"] = " ".join(str(r["description"]).split())
        f["activity"] = _clean(r.get("activity"), 10).lower() or f.get("activity", "")
        f["highlights"] = [h for h in (_clean(x, 20) for x in (r.get("highlights") or [])[:3]) if h]
        f["assessment"] = " ".join(str(r.get("assessment") or "").split())
        for n, s in _items(r, "subjects", "n").items():
            if 1 <= n <= len(chosen):
                for k in ("action", "place"):
                    if _clean(s.get(k), 9):
                        chosen[n - 1][k] = _clean(s.get(k), 9).lower()
        for o in chosen:
            tidy_subject(o)
        f["description"], f["assessment"] = tidy(f["description"], chosen), tidy(f["assessment"], chosen)
        f["highlights"] = [tidy(h, chosen) for h in f["highlights"]]
        f["activity"] = tidy(f["activity"], chosen).lower().replace("routine monitoring of empty zone", "area empty")
    return len(res)


NUM = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}
PREP = r"\s(?:at|by|beside|near|on|in|along|across|next to|adjacent to|outside|inside|around|between|among|towards?|through|close to)\s"


def tidy(text: str, chosen: list[dict]) -> str:
    """Replace prompt artefacts such as 'subject 3' or 'the previous frame' with plain wording."""
    def who(n, rest=""):
        o = chosen[n - 1] if 1 <= n <= len(chosen) else {"type": "person"}
        if o["type"] != "person":
            return f"the {label(o)}"
        return "a person" if re.match(r"(,|\s(in|wearing)\b)", rest) or not o.get("wearing") else f"a {label(o)}"

    def many(m):
        ns = [int(x) for x in re.findall(r"\d", m.group(0))]
        k = ns[-1] - ns[0] + 1 if "through" in m.group(0) or " to " in m.group(0) else len(ns)
        return f"{NUM.get(k, k)} people"

    text = re.sub(r"subjects? \d(?:,? (?:and|through|to) (?:subjects? )?\d|, \d)+", many, text, flags=re.I)
    text = re.sub(r"subject \d, (an? [^,]+),", r"\1", text, flags=re.I)
    text = re.sub(r"(?:the )?subject (\d)", lambda m: who(int(m.group(1)), text[m.end():m.end() + 12]), text, flags=re.I)
    text = re.sub(r"\s*at x=\d+% y=\d+%", "", text)
    for a, b in [(r"\bThe detector records no", "There are no"), (r"the detector's view", "view"), (r"the detector", "the patrol"),
                 (r"\b(previous|prior|earlier|last|initial|first|empty|consecutive) (?:images|frames|views)\b", r"\1 checks"),
                 (r"\b(previous|prior|earlier|last|initial|first|empty|consecutive) (?:image|frame)\b", r"\1 check"),
                 (r"\b[Tt]his (?:frame|image|sequence)", "this area"), (r"throughout the sequence", "in place"),
                 (r"into the frame", "here"), (r"\b[Tt]he subject\b", "the person"), (r"\b[Ss]ubject\b", "person"),
                 (r"\bsubjects\b", "people"), (r"\bunauthori[sz]ed lingering", "people lingering"),
                 (r"\b(?:images?|frames?)\b", "view")]:
        text = re.sub(a, b, text)
    return re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text)


def tidy_subject(o: dict) -> None:
    act = re.sub(r"\b(parked|standing|waiting|sitting) (stationary|still|in place)\b", r"\1", o.get("action", ""))
    if o.get("place") and act:
        act = re.split(PREP, act)[0]
    if act:
        o["action"] = act


def enrich(patrol: dict, log=print) -> dict:
    base = config.CACHE / "observations_base.json"
    data = json.loads(config.OBSERVATIONS_PATH.read_text(encoding="utf-8"))
    if data.get("enriched"):
        data = json.loads(base.read_text(encoding="utf-8"))
    else:
        config.CACHE.mkdir(exist_ok=True)
        base.write_text(json.dumps(data), encoding="utf-8")
    frames = data["observations"]

    vcache = config.CACHE / "views.json"
    if vcache.exists():
        vmap = json.loads(vcache.read_text())
    else:
        log("mapping views to source frames")
        vmap = views(patrol)
        vcache.write_text(json.dumps(vmap))

    tracks = defaultdict(list)
    for f in frames:
        for o in f["objects"]:
            tracks[(f["segment_id"], o["track_id"])].append((f, o))

    CROPS.mkdir(parents=True, exist_ok=True)
    reps, by_src = [], defaultdict(list)
    for (seg, tid), members in tracks.items():
        f, o = max(members, key=lambda m: m[1]["confidence"])
        src, x1, y1, s = vmap[f["image_path"].split("/")[-1]]
        b = o["bbox"]
        by_src[src].append({"obj": o, "members": [m[1] for m in members], "loc": f["location"],
                            "box": [b[0] * s + x1, b[1] * s + y1, b[2] * s + x1, b[3] * s + y1],
                            "crop": f"crops/{seg}_{tid}.jpg"})
    for src, rs in by_src.items():
        img = cv2.imread(str(config.SOURCE / src))
        for r in rs:
            pad = 1.2 if r["obj"]["type"] == "person" else 0.3
            r["tile"] = _tile(img, r["box"], pad)
            cv2.imwrite(str(config.FRAMES / r["crop"]), _tile(img, r["box"], pad, False, 160), [cv2.IMWRITE_JPEG_QUALITY, 82])
            reps.append(r)

    people = [r for r in reps if r["obj"]["type"] == "person"]
    vehicles = sorted((r for r in reps if r["obj"]["type"] != "person"), key=lambda r: r["obj"]["type"] == "car")
    _describe_tracks(vehicles, "vehicle", log)
    _describe_tracks(people, "person", log)
    for r in reps:
        _apply_attrs(r["members"], r)

    # One display name per followed vehicle, so its history reads consistently.
    named = defaultdict(list)
    for f in frames:
        for o in f["objects"]:
            if o["type"] in DISTINCT_TYPES:
                named[identity(o)].append(o)
    for key, members in named.items():
        makes = Counter(o["make"] for o in members if o.get("make"))
        name = f"{members[0]['color']} {makes.most_common(1)[0][0]}" if makes else key
        if makes and members[0]["type"] == "bus":
            name += " bus"
        for o in members:
            o["name"] = name
            if makes:
                o["make"] = makes.most_common(1)[0][0]

    groups = defaultdict(list)
    for f in frames:
        _geometry(f)
        groups[(f["segment_id"], f["location"])].append(f)
    jobs = [(g[i:i + 3], patrol["zones"][k[1]]["description"]) for k, g in groups.items() for i in range(0, len(g), 3)]
    with ThreadPoolExecutor(2) as ex:
        for n, got in enumerate(ex.map(lambda j: _scene_batch(*j), jobs), 1):
            log(f"scenes {n}/{len(jobs)}: {got}")

    data["enriched"] = {"tracks": len(reps), "described": sum(bool(r.get("attrs")) for r in reps),
                        "scenes": sum("assessment" in f for f in frames)}
    config.OBSERVATIONS_PATH.write_text(json.dumps(data), encoding="utf-8")
    return data["enriched"]
