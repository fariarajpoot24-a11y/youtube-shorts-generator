"""
tests/test_render.py
Checks the FFmpeg half of the pipeline WITHOUT Ollama/Piper/Pixabay: it builds tiny test
clips and a test tone with FFmpeg itself, then runs the real render + validation code.
Run:  python tests/test_render.py [animation]
"""
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import default_settings
from services import video_service
from utils import caption_utils
from utils.video_utils import check_ffmpeg, find_ffmpeg, get_duration
from utils.validation import validate_settings


def main(animation="pop"):
    check_ffmpeg()
    work = Path(tempfile.mkdtemp())
    clips = []
    for i, (src, size) in enumerate([("testsrc2", "1280x720"), ("smptebars", "1920x1080"), ("mandelbrot", "720x1280")]):
        p = work / f"clip{i}.mp4"
        subprocess.run([find_ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"{src}=size={size}:rate=30",
                        "-t", "6", "-pix_fmt", "yuv420p", str(p)], check=True)
        clips.append({"path": str(p), "file_duration": 6.0})
    audio = work / "voice.wav"
    subprocess.run([find_ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=14",
                    str(audio)], check=True)

    settings = validate_settings({"caption_animation": animation, "transition": "random"})
    w, h = video_service.target_size(settings["aspect_ratio"])
    sentences = [
        {"text": "Did you know most people never save money?", "start": 0.0, "end": 4.0},
        {"text": "Here is the simple trick that changes everything for good.", "start": 4.2, "end": 9.0},
        {"text": "Follow for more tips!", "start": 9.2, "end": 13.5},
    ]
    total = 14 + video_service.TAIL_SECONDS
    n = len(clips)
    td = settings["transition_duration"]
    seg = (total + (n - 1) * td) / n
    segs = video_service.normalize_clips(clips, seg, w, h, "low", work, lambda f: None, print)
    caption_utils.write_ass(work / "captions.ass", caption_utils.build_chunks(sentences), settings, w, h)
    out = work / "out.mp4"
    video_service.render_final(segs, seg, str(audio), total, settings, w, h, work, str(out), lambda f: None)
    dur = video_service.validate_output(out, total, w, h)
    print(f"OK: {out} ({dur:.2f}s, {w}x{h})")
    return out


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "pop")
