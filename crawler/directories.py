import os, re, json, time, urllib.request, urllib.parse, urllib.robotparser

STATE = "state/directories.json"
SEEDS = [s for s in os.environ.get("DIRECTORIES", "https://www.theasmrindex.com/channel/tags").split() if s]
MAX_PAGES = int(os.environ.get("DIR_MAX_PAGES", "300"))
DELAY = float(os.environ.get("DIR_DELAY", "1.5"))
UA = "Mozilla/5.0 (compatible; asmr-index-bot; +https://github.com/nitrdash/testsite)"
YT = re.compile(r"youtube\.com/(?:(@[\w.\-]+)|channel/(UC[\w\-]{22}))")
HREF = re.compile(r'href="([^"#]+)"')

robots = {}
def allowed(url):
    host = urllib.parse.urlparse(url)
    base = f"{host.scheme}://{host.netloc}"
    if base not in robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": UA})
            rp.parse(urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore").splitlines())
        except Exception:
            rp = None
        robots[base] = rp
    rp = robots[base]
    return True if rp is None else rp.can_fetch(UA, url)

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")

def main():
    os.makedirs("state", exist_ok=True)
    try: S = json.load(open(STATE))
    except Exception: S = {"visited": [], "queue": [], "found": []}
    visited, found = set(S["visited"]), set(S["found"])
    queue = S["queue"] or list(SEEDS)
    for s in SEEDS:
        if s not in visited and s not in queue: queue.append(s)
    hosts = {urllib.parse.urlparse(s).netloc for s in SEEDS}
    n = 0
    while queue and n < MAX_PAGES:
        url = queue.pop(0)
        if url in visited or not allowed(url): continue
        visited.add(url); n += 1
        try: html = get(url)
        except Exception: continue
        for h, cid in YT.findall(html):
            found.add(h or cid)
        for link in HREF.findall(html):
            full = urllib.parse.urljoin(url, link).split("#")[0]
            p = urllib.parse.urlparse(full)
            if p.netloc in hosts and full not in visited and full not in queue and len(queue) < 20000:
                queue.append(full)
        time.sleep(DELAY)
    existing = open("channels.txt", encoding="utf-8").read()
    fresh = [f for f in sorted(found) if f.lower() not in existing.lower()]
    if fresh:
        with open("channels.txt", "a", encoding="utf-8") as f:
            f.write("\n# From directories\n" + "\n".join(fresh) + "\n")
    json.dump({"visited": sorted(visited), "queue": queue, "found": sorted(found)}, open(STATE, "w"))
    print(f"pages {n}, queue left {len(queue)}, channels found {len(found)}, new {len(fresh)}")

main()
