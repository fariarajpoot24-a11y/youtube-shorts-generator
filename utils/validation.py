"""
utils/validation.py
Validates the topic and the settings sent by the browser. Anything invalid raises
ValueError with a message that is safe to show to the user.
"""
import re

from config import (ASPECT_RATIOS, CAPTION_ANIMATIONS, TRANSITIONS, QUALITY_PRESETS,
                    default_settings)

_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
_FONT = re.compile(r"^[A-Za-z0-9 _\-]{1,60}$")
_MODEL = re.compile(r"^[A-Za-z0-9_.\-:/]{1,100}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def validate_topic(topic):
    if not isinstance(topic, str):
        raise ValueError("Topic must be text.")
    topic = _CONTROL.sub(" ", topic).strip()
    topic = re.sub(r"\s+", " ", topic)
    if len(topic) < 3:
        raise ValueError("Please enter a topic with at least 3 characters.")
    if len(topic) > 200:
        raise ValueError("Topic is too long (maximum 200 characters).")
    return topic


def _num(value, name, lo, hi, cast=float):
    try:
        number = cast(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number.")
    if not lo <= number <= hi:
        raise ValueError(f"{name} must be between {lo} and {hi}.")
    return number


def _choice(value, name, options):
    if value not in options:
        raise ValueError(f"{name} must be one of: {', '.join(options)}.")
    return value


def _color(value, name):
    if not isinstance(value, str) or not _COLOR.match(value):
        raise ValueError(f"{name} must be a hex color like #FFFFFF.")
    return value.upper()


def _text(value, name, max_len=500):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{name} must be text.")
    value = _CONTROL.sub("", value).strip()
    if len(value) > max_len:
        raise ValueError(f"{name} is too long.")
    return value


def validate_settings(raw):
    """Merge user settings over the defaults and validate every field."""
    s = default_settings()
    if raw is None:
        return s
    if not isinstance(raw, dict):
        raise ValueError("Settings must be an object.")
    s.update({k: v for k, v in raw.items() if k in s and v is not None})

    s["ollama_url"] = _text(s["ollama_url"], "Ollama URL", 200).rstrip("/")
    if not re.match(r"^https?://[^\s]+$", s["ollama_url"]):
        raise ValueError("Ollama URL must start with http:// or https://")
    s["ollama_model"] = _text(s["ollama_model"], "Ollama model", 100)
    if not _MODEL.match(s["ollama_model"]):
        raise ValueError("Ollama model name contains invalid characters.")

    s["tts_engine"] = _choice(s["tts_engine"], "TTS engine", ["piper", "elevenlabs"])
    s["piper_voice"] = _text(s["piper_voice"], "Piper voice", 400)
    s["piper_model_path"] = _text(s["piper_model_path"], "Piper model path", 400)
    s["elevenlabs_api_key"] = _text(s["elevenlabs_api_key"], "ElevenLabs API key", 200)
    s["elevenlabs_voice_id"] = _text(s["elevenlabs_voice_id"], "ElevenLabs voice ID", 80)
    if s["elevenlabs_voice_id"] and not re.match(r"^[A-Za-z0-9]{8,40}$", s["elevenlabs_voice_id"]):
        raise ValueError("ElevenLabs voice ID looks invalid.")

    s["caption_theme"] = _text(s["caption_theme"], "Caption theme", 30) or "custom"
    s["caption_font"] = _text(s["caption_font"], "Font family", 60)
    if not _FONT.match(s["caption_font"]):
        raise ValueError("Font family may only contain letters, numbers, spaces and dashes.")
    s["caption_font_size"] = _num(s["caption_font_size"], "Font size", 24, 140, int)
    for key, label in (("caption_text_color", "Text color"), ("caption_box_color", "Box color"),
                       ("caption_border_color", "Border color")):
        s[key] = _color(s[key], label)
    s["caption_box_opacity"] = _num(s["caption_box_opacity"], "Box opacity", 0, 100, int)
    s["caption_border_width"] = _num(s["caption_border_width"], "Border width", 0, 14, int)
    s["caption_radius"] = _num(s["caption_radius"], "Corner radius", 0, 90, int)
    s["caption_animation"] = _choice(s["caption_animation"], "Caption animation", CAPTION_ANIMATIONS)
    s["caption_position"] = _choice(s["caption_position"], "Caption position", ["upper", "center", "lower"])

    s["transition"] = _choice(s["transition"], "Transition", TRANSITIONS)
    s["transition_duration"] = _num(s["transition_duration"], "Transition duration", 0.2, 2.0)
    s["quality"] = _choice(s["quality"], "Video quality", list(QUALITY_PRESETS))
    s["aspect_ratio"] = _choice(s["aspect_ratio"], "Aspect ratio", list(ASPECT_RATIOS))

    s["youtube_privacy"] = _choice(s["youtube_privacy"], "YouTube privacy", ["private", "public"])
    s["youtube_schedule"] = _text(s["youtube_schedule"], "YouTube schedule", 40)
    return s
