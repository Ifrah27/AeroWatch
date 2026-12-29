"""Compare the aerial and general detectors on the cached source frames."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aerowatch import config
from aerowatch.detect import AERIAL_MAP, cache_file

totals = {"aerial": Counter(), "general": Counter()}
n = 0
for f in sorted(config.SOURCE.glob("*.jpg")):
    c = cache_file(f)
    if not c.exists():
        continue
    n += 1
    raw = json.loads(c.read_text())
    for name, key in (("aerial", "vis"), ("general", "coco")):
        for cls, conf, *_ in raw[key]:
            if conf >= 0.35:
                kind = AERIAL_MAP.get(cls, cls)
                totals[name]["person" if kind == "person" else "vehicle"] += 1
result = {"frames": n, "min_confidence": 0.35, **{k: dict(v) for k, v in totals.items()}}
(config.DATA / "detector_comparison.json").write_text(json.dumps(result, indent=1))
print(result)
