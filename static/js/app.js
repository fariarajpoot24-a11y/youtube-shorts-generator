/* AI YouTube Shorts Generator - dashboard logic (vanilla JS, talks to the Flask API). */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const THEMES = {
  classic: { caption_font: "Arial", caption_text_color: "#FFFFFF", caption_box_color: "#0B1330", caption_box_opacity: 80, caption_border_color: "#4F8CFF", caption_border_width: 4, caption_radius: 28 },
  neon:    { caption_font: "Arial", caption_text_color: "#00F5FF", caption_box_color: "#12002B", caption_box_opacity: 85, caption_border_color: "#B14CFF", caption_border_width: 5, caption_radius: 40 },
  sunny:   { caption_font: "Impact", caption_text_color: "#FFE600", caption_box_color: "#000000", caption_box_opacity: 70, caption_border_color: "#FFE600", caption_border_width: 3, caption_radius: 16 },
  ember:   { caption_font: "Arial", caption_text_color: "#FFFFFF", caption_box_color: "#7C1D3A", caption_box_opacity: 85, caption_border_color: "#FF8A3D", caption_border_width: 4, caption_radius: 22 },
  clean:   { caption_font: "Arial", caption_text_color: "#FFFFFF", caption_box_color: "#000000", caption_box_opacity: 0, caption_border_color: "#000000", caption_border_width: 0, caption_radius: 0 },
};
const STORE_KEY = "shorts-settings-v1";

let defaults = {};
let settings = {};
let stages = [];
let pollTimer = null;
let renderedLogs = 0;
let currentResult = null;
let ytConnected = false;

/* ---------------------------------------------------------------- helpers */
async function api(path, options = {}) {
  const opts = { headers: { "Content-Type": "application/json" }, ...options };
  if (opts.body && typeof opts.body !== "string") opts.body = JSON.stringify(opts.body);
  let res;
  try { res = await fetch(path, opts); }
  catch (e) { throw { message: "Cannot reach the app server. Is 'python app.py' still running?", hint: "" }; }
  let data = {};
  try { data = await res.json(); } catch (e) { /* non-JSON */ }
  if (!res.ok || data.ok === false) throw (data.error || { message: `Request failed (${res.status})` });
  return data;
}

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (t.hidden = true), 3200);
}

function showError(err) {
  $("#errorTitle").textContent = err.message || "Something went wrong";
  $("#errorHint").textContent = err.hint || "";
  $("#errorBanner").hidden = false;
  document.body.classList.add("theme-error");        // whole dashboard turns red
}
function clearErrorBanner() { $("#errorBanner").hidden = true; }

function confirmDialog(title, text, okLabel) {
  return new Promise((resolve) => {
    const dlg = $("#confirmDialog");
    $("#confirmTitle").textContent = title;
    $("#confirmText").textContent = text;
    $("#confirmOk").textContent = okLabel;
    dlg.addEventListener("close", () => resolve(dlg.returnValue === "ok"), { once: true });
    dlg.returnValue = "cancel";
    dlg.showModal();
  });
}
const fmtDur = (s) => (s == null ? "-" : `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")} (${s.toFixed(1)}s)`);

