"""
utils/caption_utils.py
Turns the narration into timed captions and writes an ASS subtitle file that FFmpeg burns
into the video. ASS is used because it supports rounded boxes (vector drawing), borders,
colors and animations (pop, typewriter, slide-up).
"""
import math
import re
from pathlib import Path

# ---------------------------------------------------------------- text helpers
_ABBREV = re.compile(r"\b(Mr|Mrs|Ms|Dr|Prof|St|vs|etc|e\.g|i\.e)\.$", re.I)


def clean_text(text):
    text = re.sub(r"[*#_`\[\]{}<>\\|~]", "", text)
    text = re.sub(r"[^\x00-\u2fff]", "", text)  # remove emojis
    return re.sub(r"\s+", " ", text).strip()


def split_sentences(text):
    """Split narration into sentences; tiny fragments are merged into the next sentence."""
    text = clean_text(text)
    raw = re.split(r"(?<=[.!?])\s+", text)
    merged, buffer = [], ""
    for part in raw:
        buffer = (buffer + " " + part).strip() if buffer else part.strip()
        if not buffer:
            continue
        if _ABBREV.search(buffer) or len(buffer.split()) < 3:
            continue
        merged.append(buffer)
        buffer = ""
    if buffer:
        if merged:
            merged[-1] += " " + buffer
        else:
            merged.append(buffer)
    return merged


def build_chunks(sentence_timings, max_words=4):
    """
    Split every sentence into short caption chunks (max ~4 words) and spread them over the
    sentence's real time span in proportion to their length.
    """
    chunks = []
    for item in sentence_timings:
        words = item["text"].split()
        if not words:
            continue
        n = math.ceil(len(words) / max_words)
        size = math.ceil(len(words) / n)
        groups = [words[i:i + size] for i in range(0, len(words), size)]
        weights = [sum(len(w) + 1 for w in g) for g in groups]
        span = max(0.3, item["end"] - item["start"])
        cursor = item["start"]
        for g, wgt in zip(groups, weights):
            dur = span * wgt / sum(weights)
            chunks.append({"text": " ".join(g), "start": cursor, "end": cursor + dur})
            cursor += dur
    # a caption stays up until the next one starts (no flicker), min. 0.3 s
    for i, c in enumerate(chunks):
        nxt = chunks[i + 1]["start"] if i + 1 < len(chunks) else c["end"] + 0.25
        c["end"] = max(c["start"] + 0.3, min(nxt, c["end"] + 0.25))
    return chunks


# ---------------------------------------------------------------- font measuring
_FONT_FILES = {
    "arial": ["arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"],
    "segoe ui": ["segoeuib.ttf"], "impact": ["impact.ttf"], "verdana": ["verdanab.ttf"],
    "trebuchet ms": ["trebucbd.ttf"], "georgia": ["georgiab.ttf"], "tahoma": ["tahomabd.ttf"],
    "comic sans ms": ["comicbd.ttf"], "courier new": ["courbd.ttf"], "bahnschrift": ["bahnschrift.ttf"],
    "calibri": ["calibrib.ttf"], "times new roman": ["timesbd.ttf"],
}
_FONT_DIRS = [Path("C:/Windows/Fonts"), Path("/usr/share/fonts"), Path("/usr/local/share/fonts"),
              Path.home() / "Library/Fonts", Path("/Library/Fonts"), Path("/System/Library/Fonts"),
              Path.home() / ".fonts"]


def _find_font_file(family):
    names = _FONT_FILES.get(family.lower(), []) + ["arialbd.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"]
    for name in names:
        for d in _FONT_DIRS:
            if d.exists():
                direct = d / name
                if direct.exists():
                    return direct
                for found in d.rglob(name):
                    return found
    return None


class TextMeasurer:
    """Measures text width in pixels (uses Pillow when the font file is found)."""

    def __init__(self, family, font_size):
        self.font_size = font_size
        self.font = None
        try:
            from PIL import ImageFont
            path = _find_font_file(family)
            if path:
                # libass 'font size' is the full line height, which is ~0.87 of the em size
                self.font = ImageFont.truetype(str(path), max(8, int(font_size * 0.87)))
        except Exception:
            self.font = None

    def width(self, text):
        if self.font is not None:
            try:
                return self.font.getlength(text) * 1.04
            except Exception:
                pass
        return len(text) * self.font_size * 0.56

    def wrap(self, text, max_width):
        lines, current = [], ""
        for word in text.split():
            trial = (current + " " + word).strip()
            if current and self.width(trial) > max_width:
                lines.append(current)
                current = word
            else:
                current = trial
        if current:
            lines.append(current)
        return lines or [text]


