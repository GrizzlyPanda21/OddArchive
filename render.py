"""Render a vertical (1080x1920) 'weird history' short with moving pictures.

Usage: python render.py story.json out.mp4 [voice.wav]

story.json (written by make_story.py, timed by narrate.py):
{
  "date_label": "DEC 1972",
  "slides": [
    {"text": "...", "image": "out/img_0.jpg", "kind": "photo|art|none",
     "credit": "Photo: ...", "start": 0.15, "end": 3.4,
     "words": [{"w": "In", "t0": 0.15, "t1": 0.3}, ...]},
    ...
  ]
}

Look: every slide has its own picture with a slow documentary-style move
(zoom in/out or pan across), crossfades between pictures, a warm film grade
and grain, and big captions that show a few words at a time, with the word
being spoken lit up in gold. The hook slide gets a stamped date badge.
"""
import json
import math
import os
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
_FD = os.environ.get("FONT_DIR", "fonts")
FONT_HEAD = [f"{_FD}/Anton-Regular.ttf",
             "/usr/share/fonts/truetype/google-fonts/ofl/anton/Anton-Regular.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
FONT_BODY = [f"{_FD}/CrimsonText-Bold.ttf",
             "/usr/share/fonts/truetype/google-fonts/ofl/crimsontext/CrimsonText-Bold.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"]
GOLD = (233, 196, 120)
CREAM = (250, 242, 225)
XFADE = 0.45            # seconds of crossfade between pictures
CAP_Y = 1250            # caption block centre
CAP_H = 420             # caption region height
MAX_CHUNK_CHARS = 24    # words shown together


def font(paths, size):
    for p in paths:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


# ---------------------------------------------------------------- pictures
def paper_texture(w, h, seed=7):
    rng = np.random.default_rng(seed)
    base = cv2.resize(rng.random((h // 24, w // 24)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    mid = cv2.resize(rng.random((h // 6, w // 6)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    lum = np.clip(cv2.GaussianBlur(0.55 * base + 0.25 * mid + 0.2, (0, 0), 3), 0, 1)
    return cv2.merge([(18 + 40 * lum).astype(np.uint8), (24 + 52 * lum).astype(np.uint8),
                      (32 + 66 * lum).astype(np.uint8)])


def grade(img):
    """Warm documentary grade: gentle contrast, lifted blacks, warm tint.
    Black-and-white photos get a sepia tone."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    if hsv[:, :, 1].mean() < 28:  # essentially monochrome
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        g = cv2.createCLAHE(clipLimit=1.6, tileGridSize=(8, 8)).apply(g)
        lut = [np.clip(18 + np.arange(256) * k, 0, 255).astype(np.uint8) for k in (0.74, 0.86, 0.98)]
        return cv2.merge([cv2.LUT(g, lut[0]), cv2.LUT(g, lut[1]), cv2.LUT(g, lut[2])])
    x = np.arange(256, dtype=np.float32) / 255
    curve = 0.06 + 0.9 * (x + 0.12 * np.sin(2 * math.pi * x) * (1 - x))  # soft S, lifted blacks
    luts = [np.clip(255 * curve * k, 0, 255).astype(np.uint8) for k in (0.9, 0.97, 1.05)]
    b, g, r = cv2.split(img)
    return cv2.merge([cv2.LUT(b, luts[0]), cv2.LUT(g, luts[1]), cv2.LUT(r, luts[2])])


def cartoonize(img):
    """Modern cartoon look for real photos: flat smoothed colours, ink outlines,
    punchy saturation. Black-and-white photos get a bold two-tone colour pop."""
    h0, w0 = img.shape[:2]
    k = 900 / max(h0, w0)
    small = cv2.resize(img, (max(1, int(w0 * k)), max(1, int(h0 * k))), interpolation=cv2.INTER_AREA) if k < 1 else img.copy()
    gray0 = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    mono = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)[:, :, 1].mean() < 28
    if mono:
        # flatten + band the brightness, then map bands to navy -> teal -> warm gold
        g = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray0)
        for _ in range(4):
            g = cv2.bilateralFilter(g, 9, 50, 9)
        levels = 6
        g = (np.round(g.astype(np.float32) / 255 * (levels - 1)) / (levels - 1) * 255).astype(np.uint8)
        x = np.arange(256, dtype=np.float32) / 255
        stops = np.array([[60, 25, 15], [120, 110, 40], [150, 190, 210], [170, 235, 255]], np.float32)  # BGR
        pos = x * (len(stops) - 1)
        i0 = np.clip(pos.astype(int), 0, len(stops) - 2)
        f = (pos - i0)[:, None]
        lut = (stops[i0] * (1 - f) + stops[i0 + 1] * f).clip(0, 255).astype(np.uint8)
        flat = cv2.merge([cv2.LUT(g, lut[:, c].copy()) for c in range(3)])
    else:
        flat = small
        for _ in range(4):  # flatten texture, keep edges
            flat = cv2.bilateralFilter(flat, 9, 60, 9)
        q = 24  # posterize to cartoon colour bands
        flat = ((flat.astype(np.int16) // q) * q + q // 2).clip(0, 255).astype(np.uint8)
        hsv = cv2.cvtColor(flat, cv2.COLOR_BGR2HSV)
        hsv[:, :, 1] = cv2.convertScaleAbs(hsv[:, :, 1], alpha=1.45, beta=12)
        hsv[:, :, 2] = cv2.convertScaleAbs(hsv[:, :, 2], alpha=1.08, beta=6)
        flat = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    # ink outlines
    gray = cv2.medianBlur(gray0, 7)
    edges = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 9, 5)
    edges = cv2.erode(edges, np.ones((2, 2), np.uint8))
    out = cv2.bitwise_and(flat, flat, mask=edges)
    out = cv2.addWeighted(out, 0.85, flat, 0.15, 0)
    return cv2.resize(out, (w0, h0), interpolation=cv2.INTER_CUBIC) if k < 1 else out


def vivid(img):
    """Light pop for AI cartoon art: a little more contrast and saturation."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    hsv[:, :, 1] = cv2.convertScaleAbs(hsv[:, :, 1], alpha=1.12, beta=4)
    out = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    return cv2.convertScaleAbs(out, alpha=1.05, beta=-4)


def load_picture(path, kind="photo"):
    img = cv2.imread(path) if path else None
    if img is None:
        return paper_texture(W, H), "paper"
    ih, iw = img.shape[:2]
    # big enough for a 1.18x move at full resolution
    s = max(W * 1.18 / iw, H * 1.18 / ih)
    img = cv2.resize(img, (int(iw * s + 1), int(ih * s + 1)),
                     interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    style = os.environ.get("PHOTO_STYLE", "cartoon")
    if kind == "art":
        return vivid(img), "pic"
    return (cartoonize(img) if style == "cartoon" else grade(img)), "pic"


MOVES = ["in", "pan", "out", "pan", "in_up", "pan"]


def move_matrix(img, move, p):
    """Affine matrix mapping the picture to the frame at progress p (0..1)."""
    ih, iw = img.shape[:2]
    e = p * p * (3 - 2 * p)  # ease in/out
    cover = max(W / iw, H / ih)
    if move == "in":
        z, cx, cy = 1.04 + 0.12 * e, 0.5, 0.48
    elif move == "out":
        z, cx, cy = 1.16 - 0.12 * e, 0.5, 0.5
    elif move == "in_up":
        z, cx, cy = 1.05 + 0.10 * e, 0.5, 0.56 - 0.1 * e
    else:  # pan along the long side of the picture
        z = 1.06
        span_x = 1 - W / (iw * cover * z)
        span_y = 1 - H / (ih * cover * z)
        if span_x >= span_y:
            cx, cy = 0.5 + (e - 0.5) * span_x * 0.95, 0.5
        else:
            cx, cy = 0.5, 0.5 + (0.5 - e) * span_y * 0.95
    sc = cover * z
    # keep the crop inside the picture
    half_w, half_h = W / (2 * sc), H / (2 * sc)
    px = min(max(cx * iw, half_w), iw - half_w)
    py = min(max(cy * ih, half_h), ih - half_h)
    return np.float32([[sc, 0, W / 2 - sc * px], [0, sc, H / 2 - sc * py]])


# ---------------------------------------------------------------- overlays
def shade_mask():
    """Vignette + dark band behind the captions + top darkening, as multipliers."""
    y, x = np.ogrid[:H, :W]
    d = np.sqrt(((x - W / 2) / (W / 2)) ** 2 + ((y - H / 2) / (H / 2)) ** 2)
    v = np.clip(1.12 - 0.42 * d ** 1.8, 0.3, 1.0)
    band = 1 - 0.55 * np.exp(-((y - CAP_Y) / 330.0) ** 2)
    top = 1 - 0.45 * np.clip(1 - y / 330.0, 0, 1)
    bottom = 1 - 0.5 * np.clip((y - (H - 260)) / 260.0, 0, 1)
    m = (v * band * top * bottom * 255).astype(np.uint8)
    return cv2.merge([m, m, m])


def rgba_to_bgr_alpha(layer):
    arr = np.array(layer)
    return cv2.cvtColor(arr[:, :, :3], cv2.COLOR_RGB2BGR).astype(np.float32), arr[:, :, 3:4].astype(np.float32) / 255


def header_layer(date_label, part_label=""):
    layer = Image.new("RGBA", (W, 300), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f = font(FONT_HEAD, 44)
    lbl = "THE ODD ARCHIVE"
    tw = d.textlength(lbl, font=f)
    d.text(((W - tw) / 2 + 2, 120 + 3), lbl, font=f, fill=(0, 0, 0, 160))
    d.text(((W - tw) / 2, 120), lbl, font=f, fill=GOLD + (240,))
    if date_label:
        f2 = font(FONT_BODY, 40)
        tw2 = d.textlength(date_label, font=f2)
        d.text(((W - tw2) / 2, 178), date_label, font=f2, fill=CREAM + (215,))
    if part_label:
        f3 = font(FONT_HEAD, 38)
        tw3 = d.textlength(part_label, font=f3)
        x0, y0 = (W - tw3) / 2 - 18, 232
        d.rounded_rectangle([x0, y0, x0 + tw3 + 36, y0 + 54], radius=12, fill=(196, 52, 40, 230))
        d.text((x0 + 18, y0 + 4), part_label, font=f3, fill=(255, 245, 230, 255))
    return rgba_to_bgr_alpha(layer)


def credit_layer(text):
    layer = Image.new("RGBA", (W, 70), (0, 0, 0, 0))
    if text:
        d = ImageDraw.Draw(layer)
        f = font(FONT_BODY, 27)
        while d.textlength(text, font=f) > W - 80 and len(text) > 20:
            text = text[:-4] + "…"
        tw = d.textlength(text, font=f)
        d.text(((W - tw) / 2, 18), text, font=f, fill=(255, 255, 255, 150))
    return rgba_to_bgr_alpha(layer)


def stamp_layer(date_label):
    """Red rubber-stamp date badge for the hook slide."""
    size = 560
    layer = Image.new("RGBA", (size, 260), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    red = (196, 52, 40, 235)
    d.rounded_rectangle([12, 12, size - 12, 248], radius=22, outline=red, width=9)
    d.rounded_rectangle([30, 30, size - 30, 230], radius=14, outline=red, width=3)
    f = font(FONT_HEAD, 112)
    t = date_label or "ON THIS DAY"
    while d.textlength(t, font=f) > size - 90:
        f = font(FONT_HEAD, f.size - 6)
    tw = d.textlength(t, font=f)
    d.text(((size - tw) / 2, 130 - f.size * 0.62), t, font=f, fill=red)
    layer = layer.rotate(-8, resample=Image.BICUBIC, expand=True)
    # rough ink texture
    arr = np.array(layer)
    rng = np.random.default_rng(5)
    holes = rng.random(arr.shape[:2]) < 0.12
    arr[:, :, 3][holes] = (arr[:, :, 3][holes] * 0.35).astype(np.uint8)
    return cv2.cvtColor(arr[:, :, :3], cv2.COLOR_RGB2BGR).astype(np.float32), arr[:, :, 3:4].astype(np.float32) / 255


def chunks(words):
    """Split a slide's timed words into caption chunks of a few words."""
    out, cur = [], []
    for w in words:
        if cur and (len(" ".join(x["w"] for x in cur + [w])) > MAX_CHUNK_CHARS
                    or cur[-1]["w"][-1] in ".!?;:"):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    return out


class CaptionCache:
    """Caption images for (chunk, lit word) pairs, drawn once on demand."""

    def __init__(self):
        self.cache = {}

    def get(self, words, lit, hook):
        key = (tuple(w["w"] for w in words), lit, hook)
        if key in self.cache:
            return self.cache[key]
        layer = Image.new("RGBA", (W, CAP_H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        size = 112 if hook else 96
        f = font(FONT_HEAD, size)
        toks = [w["w"].upper() for w in words]
        lines = [[]]
        for i, t in enumerate(toks):
            trial = " ".join(toks[j] for j in lines[-1] + [i])
            if lines[-1] and d.textlength(trial, font=f) > W - 120:
                lines.append([])
            lines[-1].append(i)
        while len(lines) > 2 and size > 64:  # shrink if it wraps too much
            size -= 8
            f = font(FONT_HEAD, size)
            lines = [[]]
            for i, t in enumerate(toks):
                trial = " ".join(toks[j] for j in lines[-1] + [i])
                if lines[-1] and d.textlength(trial, font=f) > W - 120:
                    lines.append([])
                lines[-1].append(i)
        lh = int(size * 1.15)
        y = CAP_H / 2 - lh * len(lines) / 2
        space = d.textlength(" ", font=f)
        for ln in lines:
            widths = [d.textlength(toks[i], font=f) for i in ln]
            x = (W - (sum(widths) + space * (len(ln) - 1))) / 2
            for i, wdt in zip(ln, widths):
                col = GOLD if i == lit else CREAM
                d.text((x, y), toks[i], font=f, fill=col + (255,),
                       stroke_width=max(6, size // 14), stroke_fill=(12, 9, 6, 255))
                x += wdt + space
            y += lh
        val = rgba_to_bgr_alpha(layer)
        self.cache[key] = val
        return val


def blend_region(frame, rgb, alpha, y0, x0=0, opacity=1.0):
    h, w = rgb.shape[:2]
    y1, x1 = max(0, y0), max(0, x0)
    y2, x2 = min(H, y0 + h), min(W, x0 + w)
    if y2 <= y1 or x2 <= x1:
        return
    sr = rgb[y1 - y0:y2 - y0, x1 - x0:x2 - x0]
    sa = alpha[y1 - y0:y2 - y0, x1 - x0:x2 - x0] * opacity
    region = frame[y1:y2, x1:x2].astype(np.float32)
    frame[y1:y2, x1:x2] = (region * (1 - sa) + sr * sa).astype(np.uint8)


# ---------------------------------------------------------------- timing
def audio_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout.strip()
    return float(out) if out else 0.0


def ensure_timing(story, voice_path):
    """If narrate.py didn't time the slides (e.g. no voice), estimate it."""
    slides = story["slides"]
    if all("start" in s and "words" in s for s in slides):
        return
    t = 0.2
    for s in slides:
        n = len(s["text"].split())
        dur = max(2.2, 0.8 + n * 0.3)
        s["start"], s["end"] = t, t + dur
        ws, tt = [], t
        for w in s["text"].split():
            d = dur * max(2, len(w)) / max(1, sum(max(2, len(x)) for x in s["text"].split()))
            ws.append({"w": w, "t0": tt, "t1": tt + d})
            tt += d
        s["words"] = ws
        t += dur + 0.3


# ---------------------------------------------------------------- render
def render(story, out_path, voice_path=None):
    slides = story["slides"]
    ensure_timing(story, voice_path)
    total = slides[-1]["end"] + 0.9
    if voice_path:
        total = max(total, audio_duration(voice_path) + 0.4)
    nframes = int(total * FPS)

    # slide i is on screen from its start (minus half a crossfade) to the next start
    show = []
    for i, s in enumerate(slides):
        a = 0.0 if i == 0 else s["start"] - 0.15
        b = total if i == len(slides) - 1 else slides[i + 1]["start"] - 0.15
        show.append((a, b))

    pics = [load_picture(s.get("image"), s.get("kind", "photo")) for s in slides]
    moves = [MOVES[i % len(MOVES)] for i in range(len(slides))]
    shade = shade_mask()
    head_rgb, head_a = header_layer(story.get("date_label", ""), story.get("part_label", ""))
    credits = [credit_layer(s.get("credit", "")) for s in slides]
    stamp_rgb, stamp_a = stamp_layer(story.get("date_label", ""))
    caps = CaptionCache()
    slide_chunks = [chunks(s["words"]) for s in slides]

    rng = np.random.default_rng(3)
    grains = []
    for _ in range(6):
        g = cv2.resize(rng.normal(0, 3, (H // 2, W // 2)).astype(np.float32), (W, H))
        gp, gn = np.clip(g, 0, 255).astype(np.uint8), np.clip(-g, 0, 255).astype(np.uint8)
        grains.append((cv2.merge([gp, gp, gp]), cv2.merge([gn, gn, gn])))

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    if voice_path:
        cmd += ["-i", voice_path, "-af", "apad", "-c:a", "aac", "-b:a", "160k", "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-maxrate", "7M", "-bufsize", "14M",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", out_path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    for f in range(nframes):
        t = f / FPS
        # --- pictures (with crossfade)
        frame = None
        for i, (a, b) in enumerate(show):
            if not (a - XFADE / 2 <= t < b + XFADE / 2):
                continue
            img, _ = pics[i]
            p = min(1.0, max(0.0, (t - a + XFADE / 2) / (b - a + XFADE)))
            layer = cv2.warpAffine(img, move_matrix(img, moves[i], p), (W, H),
                                   flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            wgt = 1.0
            if i > 0 and t < a + XFADE / 2:
                wgt = (t - (a - XFADE / 2)) / XFADE
            if frame is None or wgt >= 1.0:
                frame = layer
            else:
                frame = cv2.addWeighted(layer, wgt, frame, 1 - wgt, 0)
        frame = cv2.multiply(frame, shade, scale=1 / 255)
        gp, gn = grains[f % 6]
        frame = cv2.subtract(cv2.add(frame, gp), gn)

        # --- header and progress bar
        blend_region(frame, head_rgb, head_a, 0)
        cv2.rectangle(frame, (0, 0), (int(W * t / total), 10), (120, 196, 233), -1)

        # --- which slide is being spoken
        cur = 0
        for i, s in enumerate(slides):
            if t >= s["start"] - 0.15:
                cur = i
        s = slides[cur]

        # hook stamp: slams in during the first slide
        if cur == 0 and t < s["end"] + 0.2:
            k = min(1.0, max(0.0, (t - 0.1) / 0.22))
            if k > 0:
                sc = 1.0 + 0.6 * (1 - k) ** 2
                sr = cv2.resize(stamp_rgb, None, fx=sc, fy=sc)
                sa = cv2.resize(stamp_a, None, fx=sc, fy=sc)
                if sa.ndim == 2:
                    sa = sa[:, :, None]
                h2, w2 = sr.shape[:2]
                fade = min(1.0, (s["end"] + 0.2 - t) / 0.25)
                blend_region(frame, sr, sa, 470 - h2 // 2, W // 2 - w2 // 2, opacity=min(k * 1.2, 1.0) * fade)

        # captions: the chunk being spoken, current word in gold, small pop-in
        chs = slide_chunks[cur]
        ci = 0
        for j, ch in enumerate(chs):
            if t >= ch[0]["t0"] - 0.08:
                ci = j
        ch = chs[ci]
        lit = 0
        for j, w in enumerate(ch):
            if t >= w["t0"]:
                lit = j
        if t > s["end"] + 0.05:
            lit = -1
        rgb, alpha = caps.get(ch, lit, cur == 0)
        age = t - (ch[0]["t0"] - 0.08)
        pop = 1.0 - 0.12 * max(0.0, 1 - age / 0.12)
        if pop < 0.999:
            rgb = cv2.resize(rgb, None, fx=pop, fy=pop)
            alpha = cv2.resize(alpha, None, fx=pop, fy=pop)[:, :, None]
        h2, w2 = rgb.shape[:2]
        blend_region(frame, rgb, alpha, CAP_Y - h2 // 2, (W - w2) // 2, opacity=min(1.0, age / 0.08))

        # credit for the picture on screen
        c_rgb, c_a = credits[cur]
        blend_region(frame, c_rgb, c_a, H - 120)

        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    proc.wait()
    if proc.returncode:
        raise SystemExit("ffmpeg failed")


if __name__ == "__main__":
    story = json.load(open(sys.argv[1]))
    render(story, sys.argv[2], sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] != "-" else None)
