"""Quota-aware ASMR crawler for the YouTube Data API v3."""
import gzip, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request, zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import sources

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("STATE_DIR", ROOT / "state"))
API = "https://www.googleapis.com/youtube/v3/"
SHARDS = 16

# Per run. The workflow runs 4x a day; Google's defaults are 100 searches and 10,000 units a day.
RUN_SEARCHES = int(os.environ.get("RUN_SEARCHES", 24))
RUN_UNITS = int(os.environ.get("RUN_UNITS", 2200))
MAX_VIDEOS = int(os.environ.get("MAX_VIDEOS", 200_000))
REFRESH_DAYS, EXPIRE_DAYS = 25, 30  # API policy: refresh or delete within 30 days

IS_ASMR = re.compile(r"asmr|音フェチ|助眠", re.I)
LINKED = re.compile(r"youtube\.com/(?:channel/(UC[\w-]{22})|(@[\w.-]{3,30}))", re.I)


class OutOfQuota(Exception):
    pass


def now():
    return datetime.now(timezone.utc)


def stamp(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def lines(name):
    path = ROOT / name
    if not path.exists():
        return []
    rows = (l.strip() for l in path.read_text(encoding="utf-8").splitlines())
    return [l for l in rows if l and not l.startswith("#")]


def channel_ref(entry):
    """Accept @handle, a UC... id, or a youtube.com channel link."""
    m = re.search(r"youtube\.com/(?:channel/(UC[\w-]{22})|(@[^/?#\s]+))", entry)
    if m:
        entry = m.group(1) or urllib.parse.unquote(m.group(2))
    return entry


def seconds(iso):
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


class Client:
    def __init__(self, key, units, searches):
        self.key, self.units, self.searches = key, units, searches

    def get(self, method, **params):
        if method == "search":
            if self.searches <= 0:
                raise OutOfQuota("search budget")
            self.searches -= 1
        else:
            if self.units <= 0:
                raise OutOfQuota("unit budget")
            self.units -= 1
        return self._http(method, params)

    def _http(self, method, params):
        req = urllib.request.Request(
            API + method + "?" + urllib.parse.urlencode(params),
            headers={"X-goog-api-key": self.key},  # keeps the key out of URLs and logs
        )
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", "replace")
                if e.code in (403, 429) and ("quota" in body.lower() or "ratelimit" in body.lower()):
                    raise OutOfQuota("YouTube says the quota is used up")
                if e.code == 404:
                    return {"items": [], "missing": True}
                if e.code < 500:
                    raise RuntimeError(f"{method} failed: HTTP {e.code}\n{body[:500]}")
            except (urllib.error.URLError, TimeoutError):
                pass
            time.sleep(2 ** attempt)
        raise RuntimeError(f"{method} failed after retries")


# ---------- state ----------
def load_state():
    videos = {}
    for f in sorted(STATE.glob("videos-*.jsonl.gz")):
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            for line in fh:
                v = json.loads(line)
                videos[v["id"]] = v
    meta_path = STATE / "meta.json.gz"
    meta = json.loads(gzip.decompress(meta_path.read_bytes())) if meta_path.exists() else {}
    meta.setdefault("channels", {})
    meta.setdefault("backfill", {"month": 0, "query": 0})
    meta.setdefault("rotation", 0)
    return videos, meta


def save_state(videos, meta):
    STATE.mkdir(parents=True, exist_ok=True)
    buckets = [[] for _ in range(SHARDS)]
    for vid, v in videos.items():
        buckets[zlib.crc32(vid.encode()) % SHARDS].append(json.dumps(v, ensure_ascii=False))
    for i, rows in enumerate(buckets):
        with gzip.open(STATE / f"videos-{i:02d}.jsonl.gz", "wt", encoding="utf-8") as fh:
            fh.write("".join(r + "\n" for r in rows))
    (STATE / "meta.json.gz").write_bytes(gzip.compress(json.dumps(meta).encode()))


class Crawler:
    def __init__(self, client, videos, meta):
        self.api, self.videos, self.meta = client, videos, meta
        self.channels = meta["channels"]

    def channel(self, cid):
        return self.channels.setdefault(cid, {"checked": "", "page": None, "done": False,
                                              "scanned": 0, "hits": 0, "skipped": []})

    # ---------- videos ----------
    def details(self, ids):
        """Fetch full records (full description) for ids; add ASMR ones, drop dead ones."""
        added = []
        for i in range(0, len(ids), 50):
            batch = ids[i:i + 50]
            data = self.api.get("videos", part="snippet,contentDetails,status", id=",".join(batch))
            seen = set()
            for item in data.get("items", []):
                s, c = item["snippet"], item.get("contentDetails", {})
                vid = item["id"]
                text = "\n".join([s.get("title", ""), s.get("description", ""),
                                  s.get("channelTitle", ""), " ".join(s.get("tags", []))])
                if (item.get("status", {}).get("privacyStatus", "public") != "public"
                        or c.get("contentRating", {}).get("ytRating") == "ytAgeRestricted"
                        or s.get("liveBroadcastContent") == "upcoming"
                        or not IS_ASMR.search(text)):
                    continue
                seen.add(vid)
                leads = self.meta.setdefault("leads", {})
                for cid, handle in LINKED.findall(s.get("description", "")):
                    lead = cid or handle.rstrip(".").lower()
                    if lead not in leads and len(leads) < 100_000:
                        leads[lead] = False  # False = not looked at yet
                if vid not in self.videos:
                    added.append(vid)
                    ch = self.channel(s["channelId"])
                    ch["hits"] += 1
                self.videos[vid] = {
                    "id": vid, "t": s.get("title", ""), "d": s.get("description", ""),
                    "c": s.get("channelId", ""), "cn": s.get("channelTitle", ""),
                    "p": s.get("publishedAt", ""), "s": seconds(c.get("duration")),
                    "r": stamp(now()),
                    "l": (s.get("defaultAudioLanguage") or s.get("defaultLanguage") or "")[:2].lower(),
                }
            for vid in set(batch) - seen:  # deleted, private, or no longer matches
                self.videos.pop(vid, None)
        return added

    def refresh(self, max_units):
        cutoff = stamp(now() - timedelta(days=REFRESH_DAYS))
        due = sorted((v for v in self.videos.values() if v["r"] < cutoff and v.get("src", "yt") == "yt"), key=lambda v: v["r"])
        self.details([v["id"] for v in due[:max_units * 50]])

    def expire(self):
        cutoff = stamp(now() - timedelta(days=EXPIRE_DAYS))
        for vid in [k for k, v in self.videos.items() if v["r"] < cutoff]:
            del self.videos[vid]

    # ---------- discovery ----------
    def search(self, q, page=None, **extra):
        params = dict(part="id", type="video", q=q, maxResults=50, order="date",
                      safeSearch="moderate", **extra)
        if page:
            params["pageToken"] = page
        data = self.api.get("search", **params)
        ids = [i["id"]["videoId"] for i in data.get("items", [])]
        self.details([i for i in ids if i not in self.videos])
        return data.get("nextPageToken")

    def discover_new(self, queries, calls):
        after = stamp(now() - timedelta(days=3))
        for _ in range(calls):
            q = queries[self.meta["rotation"] % len(queries)]
            self.search(q, publishedAfter=after)
            self.meta["rotation"] += 1

    def discover_old(self, queries):
        """Walk back month by month from today to 2009, one query at a time."""
        cur = self.meta["backfill"]
        while self.api.searches > 0:
            total = now().year * 12 + now().month - 1 - cur["month"]
            if total < 2009 * 12:
                cur.update(month=0, query=0)  # start another pass
                continue
            y, m = divmod(total, 12)
            start = datetime(y, m + 1, 1, tzinfo=timezone.utc)
            end = datetime(y + (m == 11), (m + 1) % 12 + 1, 1, tzinfo=timezone.utc)
            window = dict(publishedAfter=stamp(start), publishedBefore=stamp(end))
            q = queries[cur["query"] % len(queries)]
            page = self.search(q, **window)
            if page and self.api.searches > 0:
                self.search(q, page, **window)
            cur["query"] += 1
            if cur["query"] >= len(queries):
                cur.update(query=0, month=cur["month"] + 1)

    # ---------- channel uploads (1 unit per 50 videos) ----------
    def seed(self, entries):
        resolved = self.meta.setdefault("seeds", {})
        for entry in map(channel_ref, entries):
            if entry not in resolved:
                key = {"id": entry} if re.fullmatch(r"UC[\w-]{22}", entry) else {"forHandle": entry}
                items = self.api.get("channels", part="id", **key).get("items", [])
                if not items:
                    print(f"channels.txt: not found: {entry}")
                    continue
                resolved[entry] = items[0]["id"]
            self.channel(resolved[entry])["seed"] = True

    def follow_leads(self, limit):
        """ASMRtists link each other in descriptions: a good way to reach small channels."""
        leads = self.meta.setdefault("leads", {})
        for lead in [k for k, done in leads.items() if not done][:limit]:
            cid = lead
            if lead.startswith("@"):
                items = self.api.get("channels", part="id", forHandle=lead).get("items", [])
                cid = items[0]["id"] if items else None
            leads[lead] = True
            if cid and cid not in self.channels:
                self.channel(cid)["lead"] = True

    def channel_sizes(self, max_units):
        cutoff = stamp(now() - timedelta(days=REFRESH_DAYS))
        ids = sorted({v["c"] for v in self.videos.values() if v.get("src", "yt") == "yt"})
        due = [c for c in ids if self.channel(c).get("subs_at", "") < cutoff][:max_units * 50]
        for i in range(0, len(due), 50):
            batch = due[i:i + 50]
            data = self.api.get("channels", part="statistics", id=",".join(batch), maxResults=50)
            found = {x["id"]: x.get("statistics", {}) for x in data.get("items", [])}
            for cid in batch:
                st = found.get(cid, {})
                subs = -1 if st.get("hiddenSubscriberCount", True) else int(st.get("subscriberCount", -1))
                self.channels[cid].update(subs=subs, subs_at=stamp(now()))

    def uploads(self, cid, page=None):
        params = dict(part="contentDetails", playlistId="UU" + cid[2:], maxResults=50)
        if page:
            params["pageToken"] = page
        data = self.api.get("playlistItems", **params)
        ids = [i["contentDetails"]["videoId"] for i in data.get("items", [])]
        return ids, data.get("nextPageToken")

    def scan(self, cid, page=None):
        ch = self.channel(cid)
        ids, nxt = self.uploads(cid, page)
        skipped = set(ch["skipped"])
        fresh = [i for i in ids if i not in self.videos and i not in skipped]
        added = self.details(fresh)
        if page is None:
            ch["skipped"] = [i for i in ids if i not in self.videos]
        return ids, fresh, added, nxt

    def check_new(self, max_units):
        floor = self.api.units - max_units
        for cid, ch in sorted(self.channels.items(), key=lambda kv: kv[1]["checked"]):
            if self.api.units <= floor:
                break
            if ch.get("dead"):
                continue
            ids, fresh, _, nxt = self.scan(cid)
            # A whole page of unseen uploads means we may have missed more: walk further.
            if ch["done"] and len(fresh) == 50:
                ch.update(done=False, page=nxt)
            ch["checked"] = stamp(now())
            if ch.get("lead") and not ch.get("seed") and not ch["hits"]:
                ch.update(dead=True, done=True)  # linked channel that is not ASMR

    def backfill_channels(self):
        order = sorted((c for c, ch in self.channels.items() if not ch["done"]),
                       key=lambda c: (not self.channels[c].get("seed"), -self.channels[c]["hits"]))
        for cid in order:
            ch = self.channels[cid]
            while not ch["done"]:
                if len(self.videos) >= MAX_VIDEOS:
                    return
                ids, _, _, nxt = self.scan(cid, ch["page"])
                ch["scanned"] += len(ids)
                ch["page"] = nxt
                mostly_other = (not ch.get("seed") and ch["scanned"] >= 200
                                and ch["hits"] < ch["scanned"] * 0.1)
                ch["done"] = nxt is None or mostly_other

    def run(self, queries, seeds):
        def step(name, fn, *args):
            before = len(self.videos)
            try:
                fn(*args)
            except OutOfQuota as e:
                print(f"{name}: stopped ({e})")
            print(f"{name}: {len(self.videos) - before:+d} videos, {self.api.units} units / "
                  f"{self.api.searches} searches left")

        step("refresh", self.refresh, self.api.units // 4)
        self.expire()
        step("seed", self.seed, seeds)
        step("new searches", self.discover_new, queries, self.api.searches // 4)
        step("older searches", self.discover_old, queries)
        step("linked channels", self.follow_leads, min(200, self.api.units // 10))
        step("channel sizes", self.channel_sizes, 40)
        step("new uploads", self.check_new, self.api.units // 2)
        step("channel backfill", self.backfill_channels)
        if len(self.videos) > MAX_VIDEOS:
            oldest = sorted(self.videos.values(), key=lambda v: v["p"])
            for v in oldest[:len(self.videos) - MAX_VIDEOS]:
                del self.videos[v["id"]]


def main():
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not key:
        sys.exit("YOUTUBE_API_KEY is not set (add it as a repository secret).")
    videos, meta = load_state()
    crawler = Crawler(Client(key, RUN_UNITS, RUN_SEARCHES), videos, meta)
    try:
        crawler.run(lines("queries.txt") or ["asmr"], lines("channels.txt"))
        sources.update(videos, lines("blocked_uploaders.txt"),
                       due_before=stamp(now() - timedelta(days=REFRESH_DAYS)))
        crawler.expire()
    finally:
        save_state(videos, meta)  # keep progress even if something fails midway
    print(f"index: {len(videos)} videos, {len(meta['channels'])} channels")


if __name__ == "__main__":
    main()
