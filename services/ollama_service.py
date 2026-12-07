"""
services/ollama_service.py
Talks to the local Ollama server: connection test + script/metadata generation.
The model is asked for JSON, and the answer is validated before the pipeline continues.
"""
import json
import re

import requests

from services.errors import PipelineError

MIN_WORDS, MAX_WORDS = 70, 120   # ~30-45 s of narration at a natural pace


def _base(url):
    return url.rstrip("/")


def list_models(base_url):
    """Return installed model names. Raises PipelineError if Ollama is unreachable."""
    try:
        resp = requests.get(f"{_base(base_url)}/api/tags", timeout=8)
        resp.raise_for_status()
    except requests.exceptions.ConnectionError:
        raise PipelineError("OLLAMA_UNAVAILABLE", f"Cannot connect to Ollama at {base_url}.",
                            "Start Ollama (open the Ollama app or run 'ollama serve') and try again.")
    except requests.exceptions.Timeout:
        raise PipelineError("OLLAMA_UNAVAILABLE", "Ollama did not respond in time.")
    except requests.exceptions.RequestException as exc:
        raise PipelineError("OLLAMA_UNAVAILABLE", f"Ollama returned an error: {exc}")
    try:
        return [m.get("name", "") for m in resp.json().get("models", [])]
    except ValueError:
        raise PipelineError("OLLAMA_UNAVAILABLE", "That URL is not an Ollama server (invalid response).")


def model_installed(model, installed):
    wanted = model if ":" in model else model + ":latest"
    return any(name == model or name == wanted or name.split(":")[0] == model for name in installed)


def test_connection(base_url, model):
    """Used by the Settings 'Test connection' button."""
    models = list_models(base_url)
    ok = model_installed(model, models)
    return {"connected": True, "models": models, "model_found": ok,
            "message": f"Connected. Model '{model}' is installed." if ok else
            f"Connected, but model '{model}' is not installed. Run: ollama pull {model}"}


PROMPT = """You are a professional YouTube Shorts scriptwriter.
Write a Short about this topic: "{topic}"

Rules for the narration script:
- Between {lo} and {hi} words (about 30-45 seconds when spoken). Count carefully.
- First sentence is a strong hook that grabs attention. No greetings, no "welcome", no introductions.
- Simple spoken language, short sentences, one idea per sentence.
- Keep the viewer curious, then end with a short call to action (for example: follow for more).
- Plain sentences only: no emojis, no hashtags, no stage directions, no headings, no bullet points.

Return ONLY a JSON object with exactly these keys:
{{
  "title": "catchy video title, max 80 characters",
  "description": "2-3 sentence YouTube description",
  "tags": ["8 to 12 relevant tags without the # symbol"],
  "script": "the complete narration as one paragraph",
  "keywords": ["5 to 8 short English search phrases (1-2 words each) for stock video footage that visually matches the script, e.g. 'laptop typing', 'city traffic'"]
}}"""


def _extract_json(text):
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except ValueError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


def _clean_script(script):
    script = re.sub(r"[*#_`\[\]{}<>]", "", script)
    script = re.sub(r"[^\x00-\u2fff]", "", script)      # strip emojis / symbols outside the BMP
    script = re.sub(r"\([^)]*\)", "", script)           # stage directions in brackets
    return re.sub(r"\s+", " ", script).strip()


def _validate(data):
    """Check structure and normalise values. Returns a clean dict or raises ValueError."""
    if not isinstance(data, dict):
        raise ValueError("The model did not return a JSON object.")
    title = str(data.get("title", "")).strip().strip('"')
    description = str(data.get("description", "")).strip()
    script = _clean_script(str(data.get("script", "")))
    tags = data.get("tags") or []
    keywords = data.get("keywords") or []
    if isinstance(tags, str):
        tags = [t for t in re.split(r"[,#]", tags)]
    if isinstance(keywords, str):
        keywords = keywords.split(",")
    tags = [re.sub(r"[#]", "", str(t)).strip() for t in tags if str(t).strip()]
    keywords = [re.sub(r"\s+", " ", str(k)).strip().lower() for k in keywords if str(k).strip()]
    if not title:
        raise ValueError("Missing 'title'.")
    if not script:
        raise ValueError("Missing 'script'.")
    if len(keywords) < 2:
        raise ValueError("Need at least 2 'keywords'.")
    return {"title": title, "description": description, "tags": tags, "script": script, "keywords": keywords}


def generate_script(base_url, model, topic, log, attempts=3):
    """Ask Ollama for the script + metadata. Retries when the JSON or word count is bad."""
    best = None
    feedback = ""
    for attempt in range(1, attempts + 1):
        prompt = PROMPT.format(topic=topic, lo=MIN_WORDS + 10, hi=MAX_WORDS - 15) + feedback
        log(f"Asking '{model}' for a script (attempt {attempt}/{attempts})...")
        try:
            resp = requests.post(
                f"{_base(base_url)}/api/generate",
                json={"model": model, "prompt": prompt, "stream": False, "format": "json",
                      "options": {"temperature": 0.8, "num_predict": 900}},
                timeout=600)
        except requests.exceptions.ConnectionError:
            raise PipelineError("OLLAMA_UNAVAILABLE", f"Cannot connect to Ollama at {base_url}.",
                                "Start Ollama and try again.")
        except requests.exceptions.Timeout:
            raise PipelineError("OLLAMA_TIMEOUT", "Ollama took too long to answer.",
                                "Try a smaller model or wait for the model to finish loading.")
        if resp.status_code == 404:
            raise PipelineError("OLLAMA_MODEL_MISSING", f"Ollama model '{model}' is not installed.",
                                f"Run: ollama pull {model}")
        if resp.status_code != 200:
            raise PipelineError("OLLAMA_ERROR", f"Ollama error {resp.status_code}: {resp.text[:200]}")
        try:
            data = _validate(_extract_json(resp.json().get("response", "")))
        except (ValueError, KeyError) as exc:
            log(f"Model output was not usable ({exc}). Retrying...", "warn")
            feedback = "\n\nIMPORTANT: your last answer was invalid. Return ONLY valid JSON with all keys."
            continue
        words = len(data["script"].split())
        data["word_count"] = words
        log(f"Script received: {words} words.")
        if MIN_WORDS <= words <= MAX_WORDS:
            return data
        best = best or data
        if abs(words - 95) < abs(best["word_count"] - 95):
            best = data
        direction = "longer" if words < MIN_WORDS else "shorter"
        log(f"Script is {words} words (wanted {MIN_WORDS}-{MAX_WORDS}). Asking for a {direction} one...", "warn")
        feedback = f"\n\nIMPORTANT: your last script had {words} words. Make it {direction}: aim for about 95 words."
    if best and best["word_count"] >= 45:
        log(f"Using the closest script ({best['word_count']} words).", "warn")
        return best
    raise PipelineError("SCRIPT_INVALID", "Ollama did not return a usable script.",
                        "Try again, or use a stronger model (for example llama3.1:8b).")


def build_metadata(data):
    """Normalise title/description/tags to YouTube's limits."""
    title = data["title"][:95]
    description = data["description"].strip() or f"A quick look at: {title}"
    if "#shorts" not in description.lower():
        description += "\n\n#Shorts"
    tags, total = [], 0
    for tag in data["tags"]:
        tag = tag[:30]
        if tag.lower() in (t.lower() for t in tags):
            continue
        if total + len(tag) > 450 or len(tags) >= 15:
            break
        tags.append(tag)
        total += len(tag)
    if "shorts" not in (t.lower() for t in tags):
        tags.append("Shorts")
    return {"title": title, "description": description, "tags": tags}
