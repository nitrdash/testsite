"""Offline test: fake YouTube API, then build. Run: python tests/test_crawl.py"""
import os, sys, tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ.setdefault("STATE_DIR", str(tmp / "state"))
os.environ.setdefault("OUT_DIR", str(tmp / "public"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "crawler"))
import crawl, build

DESCS = ["No-Talking tapping on wooden bowls", "no more talking, just rain", "Soft whispering ★ tapping",
         "咀嚼音です。耳かき", "<img src=x onerror=alert(1)> no talking", "constructor __proto__ toString"]
EXTRA = " youtube.com/@Friend."


def item(vid):
    channel, n = vid.split("-")
    n = int(n)
    return {"id": vid, "status": {"privacyStatus": "public"}, "contentDetails": {"duration": "PT1H2M3S"},
            "snippet": {"title": f"ASMR video {n}" if n % 10 else f"vlog {n}", "description": DESCS[n % 6] + (EXTRA if n == 1 else ""),
                        "channelId": "UC" + channel, "channelTitle": "Chan " + channel,
                        "publishedAt": f"20{10 + n % 16}-0{1 + n % 9}-15T00:00:00Z"}}


class Fake(crawl.Client):
    def _http(self, method, p):
        if method == "search":
            return {"items": [{"id": {"videoId": f"aaaa-{i}"}} for i in range(1, 6)]}
        if method == "channels":
            if "forHandle" in p:
                return {"items": [{"id": "UCaaaa"}]}
            return {"items": [{"id": i, "statistics": {"hiddenSubscriberCount": False, "subscriberCount": "500"}} for i in p["id"].split(",")]}
        if method == "videos":
            return {"items": [item(i) for i in p["id"].split(",") if i != "aaaa-999"]}
        channel, start = p["playlistId"][2:], int(p.get("pageToken", 0))
        out = {"items": [{"contentDetails": {"videoId": f"{channel}-{i}"}} for i in range(start, min(start + 50, 120))]}
        if start + 50 < 120:
            out["nextPageToken"] = str(start + 50)
        return out


videos, meta = crawl.load_state()
crawl.Crawler(Fake("k", 200, 8), videos, meta).run(["asmr"], [])
assert len(videos) == 108, len(videos)          # 120 uploads minus 12 non-ASMR vlogs
assert meta["channels"]["UCaaaa"]["done"]

videos["aaaa-999"] = dict(videos["aaaa-1"], id="aaaa-999", r="2000-01-01T00:00:00Z")
crawl.Crawler(Fake("k", 200, 0), videos, meta).refresh(10)
assert "aaaa-999" not in videos                  # removed from YouTube -> removed here

tiny = Fake("k", 1, 1)
crawl.Crawler(tiny, videos, meta).run(["asmr"], [])   # running out of quota must not crash
crawl.save_state(videos, meta)
assert len(crawl.load_state()[0]) == 108
assert "@friend" in meta["leads"]
c = crawl.Crawler(Fake("k", 50, 0), videos, meta)
linked = "UC" + "b" * 22
meta["leads"][linked] = False
c.follow_leads(10); c.channel_sizes(5)
assert meta["channels"][linked]["lead"] and meta["channels"]["UCaaaa"]["subs"] == 500
crawl.save_state(videos, meta)
build.main()
print("crawler OK", os.environ["OUT_DIR"])
cid = "UC" + "a" * 22
assert crawl.channel_ref(f"https://www.youtube.com/channel/{cid}/videos") == cid
assert crawl.channel_ref("youtube.com/@GibiASMR?si=1") == "@GibiASMR"
assert crawl.channel_ref("@x") == "@x"
print("links OK")
