"""
services/audio_service.py
Creates the voiceover. The script is voiced SENTENCE BY SENTENCE, so we know the exact
start/end time of every sentence. That is what keeps captions in sync with the audio.
"""
import time
from pathlib import Path

from config import AUDIO_DIR, elevenlabs_key
from services.errors import PipelineError
from services.tts import piper_tts, elevenlabs_tts
from utils.caption_utils import split_sentences
from utils.video_utils import get_duration, run_ffmpeg


def check_ready(settings):
    """Fail fast (before the slow steps) when the chosen voice engine is not usable."""
    if settings["tts_engine"] == "piper":
        piper_tts.check_ready(settings)
    else:
        if not (settings.get("elevenlabs_api_key") or elevenlabs_key()):
            raise PipelineError("ELEVENLABS_KEY_MISSING", "ElevenLabs API key is missing.",
                                "Add it in Settings > Voice, or switch the engine to Piper.")


def generate_voiceover(script, settings, work_dir, job_id, log):
    """
    Returns {"path", "duration", "sentences": [{"text", "start", "end"}]}.
    """
    sentences = split_sentences(script)
    if not sentences:
        raise PipelineError("AUDIO_FAILED", "The script has no speakable text.")
    work_dir = Path(work_dir)
    pieces, durations = [], []
    engine = settings["tts_engine"]

    if engine == "piper":
        model = piper_tts.resolve_model(settings)
        log(f"Using Piper voice: {model.name}")
    else:
        api_key = settings.get("elevenlabs_api_key") or elevenlabs_key()
        log("Using ElevenLabs voice (optional cloud engine).")

    for i, sentence in enumerate(sentences, 1):
        piece = work_dir / (f"voice_{i:02d}." + ("wav" if engine == "piper" else "mp3"))
        if engine == "piper":
            piper_tts.synthesize(sentence, piece, model)
        else:
            elevenlabs_tts.synthesize(sentence, piece, api_key, settings["elevenlabs_voice_id"])
        durations.append(get_duration(piece))
        pieces.append(piece)
        log(f"Voiced sentence {i}/{len(sentences)} ({durations[-1]:.1f}s)")

    # Join all pieces into one WAV with a short pause between sentences.
    out_path = AUDIO_DIR / f"voice_{job_id}_{int(time.time())}.wav"
    pause = 0.12
    args = []
    for piece in pieces:
        args += ["-i", piece]
    chain = "".join(f"[{i}:a]aresample=44100,aformat=channel_layouts=mono,apad=pad_dur={pause}[a{i}];"
                    for i in range(len(pieces)))
    chain += "".join(f"[a{i}]" for i in range(len(pieces))) + f"concat=n={len(pieces)}:v=0:a=1[out]"
    try:
        run_ffmpeg(args + ["-filter_complex", chain, "-map", "[out]", "-c:a", "pcm_s16le", out_path], cwd=work_dir)
    except PipelineError as exc:
        raise PipelineError("AUDIO_FAILED", "Could not join the voiceover pieces.", exc.message)
    if not out_path.exists() or out_path.stat().st_size < 1000:
        raise PipelineError("AUDIO_FAILED", "The voiceover file was not created.")

    total = get_duration(out_path)
    # Sentence timings (each padded by the pause), scaled to the measured total.
    padded = [d + pause for d in durations]
    scale = total / sum(padded) if sum(padded) else 1.0
    timings, cursor = [], 0.0
    for sentence, d in zip(sentences, padded):
        end = cursor + d * scale
        timings.append({"text": sentence, "start": round(cursor, 3), "end": round(end - pause * scale, 3)})
        cursor = end
    return {"path": str(out_path), "duration": total, "sentences": timings}
