"""Render a vertical (1080x1920) faceless 'weird history' short.

Usage: python render.py story.json out.mp4 [background.jpg] [voice.wav]

story.json:
{
  "date_label": "NOV 1932",          # small label at the top
  "slides": [                         # 4-8 short lines, first one is the hook
    {"text": "In 1932, Australia declared war on birds.", "seconds": 3.2},
    ...
  ],
  "credit": "Photo: Wikimedia Commons"   # optional, small text at the bottom
}

Visual style: dark sepia archive look, slow push-in on the background,
film grain, vignette, big caption cards that fade between slides.
If no background image is given, a procedural aged-paper texture is used.
If a voice file is given it becomes the soundtrack and slide timings are
stretched to fit it.
"""
import json
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import os

W, H, FPS = 1080, 1920, 30
_FD = os.environ.get("FONT_DIR", "fonts")
FONT_HEAD = [f"{_FD}/Anton-Regular.ttf",
             "/usr/share/fonts/truetype/google-fonts/ofl/anton/Anton-Regular.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
FONT_BODY_CANDIDATES = [
    f"{_FD}/CrimsonText-Bold.ttf",
    "/usr/share/fonts/truetype/google-fonts/ofl/crimsontext/CrimsonText-Bold.ttf",
    "/usr/share/fonts/truetype/google-fonts/ofl/crimsontext/CrimsonText-SemiBold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
]
GOLD = (233, 196, 120)
CREAM = (246, 236, 214)


def font(paths, size):
    for p in ([paths] if isinstance(paths, str) else paths):
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def paper_texture(w, h, seed=7):
    """Aged dark paper: low-frequency blotches + fibres, sepia toned."""
    rng = np.random.default_rng(seed)
    small = rng.random((h // 24, w // 24)).astype(np.float32)
    base = cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)
    mid = cv2.resize(rng.random((h // 6, w // 6)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    lum = 0.55 * base + 0.25 * mid + 0.2
    lum = cv2.GaussianBlur(lum, (0, 0), 3)
    lum = np.clip(lum, 0, 1)
    b = (18 + 40 * lum).astype(np.uint8)
    g = (24 + 52 * lum).astype(np.uint8)
    r = (32 + 66 * lum).astype(np.uint8)
    return cv2.merge([b, g, r])


def sepia_cover(img_bgr, w, h):
    """Crop-to-fill, then sepia + darken so captions stay readable."""
    ih, iw = img_bgr.shape[:2]
    s = max(w / iw, h / ih)
    img = cv2.resize(img_bgr, (int(iw * s + 1), int(ih * s + 1)), interpolation=cv2.INTER_AREA)
    y0 = (img.shape[0] - h) // 2
    x0 = (img.shape[1] - w) // 2
    img = img[y0:y0 + h, x0:x0 + w]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    lut_b = np.clip(np.arange(256) * 0.42, 0, 255).astype(np.uint8)
    lut_g = np.clip(np.arange(256) * 0.54, 0, 255).astype(np.uint8)
    lut_r = np.clip(np.arange(256) * 0.66, 0, 255).astype(np.uint8)
    return cv2.merge([cv2.LUT(gray, lut_b), cv2.LUT(gray, lut_g), cv2.LUT(gray, lut_r)])


def vignette(w, h):
    y, x = np.ogrid[:h, :w]
    d = np.sqrt(((x - w / 2) / (w / 2)) ** 2 + ((y - h / 2) / (h / 2)) ** 2)
    v = np.clip(1.15 - 0.55 * d ** 1.6, 0.25, 1.0)
    return (v * 255).astype(np.uint8)


def wrap(draw, text, fnt, max_w):
    words, lines, cur = text.split(), [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if draw.textlength(t, font=fnt) <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def caption_layer(text, is_hook, date_label, idx, total):
    """RGBA layer with the caption card for one slide."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    max_w = W - 170
    if is_hook:
        size = 104
        fnt = font(FONT_HEAD, size)
        lines = wrap(d, text.upper(), fnt, max_w)
        while len(lines) > 5 and size > 70:
            size -= 6
            fnt = font(FONT_HEAD, size)
            lines = wrap(d, text.upper(), fnt, max_w)
        lh = int(size * 1.12)
        color = CREAM
    else:
        size = 76
        fnt = font(FONT_BODY_CANDIDATES, size)
        lines = wrap(d, text, fnt, max_w)
        while len(lines) > 6 and size > 56:
            size -= 4
            fnt = font(FONT_BODY_CANDIDATES, size)
            lines = wrap(d, text, fnt, max_w)
        lh = int(size * 1.22)
        color = CREAM
    block_h = lh * len(lines)
    top = int(H * 0.5 - block_h / 2)
    # card behind text
    pad = 48
    widest = max(d.textlength(l, font=fnt) for l in lines)
    card = (int(W / 2 - widest / 2 - pad), top - pad, int(W / 2 + widest / 2 + pad), top + block_h + pad - int(size * 0.15))
    d.rounded_rectangle(card, radius=28, fill=(10, 8, 6, 165))
    d.rounded_rectangle(card, radius=28, outline=GOLD + (200,), width=3)
    y = top
    for l in lines:
        tw = d.textlength(l, font=fnt)
        d.text(((W - tw) / 2 + 3, y + 4), l, font=fnt, fill=(0, 0, 0, 200))
        d.text(((W - tw) / 2, y), l, font=fnt, fill=color + (255,))
        y += lh
    # header label
    small = font(FONT_HEAD, 46)
    lbl = f"THE ODD ARCHIVE  ·  {date_label}" if date_label else "THE ODD ARCHIVE"
    tw = d.textlength(lbl, font=small)
    d.text(((W - tw) / 2, 150), lbl, font=small, fill=GOLD + (235,))
    d.line([(W / 2 - 120, 222), (W / 2 + 120, 222)], fill=GOLD + (180,), width=3)
    # progress dots
    r, gap = 9, 34
    x0 = W / 2 - (total - 1) * gap / 2
    for i in range(total):
        cx = x0 + i * gap
        fill = GOLD + (255,) if i <= idx else (255, 255, 255, 70)
        d.ellipse([cx - r, H - 250 - r, cx + r, H - 250 + r], fill=fill)
    return np.array(layer)


def footer_layer(credit):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if credit:
        d = ImageDraw.Draw(layer)
        f = font(FONT_BODY_CANDIDATES, 30)
        tw = d.textlength(credit, font=f)
        d.text(((W - tw) / 2, H - 170), credit, font=f, fill=(255, 255, 255, 150))
    return np.array(layer)


def audio_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout.strip()
    return float(out) if out else 0.0


def render(story, out_path, bg_path=None, voice_path=None):
    slides = story["slides"]
    secs = [float(s.get("seconds", 3.0)) for s in slides]
    if voice_path:
        dur = audio_duration(voice_path)
        if dur > 0:
            k = (dur + 0.6) / sum(secs)
            secs = [s * k for s in secs]
    total_frames = int(sum(secs) * FPS)

    # background, drawn once at 112% so we can push in slowly
    BW, BH = int(W * 1.12), int(H * 1.12)
    bg = None
    if bg_path:
        img = cv2.imread(bg_path)
        if img is not None:
            bg = sepia_cover(img, BW, BH)
    if bg is None:
        bg = paper_texture(BW, BH)
    vig = vignette(W, H)
    vig3 = cv2.merge([vig, vig, vig])

    # grain: 6 precomputed frames cycled
    rng = np.random.default_rng(3)
    grains = [cv2.resize(rng.normal(0, 5, (H // 2, W // 2)).astype(np.float32), (W, H)).astype(np.int16) for _ in range(6)]

    caps = [caption_layer(s["text"], i == 0, story.get("date_label", ""), i, len(slides)) for i, s in enumerate(slides)]
    foot = footer_layer(story.get("credit", ""))
    foot_a = foot[:, :, 3:4].astype(np.float32) / 255
    foot_rgb = cv2.cvtColor(foot[:, :, :3], cv2.COLOR_RGB2BGR).astype(np.float32)

    cap_rgb = [cv2.cvtColor(c[:, :, :3], cv2.COLOR_RGB2BGR).astype(np.float32) for c in caps]
    cap_a = [c[:, :, 3:4].astype(np.float32) / 255 for c in caps]

    bounds, t = [], 0
    for s in secs:
        bounds.append((int(t * FPS), int((t + s) * FPS)))
        t += s

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    if voice_path:
        cmd += ["-i", voice_path, "-af", "apad", "-c:a", "aac", "-b:a", "160k", "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-maxrate", "6M", "-bufsize", "12M", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", out_path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    fade = int(0.35 * FPS)
    for f in range(total_frames):
        p = f / max(1, total_frames - 1)
        z = 1.0 + 0.10 * p  # slow push-in
        cw, ch = int(BW / z), int(BH / z)
        x0 = (BW - cw) // 2 + int(20 * np.sin(p * 3.1))
        y0 = (BH - ch) // 2
        frame = cv2.resize(bg[y0:y0 + ch, x0:x0 + cw], (W, H), interpolation=cv2.INTER_LINEAR)
        frame = cv2.multiply(frame, vig3, scale=1 / 255)
        frame = np.clip(frame.astype(np.int16) + grains[f % 6][:, :, None], 0, 255).astype(np.uint8)

        fr = frame.astype(np.float32)
        last = len(bounds) - 1
        for i, (a, b) in enumerate(bounds):
            fade_in = 1.0 if i == 0 else (f - a + fade / 2) / fade
            fade_out = 1.0 if i == last else (b + fade / 2 - f) / fade
            alpha = min(1.0, fade_in, fade_out)
            if alpha <= 0:
                continue
            aa = cap_a[i] * alpha
            fr = fr * (1 - aa) + cap_rgb[i] * aa
        fr = fr * (1 - foot_a) + foot_rgb * foot_a
        proc.stdin.write(fr.astype(np.uint8).tobytes())
    proc.stdin.close()
    proc.wait()
    if proc.returncode:
        raise SystemExit("ffmpeg failed")


if __name__ == "__main__":
    story = json.load(open(sys.argv[1]))
    render(story, sys.argv[2], sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] != "-" else None,
           sys.argv[4] if len(sys.argv) > 4 else None)
