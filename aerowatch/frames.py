from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import cv2

from aerowatch.config import FRAMES, PATROL_PATH, RAW


def load_patrol(path: Path = PATROL_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _segment_start(patrol: dict, segment: dict) -> datetime:
    day = datetime.strptime(patrol["patrol_date"], "%Y-%m-%d")
    clock = datetime.strptime(segment["start"], "%H:%M:%S")
    return day.replace(hour=clock.hour, minute=clock.minute, second=clock.second) + timedelta(
        days=int(segment.get("day_offset", 0))
    )


def extract_patrol_frames(patrol: dict | None = None) -> list[dict]:
    patrol = patrol or load_patrol()
    FRAMES.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    frame_id = 1

    for segment in patrol["segments"]:
        video_path = RAW / segment["clip"]
        if not video_path.exists():
            raise FileNotFoundError(f"Missing clip: {video_path}")

        cap = cv2.VideoCapture(str(video_path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration = total / fps if fps else 0
        step = float(segment.get("sample_every_sec", 3))
        max_frames = int(segment.get("max_frames", 6))
        start = _segment_start(patrol, segment)

        stamps = []
        t = 0.0
        while t < max(duration - 0.05, 0) and len(stamps) < max_frames:
            stamps.append(t)
            t += step
        if not stamps:
            stamps = [0.0]

        for offset in stamps:
            cap.set(cv2.CAP_PROP_POS_MSEC, offset * 1000)
            ok, frame = cap.read()
            if not ok:
                continue
            height, width = frame.shape[:2]
            if width > 960:
                scale = 960 / width
                frame = cv2.resize(frame, (960, int(height * scale)))

            name = f"{frame_id:04d}_{segment['id']}.jpg"
            dest = FRAMES / name
            cv2.imwrite(str(dest), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 86])
            when = start + timedelta(seconds=offset)
            records.append(
                {
                    "frame_id": frame_id,
                    "segment_id": segment["id"],
                    "clip": segment["clip"],
                    "image_path": str(dest.relative_to(FRAMES.parent.parent)).replace("\\", "/"),
                    "timestamp": when.isoformat(timespec="seconds"),
                    "clock": when.strftime("%H:%M"),
                    "location": segment["location"],
                    "altitude_m": float(segment["altitude_m"]),
                    "drone_id": patrol["drone_id"],
                    "view": segment.get("view", "ground"),
                    "video_offset_sec": round(offset, 2),
                }
            )
            frame_id += 1
        cap.release()

    return records
