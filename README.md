# AI YouTube Shorts Generator

Type one topic and get a finished vertical YouTube Short (MP4):

**Topic → AI script → title / description / tags → voiceover → Pixabay stock footage → transitions → captions → final 1080×1920 MP4**

Everything runs on your own PC except the stock footage download (Pixabay, free API key).
Scripts come from a **local** Ollama model, the voice from **local** Piper TTS, and the video is built with **FFmpeg**.

---

## What you need

| Tool | Used for | Cost |
|------|----------|------|
| Python 3.10+ | runs the app | free |
| FFmpeg (full build) | cropping, transitions, audio, burned-in captions | free |
| Ollama + `llama3.2` | writes the script and metadata | free |
| Piper TTS + one voice | records the voiceover | free |
| Pixabay API key | stock videos | free |

---

## Windows installation (step by step)

Open **PowerShell** for all commands below (Start menu → type "PowerShell").

### 1. Install Python
1. Download Python 3.10 or newer from https://www.python.org/downloads/windows/
2. In the installer, **tick "Add python.exe to PATH"**, then click *Install Now*.
3. Open a new PowerShell and check: `python --version`

### 2. Put the project in a folder
Unzip `youtube_shorts_automation.zip`, for example to `C:\youtube_shorts_automation`, then:
```powershell
cd C:\youtube_shorts_automation
```

### 3. Create a virtual environment
```powershell
python -m venv venv
```

### 4. Activate it (PowerShell)
```powershell
venv\Scripts\activate
```
You should now see `(venv)` at the start of the line.
If PowerShell says *"running scripts is disabled"*, run this once, then activate again:
```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### 5. Install the Python packages
```powershell
pip install -r requirements.txt
```
This also installs **Piper TTS** (`piper-tts`).

### 6. Install FFmpeg
Easiest way (Windows 10/11):
```powershell
winget install Gyan.FFmpeg
```
**Close PowerShell and open a new one**, then check that this prints a version number:
```powershell
ffmpeg -version
```
*Manual alternative:* download the **"release full"** build from https://www.gyan.dev/ffmpeg/builds/ , unzip it to `C:\ffmpeg`, and add `C:\ffmpeg\bin` to your PATH (Start → "Edit the system environment variables" → Environment Variables → Path → New).
You need the *full* build, because the app uses the `xfade` and subtitle (`ass`) filters.

### 7. Install Ollama
1. Download and install from https://ollama.com/download/windows
2. Ollama starts in the background (look for the llama icon in the system tray). If not, run `ollama serve` in a separate PowerShell window.

### 8. Download the AI model
```powershell
ollama pull llama3.2
```
(about 2 GB). Check with `ollama list`.

### 9. Install a Piper voice
Piper itself was installed in step 5. It also needs a **voice**: two files with the same name, `something.onnx` and `something.onnx.json`.

**Option A (command):**
```powershell
cd voices
python -m piper.download_voices en_US-lessac-medium
cd ..
```
**Option B (manual):** open https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/lessac/medium and download `en_US-lessac-medium.onnx` and `en_US-lessac-medium.onnx.json` into the project's `voices` folder.

Any `.onnx` voice placed in `voices\` shows up in **Settings → Voice settings → Piper voice**. You can also point to a voice anywhere on your PC with `PIPER_MODEL_PATH` in `.env`.

Quick test (should create `test.wav`):
```powershell
echo Hello from Piper | python -m piper --model voices\en_US-lessac-medium.onnx --output_file test.wav
```

### 10. Get a Pixabay API key
1. Create a free account at https://pixabay.com/accounts/register/
2. Open https://pixabay.com/api/docs/ while logged in. Your key is shown in the parameters section.

### 11. Configure the `.env` file
```powershell
copy .env.example .env
notepad .env
```
Fill in at least:
```
PIXABAY_API_KEY=your_key_here
```
Optional lines: `PIPER_MODEL_PATH`, `ELEVENLABS_API_KEY`, `OLLAMA_MODEL`, `SECRET_KEY`.
**Never share or upload your `.env` file.**

### 12. Run the app
Make sure Ollama is running and `(venv)` is active, then:
```powershell
python app.py
```

### 13. Open it in your browser
http://127.0.0.1:5000

Top-right pills tell you whether FFmpeg and the Pixabay key were detected.
Go to **Settings → AI settings → Test connection** to check Ollama, then type a topic in **Studio** and press **Generate Short**.
A video takes roughly 2–6 minutes depending on your PC (the script and render steps are the slowest).

---

## Using the dashboard

* **Studio**: topic, live logs (real backend output, polled every second), preview player, download, script/title/description/tags.
* **Library**: all generated Shorts, disk usage, **Clear Cache** (temporary files only, never your videos) and **Clear Shorts** (asks for confirmation first).
* **Settings** (saved in your browser):
  * AI: Ollama URL, model name, connection test.
  * Voice: Piper (default) or ElevenLabs (optional), voice choice.
  * Captions: theme, font, size, text/box/border colors, box opacity, border width, corner radius, animation (Pop / Typewriter / Slide-up), position. A live preview sits next to the controls and every value is applied to the rendered video.
  * Video: transition style and duration, quality, aspect ratio (9:16 default).
  * YouTube: privacy and scheduling (optional).
* **Errors** turn the whole dashboard red with a clear message and a "how to fix" hint. The next successful generation switches it back to blue.

## How the sync works
The script is voiced **sentence by sentence**, and each sentence's real length is measured with FFprobe. Captions are split into short phrases (about 4 words) that share each sentence's exact time span. The video length equals the voiceover length (plus about 0.6 s), so audio, captions and footage stay aligned. A video is only reported as successful after FFprobe confirms the MP4 exists, is H.264 + AAC, has the expected size and the right length.

---

## YouTube upload (optional)

This part is optional and never blocks normal generation.

1. Go to https://console.cloud.google.com/ and create a project.
2. *APIs & Services → Library* → enable **YouTube Data API v3**.
3. *APIs & Services → OAuth consent screen*: choose *External*, fill in the basics, and add your own Google account as a **test user**.
4. *Credentials → Create credentials → OAuth client ID → Application type: Web application*.
   Under **Authorized redirect URIs** add exactly: `http://127.0.0.1:5000/api/youtube/callback`
