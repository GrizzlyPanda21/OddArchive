"""Pick today's weird-history story and write the short-video script.

Source of truth: Wikipedia's "On this day" feed (today's date). Claude only
rewrites what those articles say into short punchy slides; every number in
the script must appear in the source text, or the story is rejected and the
next candidate is tried.

Pictures: every slide gets its own picture, about half real archive photos
and half AI illustrations. Claude matches slides to the
freely licensed images on the story's Wikipedia articles, or names a Wikimedia
Commons search. Illustrations are drawn with FLUX schnell on Replicate (about
$0.003 each, needs REPLICATE_API_TOKEN); the caption says when AI art is used.

Writes: out/story.json (for narrate.py / render.py), out/caption.txt,
out/meta.json, out/img_*.jpg
"""
import datetime as dt
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "OddArchiveBot/1.0 (grizzlypanda.games@gmail.com)"
MODEL = os.environ.get("STORY_MODEL", "claude-haiku-5-5")
OUT = "out"
STATE = "state/posted.json"
FREE_LICENSES = ("public domain", "pd", "cc0", "cc by", "cc-by", "cc by-sa", "cc-by-sa")

# "hidden" theme (the daily Hidden History slot): Black historical figures and
# inventors, and little-known or secret histories. Other slots can still pick
# these stories when they are the oddest of the day.
THEME = os.environ.get("THEME", "").strip().lower()
HIDDEN = re.compile(
    r"(African[- ]American|Black (?:American|inventor|woman|man|pilot|soldier|scientist|entrepreneur|doctor|nurse)|"
    r"first Black|enslaved|abolition|Underground Railroad|Harlem|Tuskegee|Negro League|civil rights|"
    r"Juneteenth|HBCU|Freedmen|Reconstruction|inventor|invented|patent|secret|classified|"
    r"covert|declassified|little-known|forgotten|hidden)", re.I)

# "occult" theme (the late-night After Dark slot): witchcraft, magic, sorcery,
# curses, events people blamed on the supernatural, and creepy true stories
# (haunted places, eerie disappearances, unsolved mysteries, chilling crimes). These are rarely tied
# to today's date, so the slot draws from Wikipedia categories and searches.
OCCULT_CATEGORIES = [
    "Witch trials", "Witch trials in England", "Witch trials in Scotland", "Witch trials in Germany",
    "People executed for witchcraft", "People accused of witchcraft", "Witch hunting", "Witchcraft",
    "Grimoires", "Curses", "Mass psychogenic illness", "Unexplained disappearances",
    "Magic (supernatural)", "Alleged cursed objects", "Ghosts", "Folk magic",
    "Reportedly haunted locations", "Reportedly haunted locations in the United States",
    "Reportedly haunted locations in the United Kingdom", "Ghost ships", "Unsolved deaths",
    "Unidentified decedents", "People who disappeared mysteriously", "Mysterious disappearances",
    "Unexplained phenomena", "Ghost towns", "Body snatching"]
OCCULT_SEARCHES = [
    "accused of witchcraft trial", "sorcery trial history", "dancing plague", "cursed object legend",
    "believed to be bewitched", "witch hunt executed", "unexplained phenomenon history",
    "alleged supernatural event", "demonic possession case history", "folk magic charm history",
    "haunted house history", "ghost ship found abandoned", "mysterious disappearance never found",
    "unsolved death mystery", "creepy unexplained history", "abandoned asylum history"]

# Grim history is welcome (told respectfully). Only these topics are skipped,
# because TikTok and Instagram suppress them heavily.
AVOID = re.compile(r"\b(rape|raped|sexual (?:assault|abuse)|suicides?|child abuse|paedophil|pedophil)\b", re.I)
ART_SHARE = float(os.environ.get("ART_SHARE", "0.7"))  # share of slides drawn as cartoon art
QUEUE = "state/queue.json"   # later parts of a multi-part story, posted in the next slots
MAX_SLIDES = 14              # about 80 seconds of narration


