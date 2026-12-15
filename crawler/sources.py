"""Extra, non-YouTube sources. Each one is optional and fails on its own."""
import json, re, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

from textutil import tokenize

IS_ASMR = re.compile(r"asmr|音フェチ|助眠", re.I)
DM = "https://api.dailymotion.com/"
DM_FIELDS = "id,title,description,owner.screenname,created_time,duration,url,thumbnail_360_url,language,explicit"
SEPIA = "https://sepiasearch.org/api/v1/search/videos"
UUID = re.compile(r"[0-9a-fA-F-]{36}")


class Gone(Exception):
    pass


def fetch(url):
    if not url.startswith("https://"):
        raise ValueError("refusing non-https URL")
    req = urllib.request.Request(url, headers={"User-Agent": "asmr-description-search"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read(5_000_000))
    except urllib.error.HTTPError as e:
        if e.code in (403, 404, 410):
            raise Gone()
        raise


def stamp(ts=None):
    return datetime.fromtimestamp(ts or time.time(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def record(src, vid, title, desc, who, published, secs, url, thumb, lang):
    if not IS_ASMR.search(f"{title}\n{desc}\n{who}") or not url.startswith("https://"):
        return None
    return {"id": f"{src}:{vid}", "src": src, "t": title, "d": desc, "c": f"{src}:{who}", "cn": who,
            "p": published, "s": int(secs or 0), "u": url,
            "th": thumb if (thumb or "").startswith("https://") else "",
            "l": (lang or "")[:2].lower(), "r": stamp()}


# ---------- Dailymotion ----------
def dm_record(v):
    if v.get("explicit"):
        return None
    desc = re.sub(r"<br\s*/?>", "\n", v.get("description") or "")
    return record("dm", v["id"], v.get("title") or "", desc, v.get("owner.screenname") or "",
                  stamp(v.get("created_time")), v.get("duration"), v.get("url") or "",
                  v.get("thumbnail_360_url"), v.get("language"))


def dailymotion_search(get, pages):
    for page in range(1, pages + 1):
        data = get(DM + "videos?" + urllib.parse.urlencode(
            {"search": "asmr", "sort": "recent", "limit": 100, "page": page, "fields": DM_FIELDS}))
        for v in data.get("list", []):
            yield dm_record(v)
        if not data.get("has_more"):
            break


def dailymotion_one(get, old):
    return dm_record(get(f"{DM}video/{urllib.parse.quote(old['id'][3:])}?fields={DM_FIELDS}"))


# ---------- PeerTube (found through the SepiaSearch directory) ----------
def pt_full(get, v):
    """Search results cut descriptions short, so ask the video's own server for the full text."""
    parts = urllib.parse.urlsplit(v["url"])
    uuid = v.get("uuid", "")
    if parts.scheme != "https" or not UUID.fullmatch(uuid):
        return None
    full = get(f"https://{parts.netloc}/api/v1/videos/{uuid}/description").get("description")
    return full if full is not None else v.get("description")


def pt_record(v, desc):
    if v.get("nsfw"):
        return None
    who = (v.get("channel") or v.get("account") or {}).get("displayName", "")
    thumb = v.get("thumbnailUrl")
    if not thumb and v.get("thumbnailPath"):
        parts = urllib.parse.urlsplit(v["url"])
        thumb = f"https://{parts.netloc}{v['thumbnailPath']}"
    return record("pt", v["uuid"], v.get("name") or "", desc or "", who,
                  (v.get("publishedAt") or "")[:19] + "Z", v.get("duration"), v["url"], thumb,
                  (v.get("language") or {}).get("id"))


def peertube_search(get, pages, known):
    for page in range(pages):
        data = get(SEPIA + "?" + urllib.parse.urlencode(
            {"search": "asmr", "start": page * 50, "count": 50, "nsfw": "false", "sort": "-publishedAt"}))
        for v in data.get("data", []):
            if f"pt:{v.get('uuid')}" in known:
                continue
            try:
                desc = pt_full(get, v)
            except Exception:
                continue  # one broken server must not stop the rest
            if desc is not None or not v.get("description"):
                yield pt_record(v, desc)
        if (page + 1) * 50 >= data.get("total", 0):
            break


def peertube_one(get, old):
    parts = urllib.parse.urlsplit(old["u"])
    v = get(f"https://{parts.netloc}/api/v1/videos/{old['id'][3:]}")
    v.setdefault("url", old["u"])
    return pt_record(v, pt_full(get, v))


# ---------- shared ----------
def fingerprint(v):
    return (" ".join(tokenize(v["t"])), v["s"] // 3)


def update(videos, blocked=(), get=fetch, pages=5, refresh=300, due_before=""):
    blocked = {b.casefold() for b in blocked}
    youtube = {fingerprint(v) for v in videos.values() if v.get("src", "yt") == "yt" and v["s"]}

    def keep(rec):
        # Same title and length as a YouTube video = most likely a copy.
        return rec and rec["cn"].casefold() not in blocked and fingerprint(rec) not in youtube

    for key in [k for k, v in videos.items() if v.get("src", "yt") != "yt" and not keep(v)]:
        del videos[key]

    jobs = [("Dailymotion", "dm", lambda: dailymotion_search(get, pages), dailymotion_one),
            ("PeerTube", "pt", lambda: peertube_search(get, pages, set(videos)), peertube_one)]
    for name, src, search, one in jobs:
        try:
            due = sorted((v for v in videos.values() if v.get("src") == src and v["r"] < due_before),
                         key=lambda v: v["r"])[:refresh]
            for old in due:
                try:
                    rec = one(get, old)
                except Gone:
                    rec = None
                except Exception:
                    continue  # temporary problem: retry next run, expiry is the backstop
                if keep(rec):
                    videos[old["id"]] = rec
                else:
                    videos.pop(old["id"], None)
            for rec in search():
                if keep(rec):
                    videos[rec["id"]] = rec
            print(f"{name}: {sum(v.get('src') == src for v in videos.values())} videos")
        except Exception as e:
            print(f"::warning::{name} skipped this run: {type(e).__name__} {e}")
