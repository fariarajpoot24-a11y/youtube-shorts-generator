"""
services/pipeline.py
The complete generation workflow. It runs in a background thread and reports every real
step to the Job object, which the dashboard polls. Nothing here is simulated.
"""
import json
import shutil
import time
import traceback
from pathlib import Path

from config import OUTPUT_DIR, TEMP_DIR, ensure_directories, pixabay_key
from services import audio_service, ollama_service, pixabay_service, video_service
from services.errors import PipelineError
from utils import caption_utils
from utils.video_utils import check_ffmpeg, get_duration


def run_job(job, topic, settings):
    """Entry point for the worker thread."""
    work_dir = TEMP_DIR / job.id
    failed = False
    try:
        job.status = "running"
        _run(job, topic, settings, work_dir)
        job.status = "completed"
        job.set_progress(100)
    except PipelineError as exc:
        failed = True
        job.status = "failed"
        job.error = exc.to_dict()
        job.log(f"ERROR [{exc.code}]: {exc.message}", "error")
        if exc.hint:
            job.log(f"How to fix: {exc.hint}", "error")
    except Exception as exc:  # unexpected bug: show it instead of dying silently
        failed = True
        job.status = "failed"
        job.error = {"code": "UNEXPECTED", "message": f"Unexpected error: {exc}", "hint": ""}
        job.log(f"ERROR [UNEXPECTED]: {exc}", "error")
        job.log(traceback.format_exc(limit=4), "error")
    finally:
        job.finished = time.time()
        if not failed:  # keep files of failed jobs for debugging; 'Clear Cache' removes them
            shutil.rmtree(work_dir, ignore_errors=True)


