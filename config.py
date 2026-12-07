"""
config.py
Central configuration: folder paths, environment variables and default settings.
Everything else in the project imports from here.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# ---- Folders --------------------------------------------------------------
MEDIA_DIR = BASE_DIR / "media"
AUDIO_DIR = MEDIA_DIR / "audio"          # generated voiceovers (cache)
DOWNLOADS_DIR = MEDIA_DIR / "downloads"  # reserved download cache
OUTPUT_DIR = MEDIA_DIR / "output"        # FINAL videos (never touched by Clear Cache)
TEMP_DIR = MEDIA_DIR / "temp"            # per-job working files
VOICES_DIR = Path(os.getenv("PIPER_VOICES_DIR") or (BASE_DIR / "voices"))
USED_CLIPS_FILE = MEDIA_DIR / "used_clips.json"
YOUTUBE_CLIENT_SECRET = BASE_DIR / "client_secret.json"
YOUTUBE_TOKEN_FILE = BASE_DIR / "youtube_token.json"


def ensure_directories():
    """Create every folder the app needs (safe to call repeatedly)."""
    for d in (AUDIO_DIR, DOWNLOADS_DIR, OUTPUT_DIR, TEMP_DIR, VOICES_DIR):
        d.mkdir(parents=True, exist_ok=True)


# ---- Environment helpers (read at call-time so edits to os.environ apply) ---
def env(name, default=""):
    value = os.getenv(name)
    return value.strip() if value and value.strip() else default


def pixabay_key():
    return env("PIXABAY_API_KEY")


def elevenlabs_key():
    return env("ELEVENLABS_API_KEY")


class Config:
    SECRET_KEY = env("SECRET_KEY", "dev-secret-change-me")
    MAX_CONTENT_LENGTH = 2 * 1024 * 1024  # API bodies are tiny


# ---- Option lists (shared by validation and the frontend) -----------------------
ASPECT_RATIOS = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}
TRANSITIONS = [
    "none", "random", "fade", "fadeblack", "dissolve", "wipeleft", "wiperight",
    "slideleft", "slideright", "smoothleft", "circleopen", "radial",
]
RANDOM_TRANSITION_POOL = ["fade", "dissolve", "wipeleft", "slideleft", "smoothleft", "circleopen", "radial"]
CAPTION_ANIMATIONS = ["pop", "typewriter", "slide-up"]
QUALITY_PRESETS = {
    "low": {"crf": 28, "preset": "veryfast"},
    "medium": {"crf": 23, "preset": "fast"},
    "high": {"crf": 18, "preset": "medium"},
}


def default_settings():
    """Default user settings (the UI sends overrides with every request)."""
    return {
        # AI
        "ollama_url": env("OLLAMA_BASE_URL", "http://localhost:11434"),
        "ollama_model": env("OLLAMA_MODEL", "llama3.2"),
        # Voice
        "tts_engine": "piper",
        "piper_voice": "",
        "piper_model_path": env("PIPER_MODEL_PATH"),
        "elevenlabs_api_key": "",
        "elevenlabs_voice_id": "21m00Tcm4TlvDq8ikWAM",
        # Captions
        "caption_theme": "classic",
        "caption_font": "Arial",
        "caption_font_size": 68,
        "caption_text_color": "#FFFFFF",
        "caption_box_color": "#0B1330",
        "caption_box_opacity": 80,
        "caption_border_color": "#4F8CFF",
        "caption_border_width": 4,
        "caption_radius": 28,
        "caption_animation": "pop",
        "caption_position": "lower",
        # Video
        "transition": "fade",
        "transition_duration": 0.5,
        "quality": "medium",
        "aspect_ratio": "9:16",
        # YouTube
        "youtube_privacy": "private",
        "youtube_schedule": "",
    }
