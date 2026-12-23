"""Pick today's weird-history story and write the short-video script.

Source of truth: Wikipedia's "On this day" feed (today's date). Claude only
rewrites what those articles say into short punchy slides; every number in
the script must appear in the source text, or the story is rejected and the
next candidate is tried.

Writes: out/story.json (for render.py), out/caption.txt, out/meta.json
"""
import datetime as dt
import json
import os
import re
import sys
import urllib.parse
import urllib.request

UA = "OddArchiveBot/1.0 (grizzlypanda.games@gmail.com)"
MODEL = os.environ.get("STORY_MODEL", "claude-haiku-5-5")
OUT = "out"
STATE = "state/posted.json"
FREE_LICENSES = ("public domain", "pd", "cc0", "cc by", "cc-by", "cc by-sa", "cc-by-sa")

# Topics we skip: grim or divisive stories don't fit the channel and get suppressed.
AVOID = re.compile(
    r"\b(massacre|genocide|terror|bomb|shooting|murder|assassinat|execut|rape|suicide|"
    r"holocaust|lynch|abuse|pandemic|earthquake|tsunami|crash|killed|deaths?)\b", re.I)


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
                    "extracts": [p.get("extract", "")[:700] for p in pages[:2]],
                    "image": (main.get("originalimage") or main.get("thumbnail") or {}).get("source"),
                    "url": main.get("content_urls", {}).get("desktop", {}).get("page", "")})
    return out[:30]


PROMPT = """You write scripts for "The Odd Archive", a faceless TikTok/Instagram page about history's weirdest true moments.

Below are today's "on this day" events with their Wikipedia text. Rank them by how surprising, funny or bizarre they are to a general audience (avoid grim, violent, political or tragic stories). Then write scripts for your TOP 3 choices.

Rules for each script:
- Use ONLY facts stated in that event's text. No outside facts, no guesses. Keep every number exactly as written in the source.
- 6 or 7 slides. Slide 1 is a hook under 12 words that makes people stop scrolling. Slides 2-6 tell the story in plain words, 8-18 words each. Last slide is a short payoff or twist (not "follow").
- No emojis in slides. No exaggeration beyond the source.
- date_label: month and year, e.g. "DEC 1903".
- caption: 1-2 sentences + a question to drive comments + 5 hashtags (#history #weirdhistory #historyfacts plus 2 specific ones).

Return ONLY JSON: {"scripts":[{"id": <event id>, "date_label": "...", "slides": ["...", ...], "caption": "..."}, ...]}

EVENTS:
"""


def ask_claude(cands):
    key = os.environ["ANTHROPIC_API_KEY"]
    body = json.dumps({
        "model": MODEL, "max_tokens": 12000,
        "messages": [{"role": "user", "content": PROMPT + json.dumps(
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
    source = (cand["event"] + " " + " ".join(cand["extracts"]) + f" {cand['year']}").replace(",", "")
    for s in script["slides"]:
        for n in NUM.findall(s):
            n = n.rstrip(".,").replace(",", "")
            if n and n not in source:
                return False, n
    return True, None


def valid(script, cand):
    sl = script.get("slides") or []
    if not 5 <= len(sl) <= 8:
        return False, "slide count"
    if any(len(s.split()) > 26 for s in sl):
        return False, "slide too long"
    ok, bad = numbers_ok(script, cand)
    if not ok:
        return False, f"number {bad} not in source"
    return True, None


def image_credit(image_url):
    """Return (url, credit) if the image is freely licensed on Commons, else (None, None)."""
    if not image_url:
        return None, None
    name = urllib.parse.unquote(image_url.split("/")[-1])
    name = re.sub(r"^\d+px-", "", name)
    q = ("https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo"
         "&iiprop=extmetadata|url&iiurlwidth=1600&titles=" + urllib.parse.quote("File:" + name))
    try:
        pages = get_json(q)["query"]["pages"]
        info = next(iter(pages.values()))["imageinfo"][0]
    except Exception:
        return None, None  # not on Commons (e.g. non-free Wikipedia upload): don't use it
    meta = info.get("extmetadata", {})
    lic = (meta.get("LicenseShortName", {}).get("value", "") or "").lower()
    if not any(lic.startswith(f) or f in lic for f in FREE_LICENSES):
        return None, None
    artist = re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", "") or "Unknown").strip()
    credit = f"Image: {artist[:40]} / Wikimedia Commons ({meta.get('LicenseShortName', {}).get('value', '')})"
    return info.get("thumburl") or info.get("url"), credit


def download(url, path):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r, open(path, "wb") as f:
        f.write(r.read())


def seconds_for(text):
    return round(max(2.4, min(5.0, 0.95 + len(text.split()) * 0.27)), 2)


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs("state", exist_ok=True)
    posted = json.load(open(STATE)) if os.path.exists(STATE) else []
    day = dt.date.fromisoformat(os.environ["STORY_DATE"]) if os.environ.get("STORY_DATE") else dt.date.today()

    cands = candidates(on_this_day(day), posted)
    if not cands:
        sys.exit("No usable events today")
    by_id = {c["id"]: c for c in cands}
    scripts = ask_claude(cands)
    if not scripts:
        print("No scripts in the first reply, asking again")
        scripts = ask_claude(cands)
    print(f"{len(cands)} candidate events, {len(scripts)} scripts from Claude")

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
        img_url, credit = image_credit(cand["image"])
        bg = None
        if img_url:
            try:
                download(img_url, f"{OUT}/bg.jpg")
                bg = f"{OUT}/bg.jpg"
            except Exception as e:
                print("image download failed:", e)
        slides = sc["slides"] + ["Follow for more of history's strangest moments."]
        story = {"date_label": sc.get("date_label", str(cand["year"])),
                 "slides": [{"text": s, "seconds": seconds_for(s)} for s in slides],
                 "credit": credit or ""}
        caption = sc["caption"].strip()
        caption += f"\n\nSource: Wikipedia, \"{cand['article'].replace('_', ' ')}\"."
        if credit:
            caption += f"\n{credit}"
        caption += "\nNarration: AI voice."
        json.dump(story, open(f"{OUT}/story.json", "w"), indent=2)
        open(f"{OUT}/caption.txt", "w").write(caption)
        open(f"{OUT}/narration.txt", "w").write("\n".join(slides[:-1]) + "\nFollow for more of history's strangest moments.")
        json.dump({"article": cand["article"], "url": cand["url"], "year": cand["year"],
                   "date": day.isoformat(), "background": bg}, open(f"{OUT}/meta.json", "w"), indent=2)
        posted.append(cand["article"])
        json.dump(posted[-2000:], open(STATE, "w"), indent=0)
        print(f"Picked: {cand['article']} ({cand['year']})")
        return
    sys.exit("All scripts failed checks today")


if __name__ == "__main__":
    main()