/* ---------------------------------------------------------------- tabs */
$$(".tab").forEach((btn) => btn.addEventListener("click", () => {
  $$(".tab").forEach((b) => b.classList.toggle("active", b === btn));
  $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${btn.dataset.tab}`));
  if (btn.dataset.tab === "library") { loadStorage(); loadLibrary(); }
}));
$("#errorClose").addEventListener("click", clearErrorBanner);   // dismisses banner; red theme stays until a success

/* ---------------------------------------------------------------- settings */
function saveSettings() { try { localStorage.setItem(STORE_KEY, JSON.stringify(settings)); } catch (e) {} }

function applyToForm() {
  $$("[data-key]").forEach((el) => { if (settings[el.dataset.key] !== undefined) el.value = settings[el.dataset.key]; });
  $$("[data-out]").forEach((o) => (o.textContent = settings[o.dataset.out]));
  const eleven = settings.tts_engine === "elevenlabs";
  $("#piperFields").hidden = eleven; $("#elevenFields").hidden = !eleven;
  updateCaptionPreview();
}

function onSettingInput(el) {
  const key = el.dataset.key;
  settings[key] = (el.type === "range" || el.type === "number") ? Number(el.value) : el.value;
  if (key === "caption_theme" && THEMES[el.value]) Object.assign(settings, THEMES[el.value]);
  else if (key.startsWith("caption_") && key !== "caption_theme" && key !== "caption_animation" && key !== "caption_position") {
    settings.caption_theme = "custom";
  }
  saveSettings(); applyToForm();
  if (key === "caption_animation") replayCaption();
}

function hexToRgba(hex, opacityPct) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${opacityPct / 100})`;
}
function updateCaptionPreview() {
  const wrap = $("#capPreview"), box = $("#capBox");
  const scale = wrap.clientWidth / 1080 || 0.22;          // preview is a scaled-down 1080px-wide frame
  const pos = { upper: 22, center: 50, lower: 72 }[settings.caption_position] || 72;
  const noBox = settings.caption_box_opacity === 0 && settings.caption_border_width === 0;
  box.style.top = pos + "%";
  box.style.transform = "translate(-50%, -50%)";
  box.style.fontFamily = `"${settings.caption_font}", Arial, sans-serif`;
  box.style.fontSize = settings.caption_font_size * scale + "px";
  box.style.color = settings.caption_text_color;
  box.style.background = hexToRgba(settings.caption_box_color, settings.caption_box_opacity);
  box.style.border = `${Math.max(0, settings.caption_border_width * scale)}px solid ${settings.caption_border_color}`;
  box.style.borderRadius = settings.caption_radius * scale + "px";
  box.style.textShadow = noBox ? "0 0 3px #000, 0 0 3px #000, 0 0 2px #000" : "none";
}
function replayCaption() {
  const box = $("#capBox"), text = $("#capText");
  const full = "Did you know?";
  box.classList.remove("anim-pop", "anim-slide-up");
  clearInterval(replayCaption.timer);
  void box.offsetWidth;
  if (settings.caption_animation === "typewriter") {
    let i = 0; text.textContent = "";
    replayCaption.timer = setInterval(() => { text.textContent = full.slice(0, ++i); if (i >= full.length) clearInterval(replayCaption.timer); }, 70);
  } else {
    text.textContent = full;
    box.classList.add("anim-" + settings.caption_animation);
  }
}
$("#replayCap").addEventListener("click", replayCaption);
window.addEventListener("resize", updateCaptionPreview);

$("#resetSettings").addEventListener("click", () => {
  settings = { ...defaults, elevenlabs_api_key: "" }; saveSettings(); applyToForm(); toast("Settings reset to defaults.");
});

$("#testOllama").addEventListener("click", async () => {
  const out = $("#ollamaResult"); out.className = "test-result"; out.textContent = "Testing...";
  try {
    const r = await api("/api/test-ollama", { method: "POST", body: { ollama_url: settings.ollama_url, ollama_model: settings.ollama_model } });
    out.textContent = r.message;
    out.classList.add(r.connected && r.model_found ? "ok" : "bad");
  } catch (e) { out.textContent = e.message; out.classList.add("bad"); }
});

async function loadVoices() {
  try {
    const v = await api("/api/voices");
    const sel = $("#piperVoice");
    sel.innerHTML = '<option value="">Automatic (first voice found)</option>';
    v.piper.forEach((x) => sel.add(new Option(x.name, x.path)));
    if (!v.piper.length) sel.options[0].text = "No voices found in the voices folder";
    const eleven = $("#elevenVoice"); eleven.innerHTML = "";
    v.elevenlabs.forEach((x) => eleven.add(new Option(x.name, x.id)));
    applyToForm();
  } catch (e) { /* voices are optional UI sugar */ }
}

/* ---------------------------------------------------------------- status pills */
async function loadEnvironment() {
  try {
    const c = await api("/api/config");
    defaults = c.defaults; stages = c.stages;
    let stored = {};
    try { stored = JSON.parse(localStorage.getItem(STORE_KEY) || "{}"); } catch (e) {}
    settings = { ...defaults, elevenlabs_api_key: "", ...stored };
    renderStages(-1);
    const pills = $("#envPills"); pills.innerHTML = "";
    [["FFmpeg", c.environment.ffmpeg_found, "FFmpeg not found"], ["Pixabay key", c.environment.pixabay_key_set, "Pixabay key missing in .env"]].forEach(([name, ok, bad]) => {
      const p = document.createElement("span"); p.className = "pill" + (ok ? "" : " bad"); p.textContent = ok ? name + " ready" : bad; pills.append(p);
    });
  } catch (e) { showError(e); }
}

/* ---------------------------------------------------------------- stages / logs */
function renderStages(activeIndex, status) {
  const list = $("#stageList");
  if (!list.children.length) stages.forEach((s) => { const li = document.createElement("li"); li.textContent = s; list.append(li); });
  [...list.children].forEach((li, i) => {
    li.className = "";
    if (status === "completed") li.className = "done";
    else if (i < activeIndex) li.className = "done";
    else if (i === activeIndex) li.className = status === "failed" ? "failed" : "active";
  });
}
function appendLogs(logs) {
  const term = $("#terminal");
  if (renderedLogs === 0) term.innerHTML = "";
  const stick = term.scrollTop + term.clientHeight >= term.scrollHeight - 40;
  logs.slice(renderedLogs).forEach((l) => {
    const div = document.createElement("div"); div.className = "line " + l.level;
    const t = document.createElement("span"); t.className = "t"; t.textContent = l.t;
    div.append(t, document.createTextNode(l.msg)); term.append(div);
  });
  renderedLogs = logs.length;
  if (stick) term.scrollTop = term.scrollHeight;
}
function setBadge(text, cls) { const b = $("#jobStatus"); b.textContent = text; b.className = "badge " + (cls || ""); }

/* ---------------------------------------------------------------- generation */
async function startGeneration() {
  const topic = $("#topic").value.trim();
  if (topic.length < 3) { showError({ message: "Please enter a topic (at least 3 characters).", hint: "" }); return; }
  clearErrorBanner();
  const payload = { ...settings }; if (settings.tts_engine !== "elevenlabs") delete payload.elevenlabs_api_key;
  $("#generateBtn").disabled = true;
  try {
    const r = await api("/api/generate", { method: "POST", body: { topic, settings: payload } });
    beginPolling(r.job_id);
  } catch (e) { showError(e); $("#generateBtn").disabled = false; }
}

function beginPolling(jobId) {
  sessionStorage.setItem("jobId", jobId);
  renderedLogs = 0; $("#terminal").innerHTML = ""; currentResult = null;
  $("#resultActions").hidden = true; $("#facts").hidden = true; $("#metaCard").hidden = true; $("#ytResult").hidden = true;
  $("#player").hidden = true; $("#phoneEmpty").hidden = false; $("#phoneEmpty").textContent = "Generating your Short...";
  $("#previewStatus").textContent = "Generating"; $("#generateBtn").disabled = true;
  clearInterval(pollTimer);
  let failures = 0;
  const tick = async () => {
    try {
      const s = await api(`/api/status/${jobId}`); failures = 0;
      renderStatus(s);
      if (s.status === "completed" || s.status === "failed") { clearInterval(pollTimer); sessionStorage.removeItem("jobId"); $("#generateBtn").disabled = false; }
    } catch (e) {
      if (++failures >= 4) { clearInterval(pollTimer); $("#generateBtn").disabled = false; showError(e); }
    }
  };
  tick(); pollTimer = setInterval(tick, 1000);
}

function renderStatus(s) {
  appendLogs(s.logs);
  renderStages(s.stage_index, s.status);
  $("#progressBar").style.width = s.progress + "%";
  $("#progressPct").textContent = Math.round(s.progress) + "%";
  $("#progressWrap").setAttribute("aria-valuenow", Math.round(s.progress));
  $("#stageLabel").textContent = s.status === "failed" ? "Failed at: " + s.stage : s.stage;
  if (s.result && s.result.script) showMeta(s.result);          // script appears as soon as it exists
  if (s.status === "running" || s.status === "queued") setBadge("Running", "running");
  else if (s.status === "failed") {
    setBadge("Failed", "fail"); $("#previewStatus").textContent = "Failed";
    $("#phoneEmpty").textContent = "Generation failed. See the logs."; showError(s.error || { message: "Generation failed." });
  } else if (s.status === "completed") {
    setBadge("Completed", "ok"); document.body.classList.remove("theme-error"); clearErrorBanner();   // back to blue
    showVideo(s.result); loadStorage();
  }
}

function showMeta(r) {
  $("#metaCard").hidden = false;
  $("#metaTitle").textContent = r.title; $("#metaDesc").textContent = r.description;
  $("#metaScript").textContent = r.script; $("#metaKeywords").textContent = (r.keywords || []).join(", ");
  const tags = $("#metaTags"); tags.innerHTML = "";
  (r.tags || []).forEach((t) => { const s = document.createElement("span"); s.textContent = "#" + t; tags.append(s); });
  $("#metaTagsText").textContent = (r.tags || []).map((t) => "#" + t).join(" ");
  currentResult = r;
}

function showVideo(r) {
  const player = $("#player");
  player.src = `/api/video/${encodeURIComponent(r.filename)}?t=${Date.now()}`;
  player.hidden = false; $("#phoneEmpty").hidden = true; player.load();
  $("#previewStatus").textContent = "Ready";
  $("#facts").hidden = false; $("#resultActions").hidden = false;
  $("#factDuration").textContent = fmtDur(r.duration);
  $("#factSize").textContent = (r.size / 1e6).toFixed(1) + " MB";
  $("#factRes").textContent = `${r.width} x ${r.height}`;
  $("#downloadBtn").href = `/api/video/${encodeURIComponent(r.filename)}?download=1`;
  showMeta(r);
}

$("#generateBtn").addEventListener("click", startGeneration);
$("#topic").addEventListener("keydown", (e) => { if (e.key === "Enter") startGeneration(); });
$("#exampleBtn").addEventListener("click", () => { $("#topic").value = "How to earn money online"; $("#topic").focus(); });
$$(".copy").forEach((b) => b.addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("#" + b.dataset.copy).textContent); toast("Copied."); } catch (e) { toast("Copy failed."); }
}));