5. Download the JSON, rename it to `client_secret.json`, and put it in the project folder (next to `app.py`).
6. Restart the app → **Settings → YouTube settings → Connect YouTube** → sign in.
7. After generating a video, click **Upload to YouTube**.

Notes: scheduled uploads are stored as *private* and become public at the chosen time. Unverified Google projects may upload videos as private until the project passes Google's audit; this is a Google rule, not an app bug. Your login token is saved in `youtube_token.json` (keep it private).

---

## Project structure
```
youtube_shorts_automation/
├── app.py                      starts the Flask server
├── config.py                   paths, .env loading, default settings
├── requirements.txt / .env.example / README.md
├── routes/
│   ├── generation_routes.py    /api/generate, /api/status, /api/test-ollama, /api/config, /api/voices
│   ├── video_routes.py         /api/video, /api/videos, /api/storage, /api/clear-cache, /api/clear-shorts
│   └── youtube_routes.py       optional YouTube login + upload
├── services/
│   ├── pipeline.py             the 11-step generation workflow (runs in a background thread)
│   ├── job_manager.py          real job state: stage, progress, logs, errors
│   ├── ollama_service.py       script + metadata (validated JSON, retries)
│   ├── audio_service.py        per-sentence voiceover + exact timings
│   ├── tts/piper_tts.py        local voice
│   ├── tts/elevenlabs_tts.py   optional cloud voice
│   ├── pixabay_service.py      search, random selection, download, validation
│   ├── video_service.py        FFmpeg crop/scale, transitions, audio, captions, validation
│   ├── youtube_service.py      optional upload
│   └── errors.py
├── utils/
│   ├── caption_utils.py        caption timing + ASS subtitle generation (rounded boxes, animations)
│   ├── video_utils.py          FFmpeg/FFprobe helpers with live progress
│   └── validation.py           input validation
├── templates/index.html, static/css/style.css, static/js/app.js
├── tests/test_render.py        checks the FFmpeg part on its own
├── voices/                     put Piper voices here
└── media/ audio/ downloads/ output/ temp/
```
Final videos live in `media\output\` (with a small `.json` file holding the script and metadata). Temporary files live in `media\temp\`, `media\audio\` and `media\downloads\`.

## Check your FFmpeg install
```powershell
python tests\test_render.py
```
It builds test clips and a test tone with FFmpeg, runs the real render code, and prints `OK` if captions, transitions and encoding work on your machine.

---

## Troubleshooting

| Message / symptom | Fix |
|---|---|
| `FFMPEG_MISSING` | Install FFmpeg (step 6), then open a **new** PowerShell. Or set `FFMPEG_PATH` and `FFPROBE_PATH` in `.env`. |
| `FFMPEG_TOO_OLD` / `FFMPEG_NO_LIBASS` | Install the **full** build from gyan.dev (`winget install Gyan.FFmpeg`). |
| `OLLAMA_UNAVAILABLE` | Start Ollama (tray icon or `ollama serve`). Check the URL in Settings (default `http://localhost:11434`). |
| `OLLAMA_MODEL_MISSING` | `ollama pull llama3.2` (or change the model name in Settings to one from `ollama list`). |
| `OLLAMA_TIMEOUT` | The first request loads the model into memory and can be slow. Try again, or use a smaller model. |
| `SCRIPT_INVALID` | Small models sometimes return bad JSON. Try again or use a stronger model such as `llama3.1:8b`. |
| `PIXABAY_KEY_MISSING` / `PIXABAY_KEY_INVALID` | Put the key in `.env` as `PIXABAY_API_KEY=...` and **restart** `python app.py`. |
| `NO_CLIPS` | Use a more general topic (for example "saving money" instead of a very niche phrase). |
| `PIPER_MISSING` | Activate the venv and run `pip install piper-tts`. |
| `PIPER_MODEL_MISSING` | Put both `name.onnx` and `name.onnx.json` in `voices\` (step 9) or fix the path in Settings. |
| `AUDIO_FAILED` | Read the hint in the logs. Test Piper with the quick test in step 9. |
| `RENDER_FAILED` | The log contains FFmpeg's own message. Close other heavy programs, try *Fast* quality, and run `python tests\test_render.py`. |
| Captions use the wrong font | Use a font installed on your PC (Arial, Segoe UI, Impact, Verdana...). The name must match the Windows font name. |
| Footage looks slightly soft | Pixabay clips are mostly 16:9; they are center-cropped to 9:16 and scaled up. Portrait clips are preferred when available. |
| Page says "Cannot reach the app server" | `python app.py` is not running (or crashed). Restart it. |
| `pip` or `python` not recognized | Reinstall Python and tick "Add python.exe to PATH". |
| Port 5000 already in use | Close the other program, or change `port=5000` at the bottom of `app.py` (and the YouTube redirect URI if you use it). |

## Notes
* Only one video is generated at a time.
* Pixabay content is free to use under the Pixabay Content License; please read it before monetizing: https://pixabay.com/service/license-summary/
* Piper (`piper-tts`) is GPL-licensed; ElevenLabs and YouTube are optional third-party services with their own terms.
* No API keys are hard-coded. The ElevenLabs key you may type in Settings stays only in your browser and is sent to your local server per request.
