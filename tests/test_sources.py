import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "crawler"))
import sources

U = "12345678-1234-1234-1234-123456789abc"
def dm(i, title, **kw):
    return {"id": i, "title": title, "description": "soft<br />rain", "owner.screenname": kw.get("who", "amy"),
            "created_time": 1700000000, "duration": 600, "url": "https://www.dailymotion.com/video/" + i, **kw}

def get(url):
    if "sepiasearch" in url:
        return {"total": 1, "data": [{"uuid": U, "name": "ASMR tube", "url": "https://tube.example/w/x",
                                      "description": "cut...", "publishedAt": "2025-01-02T03:04:05.000Z"}]}
    if "tube.example" in url:
        return {"description": "the full description"}
    if "/video/old" in url:
        raise sources.Gone()
    return {"list": [dm("a", "ASMR one"), dm("b", "ASMR copy"), dm("c", "ASMR x", explicit=True),
                     dm("d", "ASMR two", who="Spam"), dm("e", "cooking")], "has_more": False}

videos = {"y": {"id": "y", "t": "ASMR Copy!", "s": 600, "r": "2026"},
          "dm:old": {"id": "dm:old", "src": "dm", "t": "ASMR gone", "s": 5, "cn": "amy", "r": "2000"}}
sources.update(videos, ["spam"], get, due_before="2020")
assert set(videos) == {"y", "dm:a", "pt:" + U}, set(videos)
assert videos["dm:a"]["d"] == "soft\nrain" and videos["pt:" + U]["d"] == "the full description"

def down(url):
    raise OSError("offline")
sources.update(videos, [], down)          # an outage must not crash or wipe anything
assert len(videos) == 3
print("sources OK")
