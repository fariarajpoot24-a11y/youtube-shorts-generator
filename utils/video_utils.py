"""
utils/video_utils.py
Small helpers around FFmpeg / FFprobe: locating them, probing files, running
commands safely (no shell) with live progress, and measuring folder sizes.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

from config import env
from services.errors import PipelineError


def find_ffmpeg():
    path = env("FFMPEG_PATH") or shutil.which("ffmpeg")
    return path or None


def find_ffprobe():
    path = env("FFPROBE_PATH") or shutil.which("ffprobe")
    if not path:
        ff = find_ffmpeg()  # ffprobe normally sits next to ffmpeg
        if ff:
            candidate = Path(ff).with_name("ffprobe.exe" if ff.lower().endswith(".exe") else "ffprobe")
            if candidate.exists():
                path = str(candidate)
    return path or None


def check_ffmpeg():
    """Verify FFmpeg is installed AND has the filters we need. Raises PipelineError."""
    ffmpeg, ffprobe = find_ffmpeg(), find_ffprobe()
    if not ffmpeg or not ffprobe:
        raise PipelineError(
            "FFMPEG_MISSING", "FFmpeg (or FFprobe) was not found.",
            "Install FFmpeg and make sure 'ffmpeg -version' works in a new PowerShell window (see README step 6).")
    try:
        out = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True,
                             text=True, timeout=30, errors="replace").stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise PipelineError("FFMPEG_MISSING", f"Could not run FFmpeg: {exc}")
    if not re.search(r"\sxfade\s", out):
        raise PipelineError("FFMPEG_TOO_OLD", "Your FFmpeg has no 'xfade' filter.",
                            "Install FFmpeg 5.0 or newer (the 'full' build from gyan.dev).")
    if not re.search(r"\sass\s", out):
        raise PipelineError("FFMPEG_NO_LIBASS", "Your FFmpeg was built without subtitle (libass) support.",
                            "Install the 'full' build of FFmpeg from gyan.dev.")
    return ffmpeg, ffprobe


def probe(path):
    """Return ffprobe's JSON (streams + format) for a media file, or raise PipelineError."""
    ffprobe = find_ffprobe()
    if not ffprobe:
        raise PipelineError("FFMPEG_MISSING", "FFprobe was not found.")
    try:
        res = subprocess.run(
            [ffprobe, "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
            capture_output=True, text=True, timeout=60, errors="replace")
        if res.returncode != 0:
            raise PipelineError("INVALID_MEDIA", f"Invalid media file: {Path(path).name}", res.stderr.strip()[-300:])
        return json.loads(res.stdout or "{}")
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        raise PipelineError("INVALID_MEDIA", f"Could not read media file {Path(path).name}: {exc}")


def get_duration(path):
    info = probe(path)
    try:
        return float(info["format"]["duration"])
    except (KeyError, TypeError, ValueError):
        raise PipelineError("INVALID_MEDIA", f"Could not read the duration of {Path(path).name}")


def has_stream(info, kind):
    return any(s.get("codec_type") == kind for s in info.get("streams", []))


def run_ffmpeg(args, cwd=None, total_seconds=None, on_progress=None, timeout=1800):
    """
    Run ffmpeg with an argument list (never through a shell).
    Parses '-progress' output so callers get real progress (0..1).
    Raises PipelineError with FFmpeg's own error text on failure.
    """
    ffmpeg = find_ffmpeg()
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-progress", "pipe:1", "-nostats"] + [str(a) for a in args]
    try:
        proc = subprocess.Popen(cmd, cwd=str(cwd) if cwd else None, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, errors="replace")
    except OSError as exc:
        raise PipelineError("FFMPEG_MISSING", f"Could not start FFmpeg: {exc}")
    tail = []
    try:
        for line in proc.stdout:
            line = line.strip()
            if line.startswith(("out_time_us=", "out_time_ms=")):
                try:
                    micro = int(line.split("=", 1)[1])
                except ValueError:
                    continue
                if on_progress and total_seconds and micro > 0:
                    on_progress(min(1.0, (micro / 1_000_000) / total_seconds))
            elif "=" not in line or line.startswith("Error"):
                tail.append(line)
                tail = tail[-15:]
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        raise PipelineError("RENDER_FAILED", "FFmpeg timed out.")
    if proc.returncode != 0:
        raise PipelineError("RENDER_FAILED", "FFmpeg failed: " + " | ".join(t for t in tail if t)[-600:])


def dir_size(path):
    total = 0
    path = Path(path)
    if path.exists():
        for p in path.rglob("*"):
            try:
                if p.is_file():
                    total += p.stat().st_size
            except OSError:
                pass
    return total


def human_size(num):
    num = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024
