"""
services/tts/piper_tts.py
Local text-to-speech with Piper (https://github.com/OHF-Voice/piper1-gpl).
We call Piper as a command-line program so no Python API details can break.
"""
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

from config import VOICES_DIR, env
from services.errors import PipelineError


def list_voices():
    """All voice models (.onnx) found in the voices folder."""
    voices = []
    if VOICES_DIR.exists():
        for onnx in sorted(VOICES_DIR.rglob("*.onnx")):
            voices.append({"name": onnx.stem, "path": str(onnx)})
    return voices


def resolve_model(settings):
    """Pick the voice file: explicit path > chosen voice > .env path > first voice in folder."""
    candidates = [settings.get("piper_model_path"), settings.get("piper_voice"), env("PIPER_MODEL_PATH")]
    for candidate in candidates:
        if candidate:
            path = Path(candidate).expanduser()
            if not path.exists():
                raise PipelineError("PIPER_MODEL_MISSING", f"Piper voice file not found: {candidate}",
                                    "Check the path in Settings > Voice, or download a voice (README step 9).")
            return path
    voices = list_voices()
    if voices:
        return Path(voices[0]["path"])
    raise PipelineError("PIPER_MODEL_MISSING", "No Piper voice model was found.",
                        f"Download a .onnx voice (and its .onnx.json) into {VOICES_DIR} (README step 9).")


def _command():
    if importlib.util.find_spec("piper") is not None:
        return [sys.executable, "-m", "piper"]
    exe = shutil.which("piper")
    if exe:
        return [exe]
    raise PipelineError("PIPER_MISSING", "Piper TTS is not installed.",
                        "Run: pip install piper-tts   (inside your activated virtual environment)")


def check_ready(settings):
    """Raise PipelineError early if Piper or the voice is missing."""
    _command()
    model = resolve_model(settings)
    if not Path(str(model) + ".json").exists():
        raise PipelineError("PIPER_MODEL_MISSING", f"Voice config file missing: {model.name}.json",
                            "Each voice needs BOTH the .onnx and .onnx.json files in the same folder.")
    return model


def synthesize(text, out_wav, model_path):
    """Turn one piece of text into a WAV file."""
    cmd = _command() + ["--model", str(model_path), "--output_file", str(out_wav)]
    try:
        res = subprocess.run(cmd, input=text, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=300)
    except subprocess.TimeoutExpired:
        raise PipelineError("AUDIO_FAILED", "Piper took too long to generate audio.")
    except OSError as exc:
        raise PipelineError("PIPER_MISSING", f"Could not start Piper: {exc}")
    if res.returncode != 0 or not Path(out_wav).exists() or Path(out_wav).stat().st_size < 1000:
        raise PipelineError("AUDIO_FAILED", "Piper failed to generate audio.", (res.stderr or "")[-400:])
