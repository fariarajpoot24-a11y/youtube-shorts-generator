"""
services/youtube_service.py
OPTIONAL: upload a generated video with the YouTube Data API v3 (OAuth 2.0).
Google libraries are imported lazily, so the rest of the app works without them.
"""
import json
import os
from datetime import datetime, timedelta, timezone

from config import OUTPUT_DIR, YOUTUBE_CLIENT_SECRET, YOUTUBE_TOKEN_FILE
from services.errors import PipelineError

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
REDIRECT_URI = "http://127.0.0.1:5000/api/youtube/callback"
_pending_flows = {}


def _libs():
    try:
        from google_auth_oauthlib.flow import Flow
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
        from googleapiclient.errors import HttpError
        return Flow, Credentials, Request, build, MediaFileUpload, HttpError
    except ImportError:
        raise PipelineError("YOUTUBE_LIBS_MISSING", "Google API libraries are not installed.",
                            "Run: pip install google-api-python-client google-auth-oauthlib google-auth-httplib2")


def _credentials():
    _, Credentials, Request, *_ = _libs()
    if not YOUTUBE_TOKEN_FILE.exists():
        return None
    try:
        creds = Credentials.from_authorized_user_file(str(YOUTUBE_TOKEN_FILE), SCOPES)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            YOUTUBE_TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
        return creds if creds.valid else None
    except Exception:
        return None


def status():
    configured = YOUTUBE_CLIENT_SECRET.exists()
    try:
        connected = bool(configured and _credentials())
        libs = True
    except PipelineError:
        connected, libs = False, False
    return {"libraries_installed": libs, "client_secret_found": configured, "connected": connected,
            "redirect_uri": REDIRECT_URI}


def start_auth():
    Flow, *_ = _libs()
    if not YOUTUBE_CLIENT_SECRET.exists():
        raise PipelineError("YOUTUBE_NOT_CONFIGURED", "client_secret.json was not found.",
                            "Follow the 'YouTube upload (optional)' section of the README.")
    flow = Flow.from_client_secrets_file(str(YOUTUBE_CLIENT_SECRET), scopes=SCOPES, redirect_uri=REDIRECT_URI)
    url, state = flow.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true")
    _pending_flows[state] = flow
    return url


def finish_auth(state, full_callback_url):
    flow = _pending_flows.pop(state, None)
    if flow is None:
        raise PipelineError("YOUTUBE_AUTH_FAILED", "Login session expired. Please try connecting again.")
    os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")   # we run on http://127.0.0.1
    flow.fetch_token(authorization_response=full_callback_url.replace("https://", "http://", 1))
    YOUTUBE_TOKEN_FILE.write_text(flow.credentials.to_json(), encoding="utf-8")


def disconnect():
    YOUTUBE_TOKEN_FILE.unlink(missing_ok=True)


def _publish_at(schedule):
    """Convert an ISO date-time from the browser into YouTube's UTC format. '' = no schedule."""
    if not schedule:
        return None
    try:
        dt = datetime.fromisoformat(schedule.replace("Z", "+00:00"))
    except ValueError:
        raise PipelineError("INVALID_INPUT", "Schedule time is not a valid date.")
    if dt.tzinfo is None:
        dt = dt.astimezone()
    dt = dt.astimezone(timezone.utc)
    if dt < datetime.now(timezone.utc) + timedelta(minutes=5):
        raise PipelineError("INVALID_INPUT", "Schedule time must be at least 5 minutes in the future.")
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def upload(filename, title, description, tags, privacy, schedule):
    _, _, _, build, MediaFileUpload, HttpError = _libs()
    path = OUTPUT_DIR / filename
    if not path.is_file():
        raise PipelineError("NOT_FOUND", "Video file not found.")
    creds = _credentials()
    if not creds:
        raise PipelineError("YOUTUBE_NOT_CONNECTED", "Not connected to YouTube.", "Click 'Connect YouTube' in Settings.")
    publish_at = _publish_at(schedule)
    status_body = {"privacyStatus": "private" if publish_at else privacy, "selfDeclaredMadeForKids": False}
    if publish_at:
        status_body["publishAt"] = publish_at   # scheduled uploads must start as private
    body = {"snippet": {"title": title[:100], "description": description[:4900], "tags": tags[:15],
                        "categoryId": "22"}, "status": status_body}
    try:
        youtube = build("youtube", "v3", credentials=creds)
        request = youtube.videos().insert(part="snippet,status", body=body,
                                          media_body=MediaFileUpload(str(path), mimetype="video/mp4",
                                                                     resumable=True, chunksize=4 * 1024 * 1024))
        response = None
        while response is None:
            _, response = request.next_chunk()
    except HttpError as exc:
        try:
            detail = json.loads(exc.content.decode()).get("error", {}).get("message", str(exc))
        except Exception:
            detail = str(exc)
        raise PipelineError("YOUTUBE_UPLOAD_FAILED", f"YouTube rejected the upload: {detail}")
    video_id = response.get("id")
    return {"video_id": video_id, "url": f"https://youtube.com/watch?v={video_id}",
            "privacy": status_body["privacyStatus"], "scheduled_for": publish_at}