def get_json(url, data=None, headers=None):
    h = {"User-Agent": UA, "Accept": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def on_this_day(day):
    url = f"https://en.wikipedia.org/api/rest_v1/feed/onthisday/selected/{day:%m}/{day:%d}"
    events = get_json(url).get("selected", [])
    url2 = f"https://en.wikipedia.org/api/rest_v1/feed/onthisday/events/{day:%m}/{day:%d}"
    try:
        events += get_json(url2).get("events", [])[:60]
    except Exception:
        pass
    if THEME == "hidden":
        # people born today: inventors and pioneers whose stories are rarely told
        for kind in ("births", "deaths"):
            try:
                feed = get_json(f"https://en.wikipedia.org/api/rest_v1/feed/onthisday/{kind}/{day:%m}/{day:%d}")
                for e in feed.get(kind, []):
                    e = dict(e)
                    e["text"] = ("Born on this day: " if kind == "births" else "Died on this day: ") + e.get("text", "")
                    events.append(e)
            except Exception:
                pass
    return events


def candidates(events, posted):
    seen, out = set(posted), []
    for i, e in enumerate(events):
        pages = e.get("pages") or []
        if not pages or not e.get("year"):
            continue
        main = pages[0]
        key = main.get("titles", {}).get("canonical") or main.get("title", "")
        text = e.get("text", "") + " " + " ".join(p.get("extract", "") for p in pages[:3])
        if key in seen or AVOID.search(text):
            continue
        seen.add(key)
        out.append({"id": len(out), "year": e["year"], "event": e.get("text", ""),
                    "article": key,
                    "pages": [p.get("titles", {}).get("canonical") or p.get("title", "") for p in pages[:3]],
                    "extracts": [p.get("extract", "")[:700] for p in pages[:2]],
                    "image": (main.get("originalimage") or main.get("thumbnail") or {}).get("source"),
                    "url": main.get("content_urls", {}).get("desktop", {}).get("page", "")})
    if THEME == "hidden":
        def fits(c):
            return bool(HIDDEN.search(c["event"] + " " + " ".join(c["extracts"])))
        out = sorted(out, key=lambda c: not fits(c))
        print(f"hidden-history theme: {sum(fits(c) for c in out)} matching stories")
        for i, c in enumerate(out):
            c["id"] = i
    return out[:30]


def occult_candidates(posted):
    """Witchcraft, magic and unexplained-history articles not posted before."""
    api = "https://en.wikipedia.org/w/api.php?"
    titles = set()
    for cat in OCCULT_CATEGORIES:
        try:
            r = get_json(api + urllib.parse.urlencode({
                "action": "query", "format": "json", "list": "categorymembers", "cmtype": "page",
                "cmlimit": 200, "cmtitle": "Category:" + cat}))
            titles.update(m["title"] for m in r["query"]["categorymembers"])
        except Exception as e:
            print("category failed:", cat, e)
    for q in OCCULT_SEARCHES:
        try:
            r = get_json(api + urllib.parse.urlencode({
                "action": "query", "format": "json", "list": "search", "srlimit": 20, "srsearch": q}))
            titles.update(h["title"] for h in r["query"]["search"])
        except Exception as e:
            print("search failed:", q, e)
    seen = set(posted)
    titles = [t for t in titles if t.replace(" ", "_") not in seen
              and not t.startswith(("List of", "Timeline of", "Index of", "Outline of"))]
    random.shuffle(titles)
    print(f"after-dark theme: {len(titles)} witchcraft/magic/unexplained articles to choose from")
    out = []
    for i in range(0, min(len(titles), 80), 20):
        try:
            r = get_json(api + urllib.parse.urlencode({
                "action": "query", "format": "json", "prop": "extracts", "exintro": 1, "explaintext": 1,
                "exlimit": 20, "redirects": 1, "titles": "|".join(titles[i:i + 20])}))
        except Exception as e:
            print("extracts failed:", e)
            continue
        for pg in r["query"]["pages"].values():
            ext = (pg.get("extract") or "").strip()
            if len(ext) < 250 or AVOID.search(ext) or "may refer to" in ext[:200]:
                continue
            m = re.search(r"\b(1[0-9]{3}|[5-9][0-9]{2})\b", ext)
            key = pg["title"].replace(" ", "_")
            out.append({"id": len(out), "year": m.group(1) if m else "", "event": pg["title"],
                        "article": key, "pages": [key], "extracts": [ext[:900]], "image": None,
                        "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(key)})
        if len(out) >= 25:
            break
    return out[:25]


PROMPT = """You write scripts for "The Odd Archive", a faceless TikTok/Instagram page about history's weirdest true moments. Your videos must be FUN, CATCHY and impossible to scroll past, while staying 100% true.

Below are today's "on this day" events with their Wikipedia text. Pick the ones with the biggest "wait, WHAT?" factor: absurd, funny, surprising, oddly specific, shocking or hard to believe. Dark and grim history is fine too (disasters, crimes, wars, strange deaths) when it has a jaw-dropping angle. Write scripts for your TOP 3.

How to write each script (it is read aloud by an upbeat narrator over pictures):
- 6 or 7 slides, one idea per slide, written for the ear: short punchy sentences, contractions, everyday words, like telling a friend the wildest thing you just learned.
- Slide 1 = THE HOOK, under 10 words. Open a curiosity gap or make a bold, true claim that sounds fake. Never start with "On this day" or a date. Good hooks: "Australia once declared war on birds. The birds won." / "This man got paid to eat a bicycle."
- Slides 2-5 (8-16 words each) build the story with momentum. Use open loops and turns like "But here's the weird part.", "It gets stranger.", "And then...". Keep the year in the story early so viewers know when it happened. Light, playful humor is great; it must come from how you tell it, never from made-up details.
- Second-to-last slide = the twist or payoff, the most surprising fact.
- Last slide = a short punchline, wry observation or question that makes people want to comment (not "follow").
- Grim or tragic stories: keep the hook and twists, but be respectful. No jokes about victims, no graphic or gory detail. Real victims (people who died, vanished or were harmed, and their families): never speculate about what happened to them, never invite viewers to guess, theorize or play detective about their fate, and never name or hint at suspects the source does not name. Comment questions must be about the history, the era or the oddity (e.g. how a town reacted, how the case changed things), not about guessing a real person's fate.
- Use ONLY facts stated in that event's text. No outside facts, no guesses, no exaggeration beyond the source. Keep every number exactly as written in the source. No emojis, no hashtags, no parentheses or abbreviations in slides.
- date_label: month and year, e.g. "DEC 1903".
- caption: first line is a punchy hook or question (under 12 words), then one sentence of context, then a question that sparks debate in the comments, then 5 hashtags (#history #weirdhistory #historyfacts plus 2 specific ones).

Return ONLY JSON: {"scripts":[{"id": <event id>, "date_label": "...", "slides": ["...", ...], "caption": "..."}, ...]}

EVENTS:
"""


HIDDEN_NOTE = """

TODAY IS A "HIDDEN HISTORY" VIDEO. Strongly prefer stories about:
- Black historical figures, pioneers and inventors and what they achieved (especially lesser-known people and inventions everyone uses but few know the origin of),
- secret, covert, forgotten or little-known histories ("the part they left out of the textbook").
Frame it as a reveal ("You use this every day. You've never heard her name."). Only call someone Black or African American if the source text says so, and never invent details. If none of today's events fit, pick the oddest story instead.
"""

OCCULT_NOTE = """

TONIGHT IS AN "ODD ARCHIVE AFTER DARK" VIDEO: witchcraft, magic, sorcery, curses, strange rituals, events that people at the time could not explain or blamed on the supernatural, and creepy true stories (haunted places, ghost ships, eerie disappearances, unsolved mysteries, chilling crimes). These stories are NOT tied to today's date (ignore "on this day"); give the year or century when the text has it.
Tone: eerie, atmospheric, a little spine-tingling, like a campfire story. Tell what people believed and did ("the village was convinced...", "they called it witchcraft"), and the real-world outcome. Never claim magic or curses are real; when the source offers an explanation, use it as the twist. Be respectful to people who were persecuted or executed. Unsolved disappearances and deaths of real people: tell the documented facts only, no theories, and the caption question must not ask viewers what happened to them.
"""

GENERAL_NOTE = """

Variety: when today's events include a surprising, little-known story about a Black historical figure or inventor, or a secret or forgotten history, give it a fair chance. These are great stories for this channel.
"""


def ask_claude(cands):
    key = os.environ["ANTHROPIC_API_KEY"]
    body = json.dumps({
        "model": MODEL, "max_tokens": 12000,
        "messages": [{"role": "user", "content": PROMPT.replace("\nEVENTS:\n", (HIDDEN_NOTE if THEME == "hidden" else OCCULT_NOTE if THEME == "occult" else GENERAL_NOTE) + "\nEVENTS:\n") + json.dumps(
            [{k: c[k] for k in ("id", "year", "event", "extracts")} for c in cands], ensure_ascii=False)}],
    }).encode()
    res = get_json("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    text = "".join(b.get("text", "") for b in res.get("content", []) if b.get("type") == "text")
    if not text.strip():
        print("Empty reply from Claude | stop_reason:", res.get("stop_reason"),
              "| blocks:", [b.get("type") for b in res.get("content", [])],
              "| usage:", res.get("usage"), "| error:", res.get("error"))
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group(0))["scripts"] if m else []
    except (ValueError, KeyError) as e:
        print("Could not read Claude's reply:", e, "| start:", text[:300].replace("\n", " "))
        return []


NUM = re.compile(r"\d[\d,\.]*")


def numbers_ok(script, cand):
    """Every number in the slides must appear in the source text."""
    source = (cand["event"] + " " + " ".join(cand["extracts"]) + " " + cand.get("long", "")
              + f" {cand['year']}").replace(",", "")
    for s in script["slides"]:
        for n in NUM.findall(s):
            n = n.rstrip(".,").replace(",", "")
            if n and n not in source:
                return False, n
    return True, None


def valid(script, cand):
    sl = script.get("slides") or []
    if not 5 <= len(sl) <= MAX_SLIDES:
        return False, "slide count"
    if any(len(s.split()) > 26 for s in sl):
        return False, "slide too long"
    ok, bad = numbers_ok(script, cand)
    if not ok:
        return False, f"number {bad} not in source"
    return True, None


COMMONS = "https://commons.wikimedia.org/w/api.php"
SKIP_FILE = re.compile(r"(logo|icon|flag|coat[_ ]of[_ ]arms|seal[_ ]of|signature|map[_ ]|locator|"
                       r"symbol|emblem|commons-|wiki|edit-clear|question_book|ambox|portal)", re.I)


def clean_html(v):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", v or "")).strip()


def file_info(titles):
    """imageinfo for up to 50 File: titles -> list of usable, freely licensed images."""
    out = []
    for i in range(0, len(titles), 40):
        q = COMMONS + "?" + urllib.parse.urlencode({
            "action": "query", "format": "json", "prop": "imageinfo",
            "iiprop": "extmetadata|url|size|mime", "iiurlwidth": 1600,
            "titles": "|".join(titles[i:i + 40])})
        try:
            pages = get_json(q)["query"]["pages"]
        except Exception as e:
            print("commons lookup failed:", e)
            continue
        for pg in pages.values():
            ii = (pg.get("imageinfo") or [None])[0]
            if not ii or ii.get("mime") not in ("image/jpeg", "image/png", "image/tiff", "image/webp"):
                continue
            if min(ii.get("width", 0), ii.get("height", 0)) < 450:
                continue
            meta = ii.get("extmetadata", {})
            lic = clean_html(meta.get("LicenseShortName", {}).get("value", ""))
            if not any(f in lic.lower() for f in FREE_LICENSES):
                continue
            if "nc" in lic.lower().replace("-", " ").split() or "nd" in lic.lower().replace("-", " ").split():
                continue
            artist = clean_html(meta.get("Artist", {}).get("value", ""))
            artist = re.sub(r"(?i)no machine-readable author provided\.?\s*", "", artist)
            artist = re.sub(r"(?i)\s*assumed \(based on copyright claims\)\.?", "", artist).strip(" .;-") or "Unknown"
            out.append({"file": pg["title"], "url": ii.get("thumburl") or ii.get("url"),
                        "desc": clean_html(meta.get("ImageDescription", {}).get("value", ""))[:160],
                        "credit": f"{artist[:40]} / Wikimedia Commons ({lic})"})
    return out


def article_images(titles):
    files = []
    for t in titles:
        if not t:
            continue
        q = ("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "format": "json", "prop": "images", "imlimit": 40, "titles": t.replace("_", " ")}))
        try:
            for pg in get_json(q)["query"]["pages"].values():
                for im in pg.get("images", []):
                    f = im["title"]
                    if f not in files and not SKIP_FILE.search(f) and not f.lower().endswith((".svg", ".gif", ".ogg", ".webm", ".pdf")):
                        files.append(f)
        except Exception as e:
            print("article images failed for", t, e)
    return file_info(files[:60])


def commons_search(query, exclude):
    q = COMMONS + "?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "list": "search", "srnamespace": 6, "srlimit": 8,
        "srsearch": f"{query} filetype:bitmap"})
    try:
        hits = [h["title"] for h in get_json(q).get("query", {}).get("search", [])]
    except Exception as e:
        print("commons search failed:", e)
        return None
    for im in file_info([h for h in hits if not SKIP_FILE.search(h)]):
        if im["file"] not in exclude:
            return im
    return None


VISUAL_PROMPT = """You are picking pictures for a short history video. Each slide below is shown over one picture for 3-5 seconds.

The video mixes REAL archive pictures with modern cartoon AI ILLUSTRATIONS, mostly illustrations (about 70%):
- Use a real picture ("use": "photo") when the slide is about a real person, place, building or object and a matching picture exists in PICTURES (or is likely on Wikimedia Commons).
- Use an illustration ("use": "art") for dramatic moments, actions and scenes no camera caught, or anything without a matching real picture. Aim for about 70% of the slides as art; use real pictures mainly for the key real person, place or object.

For EVERY slide return:
- "use": "photo" or "art".
- "image": the number of the picture from PICTURES that clearly shows what the slide is about, or null. Only choose a picture whose file name or description really matches (the right person, place, object or event). Avoid using the same picture on two slides in a row.
- "search": if "image" is null, 2-5 words to search Wikimedia Commons for a real photo or painting of the slide's subject (e.g. "Steelers 1972 Three Rivers Stadium"), or null.
- "art": a vivid one-sentence scene description for an illustrator (always fill this in, it is also the backup). Describe the action, setting, era, mood and camera angle; no text, no logos, no close-up faces of real people.

STORY ({year}): {article}
SLIDES:
{slides}

PICTURES:
{pictures}

Return ONLY JSON: {{"slides":[{{"use": "photo", "image": 0, "search": null, "art": "..."}}, ...]}} with exactly {n} entries."""


def ask_visuals(cand, slides, pics):
    key = os.environ["ANTHROPIC_API_KEY"]
    prompt = VISUAL_PROMPT.format(
        year=cand["year"], article=cand["article"].replace("_", " "), n=len(slides),
        slides="\n".join(f"{i}. {t}" for i, t in enumerate(slides)),
        pictures="\n".join(f"{i}. {p['file'][5:]} :: {p['desc']}" for i, p in enumerate(pics)) or "(none)")
    body = json.dumps({"model": MODEL, "max_tokens": 4000,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    try:
        res = get_json("https://api.anthropic.com/v1/messages", data=body, headers={
            "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        text = "".join(b.get("text", "") for b in res.get("content", []) if b.get("type") == "text")
        plan = json.loads(re.search(r"\{.*\}", text, re.S).group(0))["slides"]
    except Exception as e:
        print("visual plan failed:", e)
        plan = []
    plan = (plan + [{}] * len(slides))[:len(slides)]
    return [p if isinstance(p, dict) else {} for p in plan]


ART_STYLE = ("modern 2D cartoon illustration, bold clean outlines, vibrant saturated colors, expressive characters, "
             "dynamic composition, cinematic lighting, trendy animated-series style, eye-catching, "
             "historically accurate costumes and setting, vertical composition, no text, no words, no letters")
ART_STYLE_DARK = ("modern 2D cartoon illustration, spooky and eerie, bold clean outlines, moody purples, teals and "
                  "glowing highlights, fog and shadows, stylish animated-series look, eye-catching, "
                  "historically accurate setting, vertical composition, no gore, no text, no words, no letters")


def ai_art(prompt, path):
    tok = os.environ.get("REPLICATE_API_TOKEN")
    if not tok:
        return False
    model = os.environ.get("ART_MODEL", "black-forest-labs/flux-schnell")
    style = ART_STYLE_DARK if THEME == "occult" else ART_STYLE
    body = json.dumps({"input": {"prompt": f"{prompt}. {style}", "aspect_ratio": "9:16",
                                 "output_format": "jpg", "num_outputs": 1, "go_fast": True}}).encode()
    try:
        res = None
        for attempt in range(5):  # new Replicate accounts are rate limited: wait and retry on 429
            try:
                res = get_json(f"https://api.replicate.com/v1/models/{model}/predictions", data=body, headers={
                    "Authorization": f"Bearer {tok}", "Content-Type": "application/json", "Prefer": "wait=60"})
                break
            except urllib.error.HTTPError as e:
                if e.code != 429 or attempt == 4:
                    raise
                wait = int(e.headers.get("Retry-After") or 0) or 10 * (attempt + 1)
                print(f"Replicate busy (429), retrying in {wait}s")
                time.sleep(min(wait, 30))
        for _ in range(30):
            if res.get("status") in ("succeeded", "failed", "canceled"):
                break
            time.sleep(2)
            res = get_json(res["urls"]["get"], headers={"Authorization": f"Bearer {tok}"})
        outp = res.get("output")
        url = outp[0] if isinstance(outp, list) else outp
        if res.get("status") != "succeeded" or not url:
            print("AI art failed:", res.get("status"), res.get("error"))
            return False
        download(url, path)
        return True
    except Exception as e:
        print("AI art failed:", e)
        return False


def download(url, path):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r, open(path, "wb") as f:
        f.write(r.read())


def balance_mix(plan):
    """Keep the photo/art mix near ART_SHARE, whatever Claude returned."""
    n = len(plan)
    for p in plan:
        if p.get("use") not in ("photo", "art"):
            p["use"] = "photo" if isinstance(p.get("image"), int) else "art"
    target = max(1, round(n * ART_SHARE))
    arts = [i for i, p in enumerate(plan) if p["use"] == "art"]
    # too few illustrations: turn photo slides without a matched picture into art first
    spread = list(range(0, n, 2)) + list(range(1, n, 2))  # every other slide first
    for i in sorted(spread, key=lambda i: isinstance(plan[i].get("image"), int)):
        if len(arts) >= target:
            break
        if plan[i]["use"] == "photo":
            plan[i]["use"] = "art"
            arts.append(i)
    # too many: give slides with a matched picture back to photos
    for i in range(n):
        if len(arts) <= target + 1:
            break
        if plan[i]["use"] == "art" and isinstance(plan[i].get("image"), int):
            plan[i]["use"] = "photo"
            arts.remove(i)
    print("mix:", "".join("A" if p["use"] == "art" else "P" for p in plan))


def pick_pictures(cand, slides):
    """One picture per slide, about half real photos and half AI art (when
    REPLICATE_API_TOKEN is set). Falls back photo <-> art, then reuse."""
    art_test = os.environ.get("ART_TEST") == "true"  # preview switch: AI art on every slide
    pics = [] if art_test else article_images(cand.get("pages") or [cand["article"]])
    print(f"{len(pics)} freely licensed pictures on the articles" + (" (art test)" if art_test else ""))
    plan = ask_visuals(cand, slides, pics)
    have_art = bool(os.environ.get("REPLICATE_API_TOKEN"))
    if have_art and not art_test:
        balance_mix(plan)
    chosen, used = [], set()
    for i, (text, p) in enumerate(zip(slides, plan)):
        path = f"{OUT}/img_{i}.jpg"
        art = p.get("art") or f"A scene from {cand['year']}: {text}"
        want_art = art_test or (have_art and p.get("use") == "art")
        if want_art and ai_art(art, path):
            chosen.append({"path": path, "kind": "art", "credit": "AI illustration"})
            continue
        pic = None
        n = p.get("image")
        if isinstance(n, int) and 0 <= n < len(pics) and (not chosen or chosen[-1].get("file") != pics[n]["file"]):
            pic = pics[n]
        if not pic and p.get("search") and not art_test:
            pic = commons_search(p["search"], used)
        if pic:
            try:
                download(pic["url"], path)
                used.add(pic["file"])
                chosen.append({"path": path, "kind": "photo", "file": pic["file"], "credit": pic["credit"]})
                continue
            except Exception as e:
                print("download failed:", e)
        if not want_art and ai_art(art, path):
            chosen.append({"path": path, "kind": "art", "credit": "AI illustration"})
            continue
        # nothing new: reuse an unused article picture, else the previous slide's picture
        spare = next((q for q in pics if q["file"] not in used), None)
        if spare:
            try:
                download(spare["url"], path)
                used.add(spare["file"])
                chosen.append({"path": path, "kind": "photo", "file": spare["file"], "credit": spare["credit"]})
                continue
            except Exception:
                pass
        chosen.append(dict(chosen[-1]) if chosen else {"path": None, "kind": "none", "credit": ""})
    kinds = [c["kind"] for c in chosen]
    print("pictures:", ", ".join(kinds))
    return chosen


JUDGE_PROMPT = """You are the editor of "The Odd Archive", a TikTok/Instagram page of weird true history. Score each script below from 1 to 10 on:
- odd: how strange, surprising or "wait, WHAT?" the story itself is
- twist: how strong the turn or payoff near the end is (a reveal, irony, or unexpected outcome)
- hook: how hard the first slide makes it to scroll past
- hidden: how much it reveals hidden history: a little-known Black historical figure or inventor, or a secret/forgotten story (1 if not at all)
- eerie: how creepy it is, or how much it is about witchcraft, magic, sorcery, curses, hauntings or the unexplained (1 if not at all)
Be tough: an ordinary historical fact with no surprise scores 3 or less on odd.

Return ONLY JSON: {"scores":[{"n": <script number>, "odd": 0, "twist": 0, "hook": 0, "hidden": 0, "eerie": 0}, ...]}

SCRIPTS:
"""


def judge(scripts):
    """Ask Claude to grade the scripts; returns a score per script (higher is better)."""
    if len(scripts) < 2:
        return [0] * len(scripts)
    key = os.environ["ANTHROPIC_API_KEY"]
    text = "\n\n".join(f"{i}. " + " / ".join(sc["slides"]) for i, sc in enumerate(scripts))
    body = json.dumps({"model": MODEL, "max_tokens": 2000,
                       "messages": [{"role": "user", "content": JUDGE_PROMPT + text}]}).encode()
    try:
        res = get_json("https://api.anthropic.com/v1/messages", data=body, headers={
            "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        out = "".join(b.get("text", "") for b in res.get("content", []) if b.get("type") == "text")
        rows = json.loads(re.search(r"\{.*\}", out, re.S).group(0))["scores"]
    except Exception as e:
        print("judge failed, keeping Claude's order:", e)
        return [0] * len(scripts)
    score = [0.0] * len(scripts)
    for r in rows:
        try:
            i = int(r["n"])
            score[i] = 1.2 * float(r.get("odd", 0)) + float(r.get("twist", 0)) + 0.8 * float(r.get("hook", 0))
            score[i] += (2.0 if THEME == "hidden" else 0.3) * float(r.get("hidden", 0))
            score[i] += (2.0 if THEME == "occult" else 0.0) * float(r.get("eerie", 0))
        except (KeyError, ValueError, IndexError, TypeError):
            pass
    return score


def long_source(cand):
    """Plain text of the story's main Wikipedia article(s), for longer scripts."""
    out = []
    for t in (cand.get("pages") or [cand["article"]])[:2]:
        q = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "format": "json", "prop": "extracts", "explaintext": 1,
            "exsectionformat": "plain", "redirects": 1, "titles": t.replace("_", " ")})
        try:
            for pg in get_json(q)["query"]["pages"].values():
                txt = re.split(r"\n(?:See also|References|Notes|External links|Further reading)\n", pg.get("extract", ""))[0]
                out.append(txt.strip())
        except Exception as e:
            print("full article fetch failed:", t, e)
    return "\n\n".join(out)[:9000]


EXPAND_PROMPT = """You write scripts for "The Odd Archive" (weird and dark true history, TikTok/Instagram, read aloud by an upbeat narrator over pictures). Below is a draft script and the FULL Wikipedia text of the story.

Decide how much story there really is, then write the final script:
- "single": a simple story. 6-8 slides (about 35 seconds).
- "long": a richer story with several surprising turns. 9-13 slides (up to about 80 seconds).
- "series": only if the story is genuinely too big and dramatic for one video. 2 or 3 parts, each 7-11 slides. Part 1 opens with the hook; later parts open with a one-slide recap hook ("Last time, ..."). Every part except the last ends on a cliffhanger slide. The last part ends with the payoff.

Rules (same as the draft): written for the ear, short punchy slides of 6-20 words, one idea per slide, open loops and twists, hook under 10 words that sounds fake but is true, no "On this day" opener. Grim stories are fine but respectful: no jokes about victims, no graphic detail. Real victims (people who died, vanished or were harmed, and their families): never speculate about what happened to them, never invite viewers to guess, theorize or play detective about their fate, and never name or hint at suspects the source does not name. Comment questions must be about the history, the era or the oddity (e.g. how a town reacted, how the case changed things), not about guessing a real person's fate. Use ONLY facts from the text below, keep every number exactly as written there, never invent details. No emojis, hashtags, parentheses or abbreviations in slides.
Each part gets its own caption: a punchy first line (under 12 words), one sentence of context, a question that sparks comments, then 5 hashtags (#history #weirdhistory #historyfacts plus 2 specific ones). For a series, start each caption with "Part N of M:".

Return ONLY JSON: {"format": "single|long|series", "date_label": "MON YYYY", "parts": [{"slides": ["...", ...], "caption": "..."}, ...]}

DRAFT SCRIPT:
{draft}

FULL TEXT ({article}, {year}):
{text}
"""


def expand(sc, cand):
    """Rewrite the winning draft at the right length, from the full article."""
    cand["long"] = long_source(cand)
    if len(cand["long"]) < 400:
        return None
    key = os.environ["ANTHROPIC_API_KEY"]
    prompt = (EXPAND_PROMPT.replace("{draft}", "\n".join(sc["slides"]))
              .replace("{article}", cand["article"].replace("_", " "))
              .replace("{year}", str(cand["year"])).replace("{text}", cand["long"]))
    body = json.dumps({"model": MODEL, "max_tokens": 8000,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    try:
        res = get_json("https://api.anthropic.com/v1/messages", data=body, headers={
            "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        text = "".join(b.get("text", "") for b in res.get("content", []) if b.get("type") == "text")
        plan = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
        parts = [p for p in plan.get("parts", []) if isinstance(p, dict) and p.get("slides")][:3]
    except Exception as e:
        print("expand failed, using the draft:", e)
        return None
    for i, p in enumerate(parts):
        ok, why = valid({"slides": p["slides"]}, cand)
        if not ok:
            print(f"expanded part {i + 1} failed checks ({why}), using the draft")
            return None
    if not parts:
        return None
    print(f"format: {plan.get('format')} | parts: {len(parts)} | slides: {[len(p['slides']) for p in parts]}")
    return {"date_label": plan.get("date_label") or sc.get("date_label"), "parts": parts}


def produce(cand, slides, caption_text, date_label, posted, day, part=None, total=None, first=True):
    """Pictures, story.json, caption and meta for one video (one part of a series)."""
    if part and total and part < total:
        outro = f"Part {part + 1} drops next. Follow so you don't miss it."
    else:
        outro = "Follow for more history that sounds fake, but isn't."
    slides = list(slides) + [outro]
    pictures = pick_pictures(cand, slides[:-1])
    pictures.append(dict(pictures[0]))  # outro goes back to the opening picture
    story = {"date_label": date_label or str(cand["year"]),
             "part_label": f"PART {part} OF {total}" if part and total and total > 1 else "",
             "slides": [{"text": t, "image": pc["path"], "kind": pc["kind"],
                         "credit": ("Photo: " + pc["credit"]) if pc["kind"] == "photo" else pc["credit"]}
                        for t, pc in zip(slides, pictures)]}
    caption = caption_text.strip()
    if part and total and part < total:
        caption += f"\n\nPart {part + 1} is coming next. Follow so you don't miss it."
    caption += f"\n\nSource: Wikipedia, \"{cand['article'].replace('_', ' ')}\"."
    credits = []
    for pc in pictures:
        if pc["kind"] == "photo" and pc["credit"] not in credits:
            credits.append(pc["credit"])
    if credits:
        caption += "\nImages: " + "; ".join(credits)[:900]
    if any(pc["kind"] == "art" for pc in pictures):
        caption += "\nSome illustrations are AI-generated."
    caption += "\nNarration: AI voice."
    json.dump(story, open(f"{OUT}/story.json", "w"), indent=2)
    open(f"{OUT}/caption.txt", "w").write(caption)
    open(f"{OUT}/narration.txt", "w").write("\n".join(slides))
    json.dump({"article": cand["article"], "url": cand["url"], "year": cand["year"],
               "date": day.isoformat(), "part": part, "parts": total,
               "pictures": [pc["kind"] for pc in pictures]}, open(f"{OUT}/meta.json", "w"), indent=2)
    if first:
        posted.append(cand["article"])
        json.dump(posted[-2000:], open(STATE, "w"), indent=0)
    print(f"Picked: {cand['article']} ({cand['year']})" + (f" part {part}/{total}" if total and total > 1 else ""))


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs("state", exist_ok=True)
    posted = json.load(open(STATE)) if os.path.exists(STATE) else []
    day = dt.date.fromisoformat(os.environ["STORY_DATE"]) if os.environ.get("STORY_DATE") else dt.date.today()

    # a multi-part story in progress always goes first
    queue = json.load(open(QUEUE)) if os.path.exists(QUEUE) else []
    if queue:
        item = queue.pop(0)
        json.dump(queue, open(QUEUE, "w"), indent=1)
        print(f"Continuing series: {item['cand']['article']} part {item['part']}/{item['total']}")
        produce(item["cand"], item["slides"], item["caption"], item["date_label"], posted, day,
                part=item["part"], total=item["total"], first=False)
        return

    cands = occult_candidates(posted) if THEME == "occult" else []
    if len(cands) < 5:
        cands = candidates(on_this_day(day), posted)
    if not cands:
        sys.exit("No usable events today")
    by_id = {c["id"]: c for c in cands}
    scripts = ask_claude(cands)
    if not scripts:
        print("No scripts in the first reply, asking again")
        scripts = ask_claude(cands)
    print(f"{len(cands)} candidate events, {len(scripts)} scripts from Claude")

    good = []
    for sc in scripts:
        try:
            cand = by_id.get(int(str(sc.get("id")).strip()))
        except ValueError:
            cand = None
        if not cand:
            print("Skipped a script with unknown id:", repr(sc.get("id")))
            continue
        ok, why = valid(sc, cand)
        if not ok:
            print(f"Rejected '{cand['article']}': {why}")
            continue
        good.append((sc, cand))
    if good:
        scores = judge([sc for sc, _ in good])
        for (sc, cand), sco in zip(good, scores):
            print(f"Editor score {sco:.1f}: {cand['article']} | hook: {sc['slides'][0]}")
        good = [g for _, g in sorted(zip(scores, good), key=lambda x: -x[0])]
    for sc, cand in good:
        plan = expand(sc, cand)
        if not plan:
            produce(cand, sc["slides"], sc["caption"], sc.get("date_label"), posted, day)
            return
        parts, total = plan["parts"], len(plan["parts"])
        keep = {k: cand[k] for k in ("article", "pages", "year", "url", "event", "extracts")}
        produce(cand, parts[0]["slides"], parts[0].get("caption") or sc["caption"], plan["date_label"],
                posted, day, part=1 if total > 1 else None, total=total if total > 1 else None)
        if total > 1:
            queue = [{"cand": keep, "slides": p["slides"], "caption": p.get("caption") or sc["caption"],
                      "date_label": plan["date_label"], "part": i + 2, "total": total}
                     for i, p in enumerate(parts[1:])]
            json.dump(queue, open(QUEUE, "w"), indent=1)
            print(f"Queued parts 2-{total} for the next slots")
        return
    sys.exit("All scripts failed checks today")


if __name__ == "__main__":
    main()