# ---------------------------------------------------------------- ASS writing
def ass_color(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{b}{g}{r}&".upper()


def ass_alpha(opacity_percent):
    return "&H%02X&" % round((100 - opacity_percent) / 100 * 255)


def ass_time(seconds):
    cs = max(0, round(seconds * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _rounded_rect(w, h, radius):
    w, h = int(round(w)), int(round(h))
    r = int(min(radius, w // 2, h // 2))
    if r <= 0:
        return f"m 0 0 l {w} 0 {w} {h} 0 {h}"
    k = int(round(r * (1 - 0.5523)))
    return (f"m {r} 0 l {w - r} 0 b {w - k} 0 {w} {k} {w} {r} l {w} {h - r} "
            f"b {w} {h - k} {w - k} {h} {w - r} {h} l {r} {h} b {k} {h} 0 {h - k} 0 {h - r} "
            f"l 0 {r} b 0 {k} {k} 0 {r} 0")


def _escape(text):
    return text.replace("\\", "").replace("{", "").replace("}", "")


def generate_ass(chunks, settings, width, height):
    """Return the full text of an .ass file for the given caption chunks and style settings."""
    font = settings["caption_font"]
    fs = int(settings["caption_font_size"] * (min(width, height) / 1080))
    anim = settings["caption_animation"]
    measurer = TextMeasurer(font, fs)
    padx, pady = fs * 0.55, fs * 0.32
    line_h = fs * 1.05
    max_text_w = width * 0.84 - 2 * padx
    portrait = height > width
    y_frac = {"upper": 0.22, "center": 0.50, "lower": 0.72 if portrait else 0.82}[settings["caption_position"]]
    cx, cy = width // 2, int(height * y_frac)

    text_c = ass_color(settings["caption_text_color"])
    box_c = ass_color(settings["caption_box_color"])
    border_c = ass_color(settings["caption_border_color"])
    box_a = ass_alpha(settings["caption_box_opacity"])
    bord = int(settings["caption_border_width"])
    radius = int(settings["caption_radius"] * (min(width, height) / 1080))
    show_box = settings["caption_box_opacity"] > 0 or bord > 0

    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{font},{fs},&H00FFFFFF,"
        "&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,10,10,10,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    lines_out = []
    for c in chunks:
        text = _escape(c["text"])
        lines = measurer.wrap(text, max_text_w)
        text_w = max(measurer.width(l) for l in lines)
        box_w = text_w + 2 * padx
        box_h = len(lines) * line_h + 2 * pady
        start, end = ass_time(c["start"]), ass_time(c["end"])
        dur_ms = int((c["end"] - c["start"]) * 1000)

        # animation tag bundles for the box and the text
        if anim == "pop":
            motion = f"\\pos({cx},{cy})\\fscx70\\fscy70\\t(0,140,\\fscx108\\fscy108)\\t(140,240,\\fscx100\\fscy100)\\fad(60,0)"
        elif anim == "slide-up":
            motion = f"\\move({cx},{cy + 80},{cx},{cy},0,230)\\fad(120,0)"
        else:  # typewriter: box fades in, text is revealed letter by letter
            motion = f"\\pos({cx},{cy})" + ("\\fad(90,0)" if show_box else "")

        if show_box:
            fill_alpha = box_a
            path = _rounded_rect(box_w, box_h, radius)
            lines_out.append(
                f"Dialogue: 0,{start},{end},Default,,0,0,0,,"
                f"{{\\an5{motion}\\bord{bord}\\shad0\\1c{box_c}\\3c{border_c}\\1a{fill_alpha}\\3a&H00&\\p1}}{path}")

        # without a visible box, give the text its own dark outline so it stays readable
        text_outline = "" if show_box else f"\\3c&H000000&\\3a&H00&"
        text_bord = 0 if show_box else max(4, int(fs * 0.07))
        base = f"\\an5{motion}\\fn{font}\\fs{fs}\\b1\\bord{text_bord}\\shad0{text_outline}\\1c{text_c}\\1a&H00&"
        if anim == "typewriter" and not show_box:
            # No box: karaoke would show hollow outlines of letters that are not typed yet, so
            # we emit one event per step and hide the untyped rest completely (\alpha&HFF&).
            chars = [ch for ln in lines for ch in (ln + "\n")][:-1]
            visible_idx = [i for i, ch in enumerate(chars) if ch != "\n"]
            visible = len(visible_idx)
            type_secs = min(max(0.2, dur_ms / 1000 * 0.6), visible * 0.045)
            step = type_secs / max(1, visible)
            tag = "{" + base + "}"
            for j in range(1, visible + 1):
                cut = visible_idx[j - 1] + 1
                shown = "".join("\\N" if ch == "\n" else ch for ch in chars[:cut])
                hidden = "".join("\\N" if ch == "\n" else ch for ch in chars[cut:])
                t0 = c["start"] + (j - 1) * step
                t1 = c["end"] if j == visible else c["start"] + j * step
                text_part = shown + (f"{{\\alpha&HFF&}}{hidden}" if hidden else "")
                lines_out.append(f"Dialogue: 1,{ass_time(t0)},{ass_time(t1)},Default,,0,0,0,,{tag}{text_part}")
            continue
        if anim == "typewriter":
            chars = [ch for ln in lines for ch in (ln + "\n")][:-1]
            visible = sum(1 for ch in chars if ch != "\n")
            type_secs = min(max(0.2, dur_ms / 1000 * 0.6), visible * 0.045)
            cs = max(1, int(type_secs * 100 / max(1, visible)))
            body = "".join("\\N" if ch == "\n" else f"{{\\k{cs}}}{ch}" for ch in chars)
            tags = f"{{{base}\\2c{text_c}\\2a&HFF&}}"
        else:
            body = "\\N".join(lines)
            tags = f"{{{base}}}"
        lines_out.append(f"Dialogue: 1,{start},{end},Default,,0,0,0,,{tags}{body}")

    return header + "\n".join(lines_out) + "\n"


def write_ass(path, chunks, settings, width, height):
    Path(path).write_text(generate_ass(chunks, settings, width, height), encoding="utf-8")
