"""
config.py — Centralised settings for SaaS Backend
"""
import os
import logging
from pathlib import Path
from dotenv import load_dotenv

# Try to import colorlog, but don't fail if it's missing (helps with disk space issues)
try:
    import colorlog
    HAS_COLORLOG = True
except ImportError:
    HAS_COLORLOG = False

load_dotenv()

# ── Directory Layout ───────────────────────────────────────────────────────────
BASE_DIR    = Path(__file__).resolve().parent
OUTPUT_DIR  = BASE_DIR / "output"
TEMP_DIR    = BASE_DIR / "temp"
STATIC_DIR  = BASE_DIR / "static"
# Link to parent for workflow_api.json
WORKFLOW_JSON = BASE_DIR.parent.parent / "workflow_api.json"

OUTPUT_DIR.mkdir(exist_ok=True)
TEMP_DIR.mkdir(exist_ok=True)
STATIC_DIR.mkdir(exist_ok=True)

# ── API Keys ───────────────────────────────────────────────────────────────────
GEMINI_API_KEY      = os.getenv("GEMINI_API_KEY", "")

# ── Video Settings ─────────────────────────────────────────────────────────────
VIDEO_WIDTH  = 1080
VIDEO_HEIGHT = 1920
VIDEO_FPS    = 30

ASPECT_RATIOS: dict[str, dict] = {
    "9:16": {"width": 1080, "height": 1920, "label": "9:16 Vertical (Shorts / Reels)", "orientation": "portrait"},
    "16:9": {"width": 1920, "height": 1080, "label": "16:9 Landscape (YouTube)", "orientation": "landscape"},
    "1:1":  {"width": 1080, "height": 1080, "label": "1:1 Square", "orientation": "square"},
    "4:5":  {"width": 1080, "height": 1350, "label": "4:5 Portrait", "orientation": "portrait"},
}

def resolve_aspect_ratio(aspect_ratio: str | None) -> dict:
    """Return width, height, label, and orientation for a given aspect ratio key."""
    key = (aspect_ratio or "9:16").strip()
    return ASPECT_RATIOS.get(key, ASPECT_RATIOS["9:16"])

# ── Gemini Model ───────────────────────────────────────────────────────────────
GEMINI_MODEL = "gemini-2.5-flash"

# ── Language Settings ──────────────────────────────────────────────────────────
VOICEOVER_LANG = os.getenv("VOICEOVER_LANG", "hindi")

# ── Default Topics (Cross-Niche Fallback) ──────────────────────────────────────
DEFAULT_TOPICS = [
    "Why 90% of People Waste Their Morning Without Realizing It",
    "The Hidden Psychology Trick Stores Use to Make You Spend More",
    "3 Ancient Inventions Scientists Still Cannot Fully Explain",
    "One Simple 5-Minute Habit That Doubles Your Daily Focus",
]

# ── Logging ────────────────────────────────────────────────────────────────────
def get_logger(name: str) -> logging.Logger:
    """Return a logger for any module."""
    if HAS_COLORLOG:
        handler = colorlog.StreamHandler()
        handler.setFormatter(colorlog.ColoredFormatter(
            "%(log_color)s[%(asctime)s] %(levelname)-8s%(reset)s %(cyan)s%(name)s%(reset)s › %(message)s",
            datefmt="%H:%M:%S",
            log_colors={
                "DEBUG":    "white",
                "INFO":     "green",
                "WARNING":  "yellow",
                "ERROR":    "red",
                "CRITICAL": "bold_red",
            }
        ))
    else:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(
            "[%(asctime)s] %(levelname)-8s %(name)s › %(message)s",
            datefmt="%H:%M:%S"
        ))
    
    logger = logging.getLogger(name)
    if not logger.handlers:
        logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    return logger
