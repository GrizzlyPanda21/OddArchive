"""Backend for the one-tap TikTok posting page (docs/tiktok-post.html).

Runs inside the "TikTok post" GitHub Actions workflow, which the page starts.

  python tiktok_post.py info      (env NONCE)
      Reads the latest creator info from TikTok and writes it to the
      tiktok-ui branch (ui/info.json) for the page to show.

  python tiktok_post.py post      (env NONCE, REQ = request JSON)
      Posts one video with the choices the owner made on the page
      (title, privacy, interactions, disclosure, AI label), then follows the
      publish status and writes it to ui/status.json. Posted tags are kept
      in ui/posted.json so the page can hide them.

Env: TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET, TIKTOK_REFRESH_TOKEN,
     GH_TOKEN (workflow token with contents: write), REPO (owner/name).
A refreshed TikTok refresh token is written to out/new_tiktok_refresh.txt.
"""
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://open.tiktokapis.com/v2"
BRANCH = "tiktok-ui"
MB = 1024 * 1024


def http(method, url, body=None, headers=None, form=False):
    data = None
    if body is not None:
        data = urllib.parse.urlencode(body).encode() if form else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        txt = e.read().decode()
        try:
            return json.loads(txt)
        except ValueError:
            raise RuntimeError(f"{method} {url.split('?')[0]} -> {e.code}: {txt[:300]}")


