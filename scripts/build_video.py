"""Encode the downloaded excerpts and attach tracked detections and summaries."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aerowatch.pipeline import load_patrol
from aerowatch.video import build

if __name__ == "__main__":
    print(len(build(load_patrol(), log=lambda m: print(m, flush=True))), "videos")
