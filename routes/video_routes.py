"""
routes/video_routes.py
Serving, listing and deleting generated videos + storage usage.
"""
import json
import shutil

from flask import Blueprint, jsonify, request, send_from_directory
from werkzeug.utils import secure_filename

from config import AUDIO_DIR, DOWNLOADS_DIR, OUTPUT_DIR, TEMP_DIR, ensure_directories
from services.job_manager import job_manager
from utils.video_utils import dir_size, human_size

bp = Blueprint("videos", __name__)


def _safe_name(filename):
    name = secure_filename(filename or "")
    if not name or not name.lower().endswith(".mp4") or name != filename:
        return None
    return name


@bp.get("/api/video/<filename>")
def serve_video(filename):
    name = _safe_name(filename)
    if not name or not (OUTPUT_DIR / name).is_file():
        return jsonify({"ok": False, "error": {"message": "Video not found."}}), 404
    download = request.args.get("download") == "1"
    # conditional=True enables HTTP range requests so seeking works in the player
    return send_from_directory(OUTPUT_DIR, name, mimetype="video/mp4", as_attachment=download, conditional=True)


@bp.get("/api/videos")
def list_videos():
    videos = []
    for mp4 in sorted(OUTPUT_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True):
        meta = {}
        sidecar = mp4.with_suffix(".json")
        if sidecar.exists():
            try:
                meta = json.loads(sidecar.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                meta = {}
        videos.append({"filename": mp4.name, "size": mp4.stat().st_size, "size_human": human_size(mp4.stat().st_size),
                       "title": meta.get("title", mp4.stem), "duration": meta.get("duration"),
                       "created": meta.get("created"), "description": meta.get("description", ""),
                       "tags": meta.get("tags", []), "script": meta.get("script", "")})
    return jsonify({"videos": videos})


def _storage():
    parts = {"shorts": dir_size(OUTPUT_DIR),
             "cache": dir_size(TEMP_DIR) + dir_size(AUDIO_DIR) + dir_size(DOWNLOADS_DIR)}
    total = parts["shorts"] + parts["cache"]
    free = shutil.disk_usage(OUTPUT_DIR).free
    return {"shorts_bytes": parts["shorts"], "cache_bytes": parts["cache"], "total_bytes": total,
            "shorts_human": human_size(parts["shorts"]), "cache_human": human_size(parts["cache"]),
            "total_human": human_size(total), "disk_free_human": human_size(free),
            "video_count": len(list(OUTPUT_DIR.glob("*.mp4")))}


@bp.get("/api/storage")
def storage():
    return jsonify(_storage())


@bp.post("/api/clear-cache")
def clear_cache():
    """Deletes temporary files only (temp, audio, downloads). Final videos are never touched."""
    if job_manager.running_job():
        return jsonify({"ok": False, "error": {"message": "A video is being generated. Wait for it to finish."}}), 409
    ensure_directories()
    before = _storage()["cache_bytes"]
    for folder in (TEMP_DIR, AUDIO_DIR, DOWNLOADS_DIR):
        for item in folder.iterdir():
            if item.name == ".gitkeep":
                continue
            try:
                shutil.rmtree(item) if item.is_dir() else item.unlink()
            except OSError:
                pass
    return jsonify({"ok": True, "freed": human_size(before), "storage": _storage()})


@bp.post("/api/clear-shorts")
def clear_shorts():
    """Deletes final videos. The client must send {"confirm": true} after asking the user."""
    body = request.get_json(silent=True) or {}
    if body.get("confirm") is not True:
        return jsonify({"ok": False, "error": {"message": "Confirmation required."}}), 400
    if job_manager.running_job():
        return jsonify({"ok": False, "error": {"message": "A video is being generated. Wait for it to finish."}}), 409
    removed = 0
    for item in OUTPUT_DIR.iterdir():
        if item.suffix.lower() in (".mp4", ".json"):
            try:
                item.unlink()
                removed += item.suffix.lower() == ".mp4"
            except OSError:
                pass
    return jsonify({"ok": True, "removed": removed, "storage": _storage()})
