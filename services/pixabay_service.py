"""
services/pixabay_service.py
Finds and downloads stock footage from the Pixabay Video API.
Clips are chosen at random from the results, and clips used recently are avoided
so every generation looks different.
"""
import json
import random
from pathlib import Path

import requests

from config import USED_CLIPS_FILE
from services.errors import PipelineError
from utils.video_utils import has_stream, probe

API_URL = "https://pixabay.com/api/videos/"
MAX_DOWNLOAD_BYTES = 60 * 1024 * 1024
FALLBACK_WORDS = {"how", "to", "the", "a", "an", "of", "and", "for", "in", "on", "with", "is", "are", "why", "what"}


def _load_used():
    try:
        return json.loads(USED_CLIPS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save_used(ids):
    try:
        USED_CLIPS_FILE.write_text(json.dumps(ids[-40:]), encoding="utf-8")
    except OSError:
        pass


def search_videos(api_key, query, per_page=20):
    """One Pixabay search. Returns a list of candidate dicts."""
    if not api_key:
        raise PipelineError("PIXABAY_KEY_MISSING", "Pixabay API key is missing.",
                            "Add PIXABAY_API_KEY to your .env file and restart the app (README step 11).")
    try:
        resp = requests.get(API_URL, params={"key": api_key, "q": query, "per_page": per_page,
                                             "safesearch": "true", "video_type": "film"}, timeout=20)
    except requests.exceptions.RequestException as exc:
        raise PipelineError("PIXABAY_UNREACHABLE", f"Could not reach Pixabay: {exc}",
                            "Check your internet connection.")
    if resp.status_code in (400, 401, 403):
        raise PipelineError("PIXABAY_KEY_INVALID", "Pixabay rejected the API key.",
                            "Copy the key again from pixabay.com/api/docs and update your .env file.")
    if resp.status_code == 429:
        raise PipelineError("PIXABAY_RATE_LIMIT", "Pixabay rate limit reached (100 requests/minute).",
                            "Wait a minute and try again.")
    if resp.status_code != 200:
        raise PipelineError("PIXABAY_ERROR", f"Pixabay error {resp.status_code}.")
    try:
        hits = resp.json().get("hits", [])
    except ValueError:
        raise PipelineError("PIXABAY_ERROR", "Pixabay returned an invalid response.")

    results = []
    for hit in hits:
        renditions = hit.get("videos", {})
        chosen = None
        for name in ("large", "medium", "small", "tiny"):
            r = renditions.get(name) or {}
            if r.get("url") and (not r.get("size") or r["size"] <= MAX_DOWNLOAD_BYTES):
                chosen = r
                break
        if not chosen or hit.get("duration", 0) < 3:
            continue
        results.append({"id": hit["id"], "url": chosen["url"], "duration": hit.get("duration", 0),
                        "width": chosen.get("width", 0), "height": chosen.get("height", 0),
                        "tags": hit.get("tags", ""), "query": query,
                        "portrait": chosen.get("height", 0) > chosen.get("width", 0)})
    return results


def select_clips(api_key, keywords, topic, count, log):
    """Search every keyword, then pick `count` different clips (round-robin over keywords)."""
    used = _load_used()
    queries = list(dict.fromkeys(keywords))[:8]
    random.shuffle(queries)
    pools = {}
    for q in queries:
        found = search_videos(api_key, q)
        log(f"Search '{q}': {len(found)} result(s)")
        if found:
            pools[q] = found
    if len(pools) == 0:
        topic_words = [w for w in topic.lower().split() if w not in FALLBACK_WORDS]
        for q in (" ".join(topic_words[:2]), topic_words[0] if topic_words else ""):
            if q:
                found = search_videos(api_key, q)
                log(f"Fallback search '{q}': {len(found)} result(s)")
                if found:
                    pools[q] = found
                    break
    if not pools:
        raise PipelineError("NO_CLIPS", "Pixabay found no stock videos for this topic.",
                            "Try a more general topic (for example 'saving money').")

    chosen, seen = [], set()
    for pool in pools.values():
        # best candidates first: unused, portrait; shuffled inside each group for variety
        random.shuffle(pool)
        pool.sort(key=lambda c: (c["id"] in used, not c["portrait"]))
    rounds = 0
    while len(chosen) < count and rounds < 12:
        progressed = False
        for pool in pools.values():
            if len(chosen) >= count:
                break
            pick = next((c for c in pool[:6] if c["id"] not in seen), None) or \
                   next((c for c in pool if c["id"] not in seen), None)
            if pick:
                seen.add(pick["id"])
                chosen.append(pick)
                progressed = True
        if not progressed:
            break
        rounds += 1
    if len(chosen) < 2:
        raise PipelineError("NO_CLIPS", "Fewer than 2 usable stock clips were found.",
                            "Try a more general topic.")
    _save_used(used + [c["id"] for c in chosen])
    return chosen


def download_clip(clip, dest):
    """Download one clip and verify that it is a real, playable video."""
    dest = Path(dest)
    try:
        with requests.get(clip["url"], stream=True, timeout=60) as resp:
            if resp.status_code != 200:
                raise PipelineError("DOWNLOAD_FAILED", f"Download failed (HTTP {resp.status_code}).")
            size = 0
            with open(dest, "wb") as fh:
                for block in resp.iter_content(chunk_size=256 * 1024):
                    size += len(block)
                    if size > MAX_DOWNLOAD_BYTES * 1.5:
                        raise PipelineError("DOWNLOAD_FAILED", "Clip is too large.")
                    fh.write(block)
    except requests.exceptions.RequestException as exc:
        raise PipelineError("DOWNLOAD_FAILED", f"Download error: {exc}")
    if dest.stat().st_size < 10_000:
        raise PipelineError("DOWNLOAD_FAILED", "Downloaded file is too small to be a video.")
    info = probe(dest)
    if not has_stream(info, "video"):
        raise PipelineError("INVALID_MEDIA", "Downloaded file contains no video stream.")
    return float(info["format"].get("duration", clip["duration"]))
