"""Download one short excerpt of real video per flight from the MEVA archive."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aerowatch.config import PATROL_PATH, SOURCE
from aerowatch.meva import archive_index, fetch_segment

# Keyframe index in each flight that the excerpt starts from, and its length in seconds.
EXCERPTS = {"f1656": (3, 14), "f1104": (1, 10), "f1700": (2, 10), "f1046": (3, 10), "f1113": (2, 10),
            "f1041b": (2, 10), "f1721": (0, 10), "f1730": (0, 10), "f1041": (2, 8), "f1112": (1, 8), "f1059": (2, 8)}

if __name__ == "__main__":
    SOURCE.mkdir(parents=True, exist_ok=True)
    flights = {f["id"]: f for f in json.loads(PATROL_PATH.read_text(encoding="utf-8"))["flights"]}
    members = {Path(m["name"]).name: m for m in archive_index()}
    for fid, (n, seconds) in EXCERPTS.items():
        out = SOURCE / f"{fid}_{n}.mp4"
        if out.exists():
            continue
        f = flights[fid]
        tmp = SOURCE / f"{fid}_{n}.part.mp4"
        fetch_segment(members[f["clip"]], f["frames"][n]["offset_sec"] + 1.0, seconds, tmp)
        tmp.replace(out)
        print(f"{out.name}: {out.stat().st_size / 1e6:.1f} MB", flush=True)
