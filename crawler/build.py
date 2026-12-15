"""Turn crawler state into small static files the browser can search."""
import json, os, shutil
from array import array
from collections import Counter
from datetime import timedelta
from pathlib import Path

from crawl import EXPIRE_DAYS, ROOT, load_state, now, stamp
from textutil import shard_of, tokenize

OUT = Path(os.environ.get("OUT_DIR", ROOT / "public"))
CHUNK, SHARDS = 100, 1024


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main():
    videos, meta = load_state()
    cutoff = stamp(now() - timedelta(days=EXPIRE_DAYS))
    docs = sorted((v for v in videos.values() if v["r"] >= cutoff),
                  key=lambda v: (v["p"], v["id"]), reverse=True)  # doc id 0 = newest

    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(ROOT / "site", OUT)
    (OUT / "data/docs").mkdir(parents=True)
    (OUT / "data/index").mkdir()

    postings = {}
    for n, v in enumerate(docs):
        for tok in set(tokenize(v["t"])) | set(tokenize(v["d"])):
            postings.setdefault(tok, array("I")).append(n)

    shards = [{} for _ in range(SHARDS)]
    for tok, ids in postings.items():
        shards[shard_of(tok, SHARDS)][tok] = [ids[0]] + [b - a for a, b in zip(ids, ids[1:])]
    for i, shard in enumerate(shards):
        dump(OUT / f"data/index/{i}.json", shard)

    dates = []
    for i in range(0, len(docs), CHUNK):
        part = docs[i:i + CHUNK]
        dates.append([part[0]["p"][:10], part[-1]["p"][:10]])  # newest, oldest
        dump(OUT / f"data/docs/{i // CHUNK}.json",
             [[v["id"], v["t"], v["d"], v["cn"], v["p"][:10], v["s"], v.get("src", "yt"),
               v.get("u", ""), v.get("th", "")] for v in part])

    channels = meta["channels"]

    def subs(v):
        ch = channels.get(v["c"], {})
        return ch.get("subs", -1) if ch.get("subs_at", "") >= cutoff else -1

    # Small per-video columns, so filtering and sorting need no description downloads.
    dump(OUT / "data/facets.json", {"src": [v.get("src", "yt") for v in docs],
                                    "secs": [v["s"] for v in docs],
                                    "lang": [v.get("l", "") for v in docs],
                                    "subs": [subs(v) for v in docs]})

    dump(OUT / "data/meta.json", {
        "sources": dict(Counter(v.get("src", "yt") for v in docs)),
        "languages": [l for l, n in Counter(v.get("l", "") for v in docs).most_common(30) if l],
        "count": len(docs), "channels": len({v["c"] for v in docs}), "chunk": CHUNK,
        "shards": SHARDS, "dates": dates, "updated": stamp(now()),
    })
    print(f"built {len(docs)} videos, {len(postings)} tokens into {OUT}")


if __name__ == "__main__":
    main()
