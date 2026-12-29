"""Draw detections on a frame. Pillow only, so the dashboard stays light."""
from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from aerowatch.vocab import label

PALETTE = {"person": "#ff4d6d", "car": "#4cc9f0", "truck": "#ffb703", "van": "#80ed99",
           "bus": "#c77dff", "machinery": "#ff7b00", "motorcycle": "#f1fa8c", "bicycle": "#f1fa8c"}


def _font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def annotate(path: Path, objects: list[dict], outline=None, boxes: bool = True, only: str = "") -> bytes:
    img = Image.open(path).convert("RGB")
    if outline:
        mask = Image.new("L", img.size, 90)
        ImageDraw.Draw(mask).polygon([tuple(p) for p in outline], fill=0)
        img = Image.composite(Image.new("RGB", img.size, "black"), img, mask)
    draw = ImageDraw.Draw(img)
    if outline:
        pts = [tuple(p) for p in outline]
        draw.line(pts + pts[:1], fill="#f5f5f5", width=2)
    if boxes:
        font = _font(15)
        for o in objects:
            if "bbox" not in o or (only and o["type"] != only):
                continue
            x1, y1, x2, y2 = o["bbox"]
            color = PALETTE.get(o["type"], "#ffffff")
            if o["type"] == "person":
                x1, y1, x2, y2 = x1 - 4, y1 - 4, x2 + 4, y2 + 4
            draw.rectangle([x1, y1, x2, y2], outline=color, width=3 if o["type"] != "car" else 2)
            if o["type"] not in ("car", "person"):
                text = label(o)
                w = draw.textlength(text, font=font)
                ty = max(0, y1 - 20)
                draw.rectangle([x1, ty, x1 + w + 8, ty + 20], fill=color)
                draw.text((x1 + 4, ty + 2), text, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()
