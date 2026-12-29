"""Run detection, tracking and VLM review over the source frames."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aerowatch.config import PATROL_PATH
from aerowatch.perception import build_observations

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--no-vlm", action="store_true", help="skip vision-language verification and captions")
    args = ap.parse_args()
    patrol = json.loads(PATROL_PATH.read_text(encoding="utf-8"))
    result = build_observations(patrol, use_vlm=not args.no_vlm, log=lambda m: print(m, flush=True))
    print(f"{len(result['observations'])} observations")
    print(json.dumps(result["verification"], indent=1))
