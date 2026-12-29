"""Vision-language stages: verify ambiguous detections and describe scenes."""
from __future__ import annotations

import cv2
import numpy as np

from aerowatch import llm
from aerowatch.vocab import COLORS, DISTINCT_TYPES, count_phrase, counts, join, label

VERIFY_TYPES = ["car", "truck", "van", "bus", "machinery", "motorcycle", "none"]
TILE, COLS, PER_SHEET = 256, 4, 12


def _jpeg(image: np.ndarray, quality: int = 88) -> bytes:
    return cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


def crop(image: np.ndarray, box, pad: float = 0.35, size: int = TILE) -> np.ndarray:
    x1, y1, x2, y2 = box
    side = int(max(x2 - x1, y2 - y1) * (1 + pad))
    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
    h, w = image.shape[:2]
    a, b = int(np.clip(cx - side // 2, 0, max(0, w - side))), int(np.clip(cy - side // 2, 0, max(0, h - side)))
    tile = cv2.resize(image[b:b + side, a:a + side], (size, size), interpolation=cv2.INTER_CUBIC)
    s = size / side
    cv2.rectangle(tile, (int((x1 - a) * s), int((y1 - b) * s)), (int((x2 - a) * s), int((y2 - b) * s)), (0, 255, 255), 1)
    return tile


def contact_sheet(tiles: list[np.ndarray]) -> np.ndarray:
    tiles = [t.copy() for t in tiles]
    for i, t in enumerate(tiles):
        cv2.rectangle(t, (0, 0), (44, 30), (0, 0, 0), -1)
        cv2.putText(t, str(i + 1), (5, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        cv2.rectangle(t, (0, 0), (TILE - 1, TILE - 1), (0, 0, 0), 2)
    tiles += [np.zeros_like(tiles[0])] * (-len(tiles) % COLS)
    return np.vstack([np.hstack(tiles[i:i + COLS]) for i in range(0, len(tiles), COLS)])


VERIFY_PROMPT = """This sheet has {n} numbered aerial crops. Classify the single object inside the thin yellow box of each crop.
type must be one of: car (sedan, SUV, hatchback), truck (pickup or lorry), van (passenger or cargo van, minivan), bus (coach or school bus), machinery (construction lift, excavator, forklift), motorcycle, none (building, shelter, shed, roof, or anything that is not a vehicle).
color is the main body colour, one of: {colors}.
detail is a short generic description of 1-3 words such as "pickup truck", "coach bus", "passenger van", "boom lift". Never guess a make or model.
Return JSON: {{"items": [{{"id": 1, "type": "...", "color": "...", "detail": "..."}}]}}"""


def verify(tiles: list[np.ndarray]) -> list[dict | None]:
    results: list[dict | None] = []
    for start in range(0, len(tiles), PER_SHEET):
        batch = tiles[start:start + PER_SHEET]
        prompt = VERIFY_PROMPT.format(n=len(batch), colors=", ".join(COLORS))
        reply = llm.ask_json(prompt, image=_jpeg(contact_sheet(batch)), max_tokens=2000, cache=True, prefer="gemini") or {}
        items = reply if isinstance(reply, list) else reply.get("items", [])
        by_id = {int(it.get("id", 0)): it for it in items if isinstance(it, dict)}
        for i in range(len(batch)):
            it = by_id.get(i + 1)
            results.append(it if it and it.get("type") in VERIFY_TYPES else None)
    return results


SCENE_PROMPT = """You are a security analyst writing a log entry for the {location} ({about}) at {clock}.
Only the bright region of this drone image is the zone. Ignore everything in the darkened area.
An object detector counted inside the zone: {counted}. Stay consistent with these counts.
Write what is happening: where people are and whether they are walking, gathered or standing by a vehicle, and where notable vehicles sit. Do not claim motion you cannot infer. Do not invent makes, models or intent.
Start directly with the subject. Never write "aerial view", "drone" or "image".
Return JSON: {{"description": "one or two factual sentences, under 35 words", "activity": "3-6 lowercase words for the main activity"}}"""


def focus(image: np.ndarray, outline) -> np.ndarray:
    mask = np.zeros(image.shape[:2], np.uint8)
    cv2.fillPoly(mask, [np.int32(outline)], 255)
    mask = cv2.dilate(mask, np.ones((41, 41), np.uint8))
    out = (image * 0.3).astype(np.uint8)
    out[mask > 0] = image[mask > 0]
    return out


def describe_scene(image: np.ndarray, location: str, about: str, clock: str, objects: list[dict]) -> dict | None:
    c = counts(objects)
    counted = join([count_phrase(n, k) for k, n in c.most_common()]) or "nothing"
    named = sorted({label(o) for o in objects if o["type"] in DISTINCT_TYPES})
    if named:
        counted += f" (including {join(named[:4])})"
    reply = llm.ask_json(SCENE_PROMPT.format(location=location, about=about, clock=clock, counted=counted),
                         image=_jpeg(image, 85), max_tokens=500, cache=True, prefer="gemini")
    if isinstance(reply, dict) and reply.get("description"):
        return {"description": str(reply["description"]).strip(), "activity": str(reply.get("activity", "")).strip().rstrip(".").lower()}
    return None
