"""
services/video_service.py
The FFmpeg rendering pipeline:
  1. every stock clip is cropped/scaled to the target size (default 1080x1920) and trimmed
  2. clips are joined with xfade transitions
  3. the voiceover is added and the ASS captions are burned in
  4. the MP4 (H.264 + AAC) is validated with ffprobe
"""
import random
from pathlib import Path

from config import ASPECT_RATIOS, QUALITY_PRESETS, RANDOM_TRANSITION_POOL
from services.errors import PipelineError
from utils.video_utils import get_duration, has_stream, probe, run_ffmpeg

FPS = 30
TAIL_SECONDS = 0.6   # video keeps playing briefly after the last word


def plan_clips(total, wanted_max=6):
    """How many clips to use: 2-6, each at least ~3.5 s long."""
    return max(2, min(wanted_max, round(total / 6)))


def normalize_clips(clips, seg_len, width, height, quality, work_dir, on_progress, log):
    """Crop to the target aspect ratio, scale to size and trim each clip to `seg_len` seconds."""
    q = QUALITY_PRESETS[quality]
    vf = (f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
          f"crop={width}:{height},setsar=1,fps={FPS},format=yuv420p")
    outputs = []
    for i, clip in enumerate(clips):
        out = Path(work_dir) / f"segment_{i:02d}.mp4"
        src_dur = clip["file_duration"]
        args = []
        if src_dur > seg_len + 1.0:   # start at a random point for variety
            args += ["-ss", f"{random.uniform(0, src_dur - seg_len - 0.5):.2f}"]
        else:                         # clip is shorter than needed: loop it
            args += ["-stream_loop", "-1"]
        args += ["-i", clip["path"], "-t", f"{seg_len:.3f}", "-vf", vf, "-an",
                 "-c:v", "libx264", "-preset", q["preset"], "-crf", q["crf"], "-pix_fmt", "yuv420p", out]
        run_ffmpeg(args, cwd=work_dir, total_seconds=seg_len)
        if not out.exists() or out.stat().st_size < 1000:
            raise PipelineError("RENDER_FAILED", f"Could not process clip {i + 1}.")
        outputs.append(out)
        log(f"Processed clip {i + 1}/{len(clips)}")
        on_progress((i + 1) / len(clips))
    return outputs


def render_final(segments, seg_len, audio_path, total, settings, width, height, work_dir, out_path, on_progress):
    """Join segments with transitions, mix in the voiceover, burn captions (captions.ass)."""
    q = QUALITY_PRESETS[settings["quality"]]
    n = len(segments)
    td = settings["transition_duration"]
    style = settings["transition"]
    inputs = []
    for seg in segments:
        inputs += ["-i", seg]
    inputs += ["-i", audio_path]

    if style == "none" or n == 1:
        joined = "".join(f"[{i}:v]" for i in range(n)) + f"concat=n={n}:v=1:a=0[vj]"
        chain = joined
    else:
        parts, prev = [], "[0:v]"
        for i in range(1, n):
            name = random.choice(RANDOM_TRANSITION_POOL) if style == "random" else style
            offset = i * (seg_len - td)
            label = f"[v{i}]"
            parts.append(f"{prev}[{i}:v]xfade=transition={name}:duration={td:.3f}:offset={offset:.3f}{label}")
            prev = label
        parts.append(f"{prev}null[vj]")
        chain = ";".join(parts)
    # captions.ass is referenced RELATIVE to the working directory (avoids Windows drive-letter escaping)
    chain += f";[vj]ass=captions.ass[vout];[{n}:a]apad[aout]"

    args = inputs + ["-filter_complex", chain, "-map", "[vout]", "-map", "[aout]",
                     "-c:v", "libx264", "-preset", q["preset"], "-crf", q["crf"], "-pix_fmt", "yuv420p",
                     "-r", FPS, "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}",
                     "-movflags", "+faststart", out_path]
    run_ffmpeg(args, cwd=work_dir, total_seconds=total, on_progress=on_progress)


def validate_output(path, expected_duration, width, height):
    """Never report success unless the MP4 exists, is H.264 + AAC, and has the right size/length."""
    path = Path(path)
    if not path.exists() or path.stat().st_size < 50_000:
        raise PipelineError("RENDER_FAILED", "The final video file was not created.")
    info = probe(path)
    video = next((s for s in info["streams"] if s.get("codec_type") == "video"), None)
    if not video or not has_stream(info, "audio"):
        raise PipelineError("RENDER_FAILED", "The rendered video is missing its video or audio track.")
    if video.get("codec_name") != "h264":
        raise PipelineError("RENDER_FAILED", f"Unexpected video codec: {video.get('codec_name')}")
    if (video.get("width"), video.get("height")) != (width, height):
        raise PipelineError("RENDER_FAILED", f"Unexpected video size {video.get('width')}x{video.get('height')}.")
    duration = float(info["format"]["duration"])
    if abs(duration - expected_duration) > 1.5:
        raise PipelineError("RENDER_FAILED", f"Video length {duration:.1f}s does not match the voiceover.")
    return duration


def target_size(aspect_ratio):
    return ASPECT_RATIOS[aspect_ratio]
