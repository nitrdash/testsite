import os, re, json, urllib.request, urllib.parse, urllib.error

KEY = os.environ["YOUTUBE_API_KEY"]
BUDGET = int(os.environ.get("VERIFY_BUDGET", "600"))
API = "https://www.googleapis.com/youtube/v3/channels"
UC = re.compile(r"^UC[\w-]{22}$")
spent = 0

class Budget(Exception): pass

def call(**p):
    global spent
    if spent >= BUDGET: raise Budget
    p["key"] = KEY
    try:
        with urllib.request.urlopen(API + "?" + urllib.parse.urlencode(p), timeout=30) as r:
            spent += 1
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 403 and "quota" in e.read().decode("utf-8", "ignore").lower(): raise Budget
        spent += 1
        return {}

def is_asmr(item):
    sn = item.get("snippet", {})
    kw = item.get("brandingSettings", {}).get("channel", {}).get("keywords", "")
    text = " ".join([sn.get("title", ""), sn.get("description", ""), kw]).lower()
    return "asmr" in text or "autonomous sensory" in text

def main():
    os.makedirs("state", exist_ok=True)
    cands = json.load(open("state/directories.json")).get("found", []) if os.path.exists("state/directories.json") else []
    try: V = json.load(open("state/verified.json"))
    except Exception: V = {"ok": {}, "rejected": []}
    skip = set(V["ok"]) | set(V["rejected"])
    existing = open("channels.txt", encoding="utf-8").read().lower()
    todo = [c for c in cands if c not in skip and c.lower() not in existing]
    ids = [c for c in todo if UC.match(c)]
    handles = [c for c in todo if c.startswith("@")]
    good = {}
    try:
        for i in range(0, len(ids), 50):
            batch = ids[i:i+50]
            got = {it["id"]: it for it in call(part="snippet,brandingSettings", id=",".join(batch)).get("items", [])}
            for c in batch:
                if c in got and is_asmr(got[c]): V["ok"][c] = got[c]["snippet"]["title"]; good[c] = 1
                else: V["rejected"].append(c)
        for h in handles:
            items = call(part="snippet,brandingSettings", forHandle=h).get("items", [])
            if items and is_asmr(items[0]): V["ok"][h] = items[0]["snippet"]["title"]; good[h] = 1
            else: V["rejected"].append(h)
    except Budget:
        pass
    if good:
        with open("channels.txt", "a", encoding="utf-8") as f:
            f.write("\n# Verified ASMR (from directories)\n")
            for c in good:
                f.write(f"# {V['ok'][c]}\n{c}\n")
    json.dump(V, open("state/verified.json", "w"))
    print(f"units {spent}, verified {len(good)}, rejected total {len(V['rejected'])}, left {max(0, len(todo)-len(good))}")

main()