def _run(job, topic, settings, work_dir):
    log = job.log
    ensure_directories()

    # ---- 1. Initializing -------------------------------------------------------------
    job.set_stage(0, 1)
    work_dir.mkdir(parents=True, exist_ok=True)
    check_ffmpeg()
    log("FFmpeg found (xfade + subtitles supported).")
    api_key = pixabay_key()
    if not api_key:
        raise PipelineError("PIXABAY_KEY_MISSING", "Pixabay API key is missing.",
                            "Add PIXABAY_API_KEY to your .env file and restart the app (README step 11).")
    audio_service.check_ready(settings)
    log(f"Voice engine ready: {settings['tts_engine']}.")
    width, height = video_service.target_size(settings["aspect_ratio"])
    log(f"Topic: \"{topic}\" | Output: {width}x{height} | Quality: {settings['quality']}")
    job.set_progress(5)

    # ---- 2. Connect to Ollama --------------------------------------------------------
    job.set_stage(1)
    models = ollama_service.list_models(settings["ollama_url"])
    if not ollama_service.model_installed(settings["ollama_model"], models):
        raise PipelineError("OLLAMA_MODEL_MISSING", f"Ollama model '{settings['ollama_model']}' is not installed.",
                            f"Run: ollama pull {settings['ollama_model']}")
    log(f"Connected to Ollama. Model '{settings['ollama_model']}' is available.")
    job.set_progress(10)

    # ---- 3. Script -------------------------------------------------------------------
    job.set_stage(2)
    data = ollama_service.generate_script(settings["ollama_url"], settings["ollama_model"], topic, log)
    job.set_progress(30)

    # ---- 4. Metadata -----------------------------------------------------------------
    job.set_stage(3)
    meta = ollama_service.build_metadata(data)
    log(f"Title: {meta['title']}")
    log(f"Tags: {', '.join(meta['tags'])}")
    log(f"Visual keywords: {', '.join(data['keywords'])}")
    job.result = {"topic": topic, "script": data["script"], "title": meta["title"],
                  "description": meta["description"], "tags": meta["tags"], "keywords": data["keywords"]}
    job.set_progress(35)

    # ---- 5. Voiceover ----------------------------------------------------------------
    job.set_stage(4)
    voice = audio_service.generate_voiceover(data["script"], settings, work_dir, job.id, log)
    duration = voice["duration"]
    log(f"Voiceover ready: {duration:.1f} seconds.")
    if duration < 20 or duration > 58:
        log(f"Note: a Short is best between 30 and 45 seconds (this one is {duration:.0f}s).", "warn")
    job.set_progress(50)

    # ---- 6. Search Pixabay -----------------------------------------------------------
    job.set_stage(5)
    total = duration + video_service.TAIL_SECONDS
    count = video_service.plan_clips(total)
    clips = pixabay_service.select_clips(api_key, data["keywords"], topic, count, log)
    log(f"Selected {len(clips)} clip(s).")
    job.set_progress(58)

    # ---- 7. Download -----------------------------------------------------------------
    job.set_stage(6)
    usable = []
    for i, clip in enumerate(clips, 1):
        dest = work_dir / f"clip_{i:02d}.mp4"
        try:
            clip["file_duration"] = pixabay_service.download_clip(clip, dest)
        except PipelineError as exc:
            log(f"Skipping clip {clip['id']}: {exc.message}", "warn")
            continue
        clip["path"] = str(dest)
        usable.append(clip)
        log(f"Downloaded clip {i}/{len(clips)} (Pixabay #{clip['id']}, {dest.stat().st_size / 1e6:.1f} MB)")
        job.set_progress(58 + 12 * i / len(clips))
    if len(usable) < 2:
        raise PipelineError("NO_CLIPS", "Fewer than 2 stock clips could be downloaded.", "Check your internet connection and try again.")

    # ---- 8. Process clips ------------------------------------------------------------
    job.set_stage(7)
    n = len(usable)
    td = settings["transition_duration"] if settings["transition"] != "none" else 0.0
    seg_len = (total + (n - 1) * td) / n
    if seg_len < td * 2 + 0.5:
        raise PipelineError("INVALID_INPUT", "Transition duration is too long for this video.", "Use a shorter transition.")
    log(f"Each clip will run {seg_len:.1f}s with {settings['transition']} transitions.")
    segments = video_service.normalize_clips(
        usable, seg_len, width, height, settings["quality"], work_dir,
        lambda f: job.set_progress(70 + 10 * f), log)

    # ---- 9. Captions -----------------------------------------------------------------
    job.set_stage(8)
    chunks = caption_utils.build_chunks(voice["sentences"])
    caption_utils.write_ass(work_dir / "captions.ass", chunks, settings, width, height)
    log(f"Created {len(chunks)} timed captions ({settings['caption_animation']} animation, font {settings['caption_font']}).")
    job.set_progress(85)

    # ---- 10. Render ------------------------------------------------------------------
    job.set_stage(9)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    filename = f"short_{stamp}_{job.id[:6]}.mp4"
    out_path = OUTPUT_DIR / filename
    last = {"p": -1}

    def on_render(frac):
        pct = int(frac * 100)
        if pct >= last["p"] + 10:
            last["p"] = pct
            log(f"Rendering... {pct}%")
        job.set_progress(85 + 13 * frac)

    try:
        video_service.render_final(segments, seg_len, voice["path"], total, settings, width, height,
                                   work_dir, str(out_path), on_render)
        final_duration = video_service.validate_output(out_path, total, width, height)
    except PipelineError:
        out_path.unlink(missing_ok=True)
        raise

    size_mb = out_path.stat().st_size / 1e6
    log(f"Validated MP4: {width}x{height}, H.264 + AAC, {final_duration:.1f}s, {size_mb:.1f} MB")

    meta_record = dict(job.result, filename=filename, duration=round(final_duration, 2),
                       width=width, height=height, size=out_path.stat().st_size,
                       created=time.strftime("%Y-%m-%d %H:%M:%S"),
                       clips=[c["id"] for c in usable])
    (OUTPUT_DIR / (filename[:-4] + ".json")).write_text(json.dumps(meta_record, indent=2), encoding="utf-8")

    # ---- 11. Done --------------------------------------------------------------------
    job.set_stage(10, 100)
    job.result = meta_record
    job.output_filename = filename
    log("Generation completed.", "success")
