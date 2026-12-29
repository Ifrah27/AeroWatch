"""Download only the keyframes named in data/patrol.json from the 26 GB MEVA archive."""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2

from aerowatch.config import PATROL_PATH, SOURCE
from aerowatch.meva import archive_index, sample_frames


def fetch(flight: dict) -> str:
    missing = [f for f in flight["frames"] if not (SOURCE / f["file"]).exists()]
    if not missing:
        return f"{flight['id']}: already present"
    member = next(m for m in archive_index() if Path(m["name"]).name == flight["clip"])
    # Offsets are truncated keyframe times, so aim just past them.
    for fr, (_, image) in zip(missing, sample_frames(member, [f["offset_sec"] + 1.0 for f in missing])):
        cv2.imwrite(str(SOURCE / fr["file"]), image, [cv2.IMWRITE_JPEG_QUALITY, 90])
    return f"{flight['id']}: fetched {len(missing)} frames"


if __name__ == "__main__":
    SOURCE.mkdir(parents=True, exist_ok=True)
    flights = json.loads(PATROL_PATH.read_text(encoding="utf-8"))["flights"]
    with ThreadPoolExecutor(4) as ex:
        for line in ex.map(fetch, flights):
            print(line)
