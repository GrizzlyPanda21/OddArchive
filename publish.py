"""Post today's video.

Instagram: published as a Reel through the official Instagram API (Instagram
Login). Needs a Professional (Creator/Business) account.
TikTok: sent to your TikTok drafts (inbox) through the official Content
Posting API; open TikTok and tap Post. (Direct public posting needs TikTok to
audit the app first.)

Each platform is skipped quietly if its secrets aren't set yet.
Refreshed tokens are written to out/new_*.txt so the workflow can save them.

Env:
  VIDEO_PATH, VIDEO_URL (public URL of the same file, for Instagram)
  IG_USER_ID, IG_ACCESS_TOKEN
  TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET, TIKTOK_REFRESH_TOKEN
  YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN, YOUTUBE_ON ("true" to upload)

YouTube: uploaded as a public Short through the YouTube Data API. YouTube locks
uploads from unaudited API projects as private, so this stays off (YOUTUBE_ON
repo variable) until the API audit is approved.
"""
import json
import os
import time
import urllib.parse
import urllib.request



def http(method, url, data=None, headers=None, raw=None):
    body = raw if raw is not None else (urllib.parse.urlencode(data).encode() if data else None)
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            txt = r.read().decode() or "{}"
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {url.split('?')[0]} -> {e.code}: {e.read().decode()[:400]}")
    return json.loads(txt)


# ---------------- Instagram ----------------
def instagram(video_url, caption):
    uid = (os.environ.get("IG_USER_ID") or "").strip()
    tok = (os.environ.get("IG_ACCESS_TOKEN") or "").strip().strip('"').strip("'")
    if tok.lower().startswith("bearer "):
        tok = tok[7:].strip()
    if not (uid and tok):
        print("Instagram: not set up yet, skipped")
        return
    # Instagram Login tokens start with IG; tokens from Meta's Unified/Facebook
    # login start with EA and only work on graph.facebook.com.
    fb_style = tok.startswith("EA")
    graph = os.environ.get("IG_GRAPH") or (
        "https://graph.facebook.com/v23.0" if fb_style else "https://graph.instagram.com/v23.0")
    print(f"Instagram: token type {'Facebook-style' if fb_style else 'Instagram'}, length {len(tok)}")
    if not fb_style:
        # keep the 60-day token alive (refresh is allowed once it is 24h+ old)
        try:
            r = http("GET", "https://graph.instagram.com/refresh_access_token?" + urllib.parse.urlencode(
                {"grant_type": "ig_refresh_token", "access_token": tok}))
            if r.get("access_token") and r["access_token"] != tok:
                tok = r["access_token"]
                open("out/new_ig_token.txt", "w").write(tok)
        except Exception as e:
            print("Instagram token refresh skipped:", e)

    c = http("POST", f"{graph}/{uid}/media", {
        "media_type": "REELS", "video_url": video_url, "caption": caption,
        "share_to_feed": "true", "access_token": tok})
    cid = c["id"]
    for _ in range(40):  # up to ~10 minutes of processing
        st = http("GET", f"{graph}/{cid}?" + urllib.parse.urlencode(
            {"fields": "status_code,status", "access_token": tok}))
        code = st.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram processing failed: {st}")
        time.sleep(15)
    else:
        raise RuntimeError("Instagram processing timed out")
    p = http("POST", f"{graph}/{uid}/media_publish", {"creation_id": cid, "access_token": tok})
    print("Instagram: published reel", p.get("id"))


# ---------------- TikTok ----------------
def tiktok(video_path):
    ck, cs, rt = (os.environ.get(k) for k in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN"))
    if not (ck and cs and rt):
        print("TikTok: not set up yet, skipped")
        return
    if os.environ.get("TIKTOK_MODE", "").strip().lower() == "direct":
        print("TikTok: ready on the posting page (https://grizzlypanda21.github.io/OddArchive/tiktok-post.html)")
        return
    t = http("POST", "https://open.tiktokapis.com/v2/oauth/token/", {
        "client_key": ck, "client_secret": cs, "grant_type": "refresh_token", "refresh_token": rt},
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    access = t["access_token"]
    if t.get("refresh_token") and t["refresh_token"] != rt:
        open("out/new_tiktok_refresh.txt", "w").write(t["refresh_token"])

    size = os.path.getsize(video_path)
    init = http("POST", "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/",
                raw=json.dumps({"source_info": {"source": "FILE_UPLOAD", "video_size": size,
                                                "chunk_size": size, "total_chunk_count": 1}}).encode(),
                headers={"Authorization": f"Bearer {access}", "Content-Type": "application/json; charset=UTF-8"})
    up = init["data"]["upload_url"]
    with open(video_path, "rb") as f:
        data = f.read()
    req = urllib.request.Request(up, data=data, method="PUT", headers={
        "Content-Type": "video/mp4", "Content-Length": str(size),
        "Content-Range": f"bytes 0-{size - 1}/{size}"})
    urllib.request.urlopen(req, timeout=300).read()
    print("TikTok: sent to drafts (open TikTok, add the AI-generated label, tap Post)")


# ---------------- YouTube Shorts ----------------
def youtube(video_path, caption):
    cid, cs, rt = (os.environ.get(k, "").strip() for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))
    if os.environ.get("YOUTUBE_ON", "").strip().lower() != "true":
        print("YouTube: switched off (set the YOUTUBE_ON variable to true once the API audit is approved)")
        return
    if not (cid and cs and rt):
        print("YouTube: not set up yet, skipped")
        return
    t = http("POST", "https://oauth2.googleapis.com/token", {
        "client_id": cid, "client_secret": cs, "refresh_token": rt, "grant_type": "refresh_token"})
    access = t["access_token"]

    lines = [l.strip() for l in caption.splitlines() if l.strip()]
    title = lines[0] if lines else "The Odd Archive"
    for ch in "<>":
        title = title.replace(ch, "")
    title = (title[:88].rstrip() + " #Shorts") if "#shorts" not in title.lower() else title[:100]
    desc = caption.replace("<", "").replace(">", "")[:4900]
    tags = [w.lstrip("#") for w in caption.split() if w.startswith("#") and len(w) > 1][:10]
    meta = {"snippet": {"title": title, "description": desc, "tags": tags + ["history", "shorts"],
                        "categoryId": "27"},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False,
                       "embeddable": True}}
    size = os.path.getsize(video_path)
    req = urllib.request.Request(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        data=json.dumps(meta).encode(), method="POST", headers={
            "Authorization": f"Bearer {access}", "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            up = r.headers["Location"]
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"YouTube upload start -> {e.code}: {e.read().decode()[:400]}")
    with open(video_path, "rb") as f:
        data = f.read()
    req = urllib.request.Request(up, data=data, method="PUT", headers={
        "Content-Type": "video/mp4", "Content-Length": str(size)})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            vid = json.loads(r.read().decode()).get("id")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"YouTube upload -> {e.code}: {e.read().decode()[:400]}")
    print(f"YouTube: published Short https://youtube.com/shorts/{vid}")


if __name__ == "__main__":
    caption = open("out/caption.txt").read()
    errors = []
    for name, fn, arg in (("instagram", instagram, os.environ.get("VIDEO_URL", "")),
                          ("tiktok", tiktok, os.environ.get("VIDEO_PATH", "out/video.mp4")),
                          ("youtube", youtube, os.environ.get("VIDEO_PATH", "out/video.mp4"))):
        try:
            fn(arg) if name == "tiktok" else fn(arg, caption)
        except Exception as e:
            errors.append(f"{name}: {e}")
            print("ERROR", name, e)
    if errors:
        raise SystemExit("; ".join(errors))