/* ---------------------------------------------------------------- storage + library */
async function loadStorage() {
  try {
    const s = await api("/api/storage");
    $("#stShorts").textContent = s.shorts_human; $("#stCache").textContent = s.cache_human;
    $("#stTotal").textContent = s.total_human; $("#stFree").textContent = s.disk_free_human;
    const total = Math.max(1, s.total_bytes);
    $("#stShortsBar").style.width = (s.shorts_bytes / total * 100) + "%";
    $("#stCacheBar").style.width = (s.cache_bytes / total * 100) + "%";
  } catch (e) { /* ignore */ }
}
async function loadLibrary() {
  try {
    const { videos } = await api("/api/videos");
    const lib = $("#library"); lib.innerHTML = "";
    if (!videos.length) { lib.innerHTML = '<p class="muted">No Shorts yet. Generate one in the Studio.</p>'; return; }
    videos.forEach((v) => {
      const item = document.createElement("div"); item.className = "lib-item";
      const vid = document.createElement("video"); vid.controls = true; vid.preload = "metadata"; vid.src = `/api/video/${encodeURIComponent(v.filename)}#t=0.5`;
      const h = document.createElement("h3"); h.textContent = v.title;
      const m = document.createElement("div"); m.className = "muted small";
      m.textContent = [v.duration ? v.duration.toFixed(1) + "s" : null, v.size_human, v.created].filter(Boolean).join("  |  ");
      const row = document.createElement("div"); row.className = "row";
      const dl = document.createElement("a"); dl.className = "btn ghost small"; dl.textContent = "Download"; dl.href = `/api/video/${encodeURIComponent(v.filename)}?download=1`;
      const show = document.createElement("button"); show.className = "btn ghost small"; show.textContent = "Open in Studio";
      show.addEventListener("click", () => { showVideo({ ...v, filename: v.filename, width: 1080, height: 1920, size: v.size, keywords: [] }); $('[data-tab="studio"]').click(); });
      row.append(dl, show); item.append(vid, h, m, row); lib.append(item);
    });
  } catch (e) { showError(e); }
}
$("#refreshStorage").addEventListener("click", () => { loadStorage(); loadLibrary(); });
$("#clearCacheBtn").addEventListener("click", async () => {
  try { const r = await api("/api/clear-cache", { method: "POST", body: {} }); toast(`Cache cleared (${r.freed} freed).`); loadStorage(); }
  catch (e) { showError(e); }
});
$("#clearShortsBtn").addEventListener("click", async () => {
  const ok = await confirmDialog("Delete all Shorts?", "This permanently deletes every generated MP4 video. This cannot be undone.", "Delete videos");
  if (!ok) return;
  try { const r = await api("/api/clear-shorts", { method: "POST", body: { confirm: true } }); toast(`${r.removed} video(s) deleted.`); loadStorage(); loadLibrary(); }
  catch (e) { showError(e); }
});

