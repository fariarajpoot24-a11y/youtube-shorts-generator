"""
routes/generation_routes.py
Endpoints that start a generation job and report its real progress.
"""
import threading

from flask import Blueprint, jsonify, request

from config import elevenlabs_key, default_settings, pixabay_key, ASPECT_RATIOS, TRANSITIONS, CAPTION_ANIMATIONS
from services import ollama_service
from services.errors import PipelineError
from services.job_manager import job_manager, STAGES
from services.pipeline import run_job
from services.tts import piper_tts
from services.tts.elevenlabs_tts import VOICE_PRESETS
from utils.validation import validate_settings, validate_topic
from utils.video_utils import find_ffmpeg, find_ffprobe

bp = Blueprint("generation", __name__)


def _error(message, status=400, code="INVALID_INPUT", hint=""):
    return jsonify({"ok": False, "error": {"code": code, "message": message, "hint": hint}}), status


@bp.post("/api/generate")
def generate():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error("Request body must be JSON.")
    try:
        topic = validate_topic(body.get("topic", ""))
        settings = validate_settings(body.get("settings"))
    except ValueError as exc:
        return _error(str(exc))
    running = job_manager.running_job()
    if running:
        return _error("Another video is still being generated. Please wait for it to finish.",
                      409, "BUSY")
    job = job_manager.create(topic)
    job.log("Job created: " + job.id)
    threading.Thread(target=run_job, args=(job, topic, settings), daemon=True).start()
    return jsonify({"ok": True, "job_id": job.id}), 202


@bp.get("/api/status/<job_id>")
def status(job_id):
    job = job_manager.get(job_id)
    if not job:
        return _error("Unknown job ID.", 404, "NOT_FOUND")
    return jsonify(job.to_dict())


@bp.post("/api/test-ollama")
def test_ollama():
    body = request.get_json(silent=True) or {}
    url = str(body.get("ollama_url") or default_settings()["ollama_url"]).strip()
    model = str(body.get("ollama_model") or default_settings()["ollama_model"]).strip()
    if not url.startswith(("http://", "https://")):
        return _error("Ollama URL must start with http:// or https://")
    try:
        return jsonify({"ok": True, **ollama_service.test_connection(url, model)})
    except PipelineError as exc:
        return jsonify({"ok": False, "connected": False, "error": exc.to_dict(), "message": exc.message}), 200


@bp.get("/api/voices")
def voices():
    return jsonify({"piper": piper_tts.list_voices(), "elevenlabs": VOICE_PRESETS})


@bp.get("/api/config")
def config():
    """Defaults and capability info for the dashboard (never returns secret values)."""
    return jsonify({
        "defaults": {k: v for k, v in default_settings().items() if k != "elevenlabs_api_key"},
        "stages": STAGES,
        "options": {"aspect_ratios": list(ASPECT_RATIOS), "transitions": TRANSITIONS,
                    "caption_animations": CAPTION_ANIMATIONS},
        "environment": {"pixabay_key_set": bool(pixabay_key()), "elevenlabs_key_set": bool(elevenlabs_key()),
                        "ffmpeg_found": bool(find_ffmpeg() and find_ffprobe())},
    })
