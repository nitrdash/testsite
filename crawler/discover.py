import os, re, json, urllib.request, urllib.parse, urllib.error

KEY = os.environ["YOUTUBE_API_KEY"]
BUDGET = int(os.environ.get("DISCOVER_BUDGET", "1200"))
ASMR_ONLY = os.environ.get("ASMR_ONLY", "1") == "1"
STATE = "state/discover.json"
API = "https://www.googleapis.com/youtube/v3/"
UC = re.compile(r"UC[\w-]{22}")

LANGS = ["en","ko","ja","es","pt","ru","hi","vi","id","de","fr","it","tr","ar","zh","th","pl","nl","sv","tl"]
TERMS = ["ASMR","ASMR whisper","ASMR roleplay","ASMR tapping","ASMR sleep","ASMR personal attention",
         "ASMR scratching","ASMR mouth sounds","ASMR massage","ASMR binaural","ASMR triggers",
         "ASMR soft spoken","ASMR no talking","ASMR haircut","ASMR medical exam","ASMR cosplay"]

class Budget(Exception): pass
spent = 0

def call(ep, cost, **p):
    global spent
    if spent + cost > BUDGET: raise Budget
    p["key"] = KEY
    try:
        with urllib.request.urlopen(API + ep + "?" + urllib.parse.urlencode(p), timeout=30) as r:
            spent += cost
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")
        if e.code == 403 and "quota" in body.lower(): raise Budget
        spent += cost
        return {}

def load():
    try: return json.load(open(STATE))
    except Exception: return {"found": {}, "seeds_done": [], "handles": {}, "page": {}, "q_done": []}

def okay(title, desc):
    return (not ASMR_ONLY) or "asmr" in (title + " " + desc).lower()

def main():
    os.makedirs("state", exist_ok=True)
    S = load()
    lines = [l.strip() for l in open("channels.txt", encoding="utf-8")]
    known = set(UC.findall("\n".join(lines))) | set(S["found"])
    handles = [l for l in lines if l.startswith("@")]
    new = {}
    try:
        # Resolve handles to IDs (1 unit each) so they can be used as seeds
        for h in handles:
            if h.lower() in S["handles"]: continue
            r = call("channels", 1, part="id", forHandle=h)
            it = r.get("items") or []
            S["handles"][h.lower()] = it[0]["id"] if it else ""
        seeds = [i for i in set(S["handles"].values()) | known if i and i not in S["seeds_done"]]
        # Snowball: featured channels of known channels (1 unit each)
        cand = []
        for sid in seeds[:300]:
            r = call("channelSections", 1, part="contentDetails", channelId=sid)
            for sec in r.get("items", []):
                cand += sec.get("contentDetails", {}).get("channels", []) or []
            S["seeds_done"].append(sid)
            cand = [c for c in dict.fromkeys(cand) if c not in known and c not in new]
            while len(cand) >= 50:
                batch, cand = cand[:50], cand[50:]
                add(S, new, known, call("channels", 1, part="snippet", id=",".join(batch)))
        for i in range(0, len(cand), 50):
            add(S, new, known, call("channels", 1, part="snippet", id=",".join(cand[i:i+50])))
        # Search: terms x languages, paging deeper on each run (100 units each)
        for lang in LANGS:
            for term in TERMS:
                key = f"{term}|{lang}"
                if S["page"].get(key) == "DONE": continue
                p = dict(part="snippet", type="channel", q=term, maxResults=50, relevanceLanguage=lang)
                if S["page"].get(key): p["pageToken"] = S["page"][key]
                r = call("search", 100, **p)
                for it in r.get("items", []):
                    cid = it["snippet"]["channelId"]
                    if cid in known or cid in new: continue
                    if okay(it["snippet"].get("title", ""), it["snippet"].get("description", "")):
                        new[cid] = it["snippet"]["title"]
                S["page"][key] = r.get("nextPageToken", "DONE")
    except Budget:
        pass
    S["found"].update(new)
    if new:
        with open("channels.txt", "a", encoding="utf-8") as f:
            f.write("\n# Auto-discovered\n")
            for cid, t in S["found"].items():
                if cid not in "".join(lines):
                    f.write(f"# {t}\n{cid}\n")
    json.dump(S, open(STATE, "w"))
    print(f"units spent {spent}, new {len(new)}, total found {len(S['found'])}")

def add(S, new, known, r):
    for it in r.get("items", []):
        sn = it["snippet"]
        if okay(sn.get("title", ""), sn.get("description", "")):
            new[it["id"]] = sn["title"]
        known.add(it["id"])

main()