/* ---------------------------------------------------------------- YouTube (optional) */
async function loadYouTube() {
  try {
    const s = await api("/api/youtube/status");
    ytConnected = s.connected;
    $("#ytStatusText").textContent = !s.libraries_installed ? "Google libraries are not installed (see README)."
      : !s.client_secret_found ? "Not configured: client_secret.json was not found (see README, optional section)."
      : s.connected ? "Connected to YouTube." : "Not connected.";
    $("#ytConnect").hidden = s.connected; $("#ytDisconnect").hidden = !s.connected;
    $("#ytConnect").disabled = !(s.libraries_installed && s.client_secret_found);
  } catch (e) { $("#ytStatusText").textContent = "YouTube status unavailable."; }
}
$("#ytConnect").addEventListener("click", async () => {
  try {
    const r = await api("/api/youtube/auth"); const w = window.open(r.url, "yt-auth", "width=520,height=700");
    const t = setInterval(() => { if (!w || w.closed) { clearInterval(t); loadYouTube(); } }, 1000);
  } catch (e) { showError(e); }
});
$("#ytDisconnect").addEventListener("click", async () => { await api("/api/youtube/disconnect", { method: "POST", body: {} }); loadYouTube(); });
$("#uploadYtBtn").addEventListener("click", async () => {
  if (!currentResult || !currentResult.filename) return;
  if (!ytConnected) { showError({ message: "Connect YouTube first (Settings > YouTube settings).", hint: "" }); return; }
  const out = $("#ytResult"); out.hidden = false; out.textContent = "Uploading to YouTube...";
  $("#uploadYtBtn").disabled = true;
  try {
    const sched = settings.youtube_schedule ? new Date(settings.youtube_schedule).toISOString() : "";
    const r = await api("/api/youtube/upload", { method: "POST", body: {
      filename: currentResult.filename, title: currentResult.title, description: currentResult.description,
      tags: currentResult.tags, privacy: settings.youtube_privacy, schedule: sched } });
    out.textContent = "";
    const a = document.createElement("a"); a.href = r.url; a.target = "_blank"; a.rel = "noopener"; a.textContent = r.url; a.style.color = "var(--a)";
    out.append(r.scheduled_for ? "Scheduled (private until publish time): " : `Uploaded (${r.privacy}): `, a);
  } catch (e) { out.hidden = true; showError(e); }
  $("#uploadYtBtn").disabled = false;
});

/* ---------------------------------------------------------------- init */
(async function init() {
  await loadEnvironment();
  $$("[data-key]").forEach((el) => { el.addEventListener("input", () => onSettingInput(el)); el.addEventListener("change", () => onSettingInput(el)); });
  await loadVoices();
  applyToForm(); loadStorage(); loadYouTube();
  const resume = sessionStorage.getItem("jobId");     // survive a page refresh during generation
  if (resume) beginPolling(resume);
})();
