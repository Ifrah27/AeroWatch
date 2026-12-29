"""Add detailed object attributes and a written analysis of every frame."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aerowatch.enrich import enrich
from aerowatch.pipeline import load_patrol

if __name__ == "__main__":
    print(enrich(load_patrol(), log=lambda m: print(m, flush=True)))
