"""Profile picture for The Odd Archive (1080x1080, reads well as a small circle)."""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

S = 1080
ANTON = "/usr/share/fonts/truetype/google-fonts/ofl/anton/Anton-Regular.ttf"
SERIF = "/usr/share/fonts/truetype/google-fonts/ofl/crimsontext/CrimsonText-SemiBoldItalic.ttf"
GOLD = (233, 196, 120)

img = Image.new("RGB", (S, S), (22, 17, 12))
# soft radial glow
y, x = np.ogrid[:S, :S]
d = np.sqrt((x - S / 2) ** 2 + (y - S / 2) ** 2) / (S / 2)
glow = np.clip(1 - d, 0, 1) ** 1.5
arr = np.array(img).astype(np.float32)
arr += glow[:, :, None] * np.array([40, 30, 18])
img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
dr = ImageDraw.Draw(img)

# double ring, like an archive stamp
dr.ellipse([90, 90, S - 90, S - 90], outline=GOLD, width=10)
dr.ellipse([130, 130, S - 130, S - 130], outline=GOLD, width=3)

# keyhole-shaped "O" mark: big question mark inside
big = ImageFont.truetype(ANTON, 400)
q = "?"
l, t_, r, b = dr.textbbox((0, 0), q, font=big)
gh = b - t_
top = 215 + (440 - gh) / 2  # centre the glyph between the ring and the name
dr.text(((S - (r - l)) / 2 - l, top - t_), q, font=big, fill=(246, 236, 214))

word = ImageFont.truetype(ANTON, 96)
t = "ODD ARCHIVE"
tw = dr.textlength(t, font=word)
dr.text(((S - tw) / 2, 680), t, font=word, fill=GOLD)

sub = ImageFont.truetype(SERIF, 54)
t = "history's strangest"
tw = dr.textlength(t, font=sub)
dr.text(((S - tw) / 2, 805), t, font=sub, fill=(220, 205, 175))

img.save("/home/claude/oddarchive/profile-picture.png")
img.resize((200, 200), Image.LANCZOS).save("/home/claude/oddarchive/profile-small-check.png")
