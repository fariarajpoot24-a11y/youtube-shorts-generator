"""
routes/youtube_routes.py
OPTIONAL YouTube features: connect an account (OAuth 2.0) and upload a video.
"""
from flask import Blueprint, jsonify, request

from services import youtube_service
from services.errors import PipelineError
from utils.validation import validate_settings

bp = Blueprint("youtube", __name__)


def _err(exc, status=400):
    return jsonify({"ok": False, "error": exc.to_dict()}), status


@bp.get("/api/youtube/status")
def yt_status():
    return jsonify(youtube_service.status())


@bp.get("/api/youtube/auth")
def yt_auth():
    try:
        return jsonify({"ok": True, "url": youtube_service.start_auth()})
    except PipelineError as exc:
        return _err(exc)


@bp.get("/api/youtube/callback")
def yt_callback():
    if request.args.get("error"):
        return "<h3>YouTube login was cancelled.</h3>You can close this window.", 400
    try:
        youtube_service.finish_auth(request.args.get("state", ""), request.url)
    except PipelineError as exc:
        return f"<h3>Login failed</h3>{exc.message}", 400
    except Exception as exc:
        return f"<h3>Login failed</h3>{exc}", 400
    return ("<body style='font-family:sans-serif;background:#0b1330;color:#fff;text-align:center;padding-top:80px'>"
            "<h2>YouTube connected</h2><p>You can close this window and return to the dashboard.</p>"
            "<script>setTimeout(()=>window.close(),1500)</script></body>")


@bp.post("/api/youtube/disconnect")
def yt_disconnect():
    youtube_service.disconnect()
    return jsonify({"ok": True})


@bp.post("/api/youtube/upload")
def yt_upload():
    body = request.get_json(silent=True) or {}
    try:
        settings = validate_settings({"youtube_privacy": body.get("privacy", "private")})
        filename = str(body.get("filename", ""))
        title = str(body.get("title", "")).strip()
        if not filename or not title:
            raise PipelineError("INVALID_INPUT", "A video file and title are required.")
        tags = [str(t)[:30] for t in (body.get("tags") or []) if str(t).strip()]
        result = youtube_service.upload(filename, title, str(body.get("description", "")), tags,
                                        settings["youtube_privacy"], str(body.get("schedule", "")).strip())
        return jsonify({"ok": True, **result})
    except ValueError as exc:
        return jsonify({"ok": False, "error": {"message": str(exc)}}), 400
    except PipelineError as exc:
        return _err(exc)
