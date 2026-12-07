"""
services/tts/elevenlabs_tts.py
OPTIONAL cloud voice (needs an ElevenLabs API key). Not required for the basic workflow.
"""
from pathlib import Path

import requests

from services.errors import PipelineError

VOICE_PRESETS = [
    {"id": "21m00Tcm4TlvDq8ikWAM", "name": "Rachel"},
    {"id": "pNInz6obpgDQGcFmaJgB", "name": "Adam"},
    {"id": "EXAVITQu4vr4xnSDxMaL", "name": "Bella"},
]


def synthesize(text, out_mp3, api_key, voice_id):
    if not api_key:
        raise PipelineError("ELEVENLABS_KEY_MISSING", "ElevenLabs API key is missing.",
                            "Add it in Settings > Voice or in your .env file, or switch the engine to Piper.")
    try:
        resp = requests.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
            headers={"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
            json={"text": text, "model_id": "eleven_multilingual_v2"}, timeout=120)
    except requests.exceptions.RequestException as exc:
        raise PipelineError("AUDIO_FAILED", f"Could not reach ElevenLabs: {exc}")
    if resp.status_code in (401, 403):
        raise PipelineError("ELEVENLABS_KEY_INVALID", "ElevenLabs rejected the API key.")
    if resp.status_code != 200 or len(resp.content) < 1000:
        raise PipelineError("AUDIO_FAILED", f"ElevenLabs error {resp.status_code}: {resp.text[:200]}")
    Path(out_mp3).write_bytes(resp.content)
