"""Two-detector aerial perception.

A VisDrone-trained YOLO finds small people and vehicles. A COCO-trained YOLO adds
large-vehicle proposals that the aerial model misses. Proposals from the second
model are only kept if a vision-language model later confirms them.
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from aerowatch import config

AERIAL_MAP = {"pedestrian": "person", "people": "person", "car": "car", "van": "van", "truck": "truck",
              "bus": "bus", "motor": "motorcycle", "bicycle": "bicycle",
              "tricycle": "machinery", "awning-tricycle": "machinery"}
MIN_CONF = {"person": 0.32, "car": 0.40, "van": 0.45, "truck": 0.28, "bus": 0.30,
            "motorcycle": 0.50, "bicycle": 0.50, "machinery": 0.30}


@lru_cache(maxsize=2)
def _model(path: str):
    from ultralytics import YOLO

    if path == str(config.AERIAL_WEIGHTS) and not Path(path).exists():
        import requests

        r = requests.get(config.AERIAL_WEIGHTS_URL, timeout=300)
        r.raise_for_status()
        Path(path).write_bytes(r.content)
    return YOLO(path)


def _dump(model, result) -> list[list]:
    b = result.boxes
    return [[model.names[int(c)], round(float(s), 3)] + [int(v) for v in xy] for xy, c, s in zip(b.xyxy, b.cls, b.conf)]


def cache_file(image_path: Path) -> Path:
    return config.CACHE / f"det_{hashlib.sha1(Path(image_path).read_bytes()).hexdigest()[:20]}.json"


def raw_detections(image_path: Path, image: np.ndarray) -> dict:
    cached = cache_file(image_path)
    if cached.exists():
        return json.loads(cached.read_text())
    aerial, general = _model(str(config.AERIAL_WEIGHTS)), _model(str(config.GENERAL_WEIGHTS))
    raw = {
        "vis": _dump(aerial, aerial.predict(image, imgsz=1920, conf=0.2, agnostic_nms=True, verbose=False)[0]),
        "coco": _dump(general, general.predict(image, imgsz=1280, conf=0.25, classes=[0, 2, 5, 7], verbose=False)[0]),
    }
    config.CACHE.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps(raw))
    return raw


def iou(a, b) -> float:
    iw, ih = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    inter = iw * ih
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def merge(raw: dict) -> list[dict]:
    objects = []
    for name, conf, *box in raw["vis"]:
        kind = AERIAL_MAP.get(name)
        if kind and conf >= MIN_CONF[kind]:
            objects.append({"type": kind, "confidence": conf, "bbox": box, "source": "aerial"})
    for name, conf, *box in sorted(raw["coco"], key=lambda d: -d[1]):
        if name not in ("bus", "truck") or conf < 0.35:
            continue
        overlap = next((o for o in objects if iou(o["bbox"], box) > 0.4), None)
        if overlap:
            if overlap["type"] == "car" and conf >= 0.5:
                overlap["disputed"] = True
            continue
        objects.append({"type": name, "confidence": conf, "bbox": box, "source": "general"})
    return objects


def dominant_color(crop: np.ndarray) -> str:
    """Estimate body colour from the centre of a vehicle crop."""
    if crop.size == 0:
        return "unknown"
    h, w = crop.shape[:2]
    centre = crop[h // 5: h - h // 5, w // 5: w - w // 5]
    hsv = cv2.cvtColor(cv2.resize(centre, (32, 32), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    hue, sat, val = hsv[:, 0].astype(int), hsv[:, 1].astype(int), hsv[:, 2].astype(int)
    vivid = (sat > 90) & (val > 60)
    if vivid.mean() > 0.22:
        hh = hue[vivid]
        votes = {"red": ((hh < 8) | (hh >= 160)).sum(), "orange": ((hh >= 8) & (hh < 20)).sum(),
                 "yellow": ((hh >= 20) & (hh < 35)).sum(), "green": ((hh >= 35) & (hh < 85)).sum(),
                 "blue": ((hh >= 95) & (hh < 130)).sum()}
        best = max(votes, key=votes.get)
        if votes[best] > 0.5 * vivid.sum():
            return best
    bright = np.percentile(val, 75)
    if bright > 195:
        return "white"
    if np.median(val) < 85:
        return "black"
    return "gray"


def detect(image_path: Path, image: np.ndarray) -> list[dict]:
    objects = merge(raw_detections(image_path, image))
    for o in objects:
        x1, y1, x2, y2 = o["bbox"]
        o["color"] = "unknown" if o["type"] == "person" else dominant_color(image[max(0, y1):y2, max(0, x1):x2])
    return objects
