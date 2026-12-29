from pathlib import Path
import os
import shutil
import tempfile

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA = ROOT / "data"
SOURCE = DATA / "source"
FRAMES = DATA / "frames"
CACHE = DATA / "cache"
DB_PATH = DATA / "aerowatch.db"
if os.getenv("VERCEL"):  # the deployment bundle is read-only
    _tmp = Path(tempfile.gettempdir()) / "aerowatch"
    _tmp.mkdir(exist_ok=True)
    if DB_PATH.exists() and not (_tmp / DB_PATH.name).exists():
        shutil.copyfile(DB_PATH, _tmp / DB_PATH.name)
    DB_PATH, CACHE = _tmp / DB_PATH.name, _tmp / "cache"
PATROL_PATH = DATA / "patrol.json"
RULES_PATH = DATA / "rules.json"
OBSERVATIONS_PATH = DATA / "observations.json"
SIMULATION_PATH = DATA / "simulation.json"

AERIAL_WEIGHTS = ROOT / "visdrone-yolo11s.pt"
AERIAL_WEIGHTS_URL = "https://huggingface.co/dronefreak/visdrone-yolo11s/resolve/main/best.pt"
GENERAL_WEIGHTS = ROOT / "yolov8s.pt"


def _secret(name: str, default: str = "") -> str:
    return os.getenv(name, "").strip() or default


GEMINI_API_KEY = _secret("GEMINI_API_KEY")
GROQ_API_KEY = _secret("GROQ_API_KEY")
GEMINI_MODEL = _secret("GEMINI_MODEL", "gemini-3.5-flash-lite")
GROQ_VISION_MODEL = _secret("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")
GROQ_TEXT_MODEL = _secret("GROQ_TEXT_MODEL", "openai/gpt-oss-20b")
# "groq" or "gemini". The other provider is used as a fallback.
LLM_PROVIDER = _secret("LLM_PROVIDER", "groq").lower()