def access_token():
    ck, cs, rt = (os.environ.get(k, "").strip() for k in
                  ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN"))
    if not (ck and cs and rt):
        raise RuntimeError("TikTok is not connected (secrets missing)")
    t = http("POST", f"{API}/oauth/token/", {"client_key": ck, "client_secret": cs,
                                            "grant_type": "refresh_token", "refresh_token": rt},
             {"Content-Type": "application/x-www-form-urlencoded"}, form=True)
    if not t.get("access_token"):
        raise RuntimeError(f"TikTok refused the saved login: {t.get('error')} {t.get('error_description')}")
    if t.get("refresh_token") and t["refresh_token"] != rt:
        os.makedirs("out", exist_ok=True)
        open("out/new_tiktok_refresh.txt", "w").write(t["refresh_token"])
    return t["access_token"], t.get("scope", "")


def tt(path, token, body):
    return http("POST", f"{API}{path}", body, {"Authorization": f"Bearer {token}",
                                               "Content-Type": "application/json; charset=UTF-8"})


def creator_info(token):
    r = tt("/post/publish/creator_info/query/", token, {})
    err = r.get("error", {})
    if err.get("code") not in (None, "ok"):
        raise RuntimeError(f"{err.get('code')}: {err.get('message')}")
    return r.get("data", {})


# ---------- tiny store on the tiktok-ui branch (read by the page) ----------
def gh(*args, inp=None):
    return subprocess.run(["gh", "api", *args], input=inp, capture_output=True, text=True)


def ensure_branch():
    repo = os.environ["REPO"]
    if gh(f"repos/{repo}/branches/{BRANCH}").returncode == 0:
        return
    sha = json.loads(gh(f"repos/{repo}/git/ref/heads/main").stdout)["object"]["sha"]
    gh(f"repos/{repo}/git/refs", "-X", "POST", "-f", f"ref=refs/heads/{BRANCH}", "-f", f"sha={sha}")


def read(path, default):
    r = gh(f"repos/{os.environ['REPO']}/contents/{path}?ref={BRANCH}")
    if r.returncode != 0:
        return default, None
    j = json.loads(r.stdout)
    return json.loads(base64.b64decode(j["content"]).decode()), j["sha"]


def write(path, obj):
    repo = os.environ["REPO"]
    for _ in range(4):
        _, sha = read(path, None)
        body = {"message": f"ui: {path}", "branch": BRANCH,
                "content": base64.b64encode(json.dumps(obj, indent=1).encode()).decode()}
        if sha:
            body["sha"] = sha
        r = gh(f"repos/{repo}/contents/{path}", "-X", "PUT", "--input", "-", inp=json.dumps(body))
        if r.returncode == 0:
            return
        time.sleep(2)
    raise RuntimeError(f"could not save {path}: {r.stderr[:200]}")


def status(nonce, state, msg, **extra):
    write("ui/status.json", {"nonce": nonce, "state": state, "message": msg,
                             "time": int(time.time()), **extra})


# ---------- actions ----------
def do_info(nonce):
    ensure_branch()
    try:
        token, scope = access_token()
        info = creator_info(token)
        write("ui/info.json", {"nonce": nonce, "ok": True, "time": int(time.time()),
                               "scope": scope, "info": info})
    except Exception as e:
        write("ui/info.json", {"nonce": nonce, "ok": False, "time": int(time.time()), "error": str(e)})
        raise


def mp4_duration(path):
    """Length in seconds from the MP4 'mvhd' box (no ffprobe needed)."""
    import struct
    with open(path, "rb") as f:
        data = f.read()
    i = data.find(b"mvhd")
    if i < 0:
        return 0.0
    ver = data[i + 4]
    if ver == 1:
        scale, length = struct.unpack(">IQ", data[i + 24:i + 36])
    else:
        scale, length = struct.unpack(">II", data[i + 16:i + 24])
    return length / scale if scale else 0.0


def chunks(size):
    """TikTok FILE_UPLOAD rules: chunks of 5-64 MB, the last one may hold the
    remainder (up to 128 MB); files under 5 MB go in one chunk."""
    if size <= 64 * MB:
        return size, 1
    chunk = 10 * MB
    return chunk, size // chunk


def do_post(nonce, req):
    ensure_branch()
    tag = req["tag"]
    posted, _ = read("ui/posted.json", [])
    if tag in posted:
        status(nonce, "failed", "This video was already posted.", tag=tag)
        return
    status(nonce, "working", "Checking your TikTok account...", tag=tag)
    token, _ = access_token()
    info = creator_info(token)

    privacy = req.get("privacy")
    if privacy not in info.get("privacy_level_options", []):
        raise RuntimeError("That privacy option isn't available for this account.")
    if req.get("branded") and privacy == "SELF_ONLY":
        raise RuntimeError("Branded content can't be private.")

    status(nonce, "working", "Downloading the video...", tag=tag)
    path = "out/post.mp4"
    os.makedirs("out", exist_ok=True)
    url = f"https://github.com/{os.environ['REPO']}/releases/download/{tag}/video.mp4"
    urllib.request.urlretrieve(url, path)
    size = os.path.getsize(path)

    max_sec = info.get("max_video_post_duration_sec")
    dur = mp4_duration(path)
    if max_sec and dur > max_sec:
        raise RuntimeError(f"The video is {dur:.0f}s; this account allows up to {max_sec}s.")

    chunk, count = chunks(size)
    post_info = {
        "title": req.get("title", "")[:2200],
        "privacy_level": privacy,
        "disable_comment": not req.get("comment"),
        "disable_duet": not req.get("duet"),
        "disable_stitch": not req.get("stitch"),
        "brand_organic_toggle": bool(req.get("your_brand")),
        "brand_content_toggle": bool(req.get("branded")),
        "is_aigc": bool(req.get("aigc", True)),
    }
    status(nonce, "working", "Sending the video to TikTok...", tag=tag)
    r = tt("/post/publish/video/init/", token, {
        "post_info": post_info,
        "source_info": {"source": "FILE_UPLOAD", "video_size": size,
                        "chunk_size": chunk, "total_chunk_count": count}})
    err = r.get("error", {})
    if err.get("code") != "ok":
        raise RuntimeError(f"TikTok said: {err.get('code')} - {err.get('message')}")
    pid, up = r["data"]["publish_id"], r["data"]["upload_url"]

    with open(path, "rb") as f:
        for i in range(count):
            start = i * chunk
            end = size - 1 if i == count - 1 else start + chunk - 1
            f.seek(start)
            data = f.read(end - start + 1)
            put = urllib.request.Request(up, data=data, method="PUT", headers={
                "Content-Type": "video/mp4", "Content-Length": str(len(data)),
                "Content-Range": f"bytes {start}-{end}/{size}"})
            urllib.request.urlopen(put, timeout=300).read()

    status(nonce, "working", "Uploaded. TikTok is processing it (this can take a few minutes)...",
           tag=tag, publish_id=pid)
    final = None
    for _ in range(60):
        time.sleep(10)
        s = tt("/post/publish/status/fetch/", token, {"publish_id": pid}).get("data", {})
        st = s.get("status")
        if st in ("PUBLISH_COMPLETE", "FAILED"):
            final = s
            break
    if final and final.get("status") == "PUBLISH_COMPLETE":
        posted.append(tag)
        write("ui/posted.json", posted[-200:])
        status(nonce, "done", "Posted! It may take a few minutes to appear on your profile.",
               tag=tag, publish_id=pid)
    elif final:
        raise RuntimeError(f"TikTok couldn't publish it: {final.get('fail_reason')}")
    else:
        posted.append(tag)
        write("ui/posted.json", posted[-200:])
        status(nonce, "done", "Sent. TikTok is still processing it; it should appear on your profile shortly.",
               tag=tag, publish_id=pid)


if __name__ == "__main__":
    action, nonce = sys.argv[1], os.environ.get("NONCE", "")[:64]
    try:
        if action == "info":
            do_info(nonce)
        elif action == "post":
            do_post(nonce, json.loads(os.environ.get("REQ") or "{}"))
    except Exception as e:
        if action == "post":
            try:
                status(nonce, "failed", str(e))
            except Exception:
                pass
        raise SystemExit(f"Error: {e}")
