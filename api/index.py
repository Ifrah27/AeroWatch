"""Vercel serverless entry point for the FastAPI backend."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aerowatch.api import app  # noqa: E402,F401
