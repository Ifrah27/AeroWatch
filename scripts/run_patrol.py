"""Replay the stored observations through the analyst and rebuild the index."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aerowatch import index
from aerowatch.pipeline import run

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--offline", action="store_true", help="do not call an LLM for the summary")
    ap.add_argument("--events", action="store_true", help="print every logged event")
    args = ap.parse_args()
    for name, a in run(use_llm=not args.offline).items():
        print(f"\n== {name}: {len(a.frames)} frames, {len(a.events)} events, {len(a.alerts)} alerts")
        print(index.get_meta(name)["summary"])
        if args.events:
            for e in a.events:
                print("LOG  ", e["message"])
        for al in a.alerts:
            print(f"ALERT [{al['severity']}] {al['message']} -> {al['recommendation']}")
