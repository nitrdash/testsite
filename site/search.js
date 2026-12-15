// Search core. The tokenizer must match crawler/textutil.py.
const CJK = "\\p{Script=Han}\\p{Script=Hiragana}\\p{Script=Katakana}\\p{Script=Hangul}\\p{Script=Thai}";
const TOKEN = new RegExp(`[${CJK}]|(?:(?![${CJK}])[\\p{L}\\p{M}\\p{N}])+`, "gu");
export const tokenize = (s) => (s || "").normalize("NFKC").toLowerCase().match(TOKEN) || [];

export function shardOf(token, shards) {
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(token)) h = Math.imul(h ^ b, 0x01000193) >>> 0;
  return h % shards;
}

export const stripNoise = (s) => s.replace(/https?:\/\/\S+|www\.\S+|[#＃][\p{L}\p{M}\p{N}_]+/gu, " | ");

// True if `phrase` words appear consecutively, in order.
export function hasPhrase(tokens, phrase) {
  outer: for (let i = 0; i + phrase.length <= tokens.length; i++) {
    for (let j = 0; j < phrase.length; j++) if (!phrase[j].includes(tokens[i + j])) continue outer;
    return true;
  }
  return false;
}

export function createSearcher(fetchJson) {
  let meta;
  const cache = new Map();
  const load = (path) => {
    if (!cache.has(path)) {
      const p = fetchJson(`${path}?v=${encodeURIComponent(meta.updated)}`);
      p.catch(() => cache.delete(path));
      cache.set(path, p);
    }
    return cache.get(path);
  };

  async function postings(token) {
    const shard = await load(`data/index/${shardOf(token, meta.shards)}.json`);
    let n = 0;
    return Object.hasOwn(shard, token) ? shard[token].map((gap) => (n += gap)) : [];
  }

  // "tap" -> taps, tapping, tapped, tapper ... (English endings only).
  function variants(t) {
    if (!/^[a-z]{3,}$/.test(t)) return [t];
    const stems = [t];
    if (/[^aeiou][aeiou][bdgmnprt]$/.test(t)) stems.push(t + t.at(-1));
    if (t.endsWith("e")) stems.push(t.slice(0, -1));
    return [...new Set([t, t + "s", t + "es",
      ...stems.flatMap((s) => ["ing", "ed", "er", "ers"].map((e) => s + e))])];
  }

  const union = (lists) => [...new Set(lists.flat())].sort((a, b) => a - b);
  const intersect = (lists) => lists.reduce((acc, list) => {
    const set = new Set(list);
    return acc.filter((id) => set.has(id));
  });

  // Doc ids that contain every word of one phrase, in any order (verified later).
  async function candidates(phrase) {
    const lists = await Promise.all(phrase.map(async (alts) => union(await Promise.all(alts.map(postings)))));
    lists.sort((a, b) => a.length - b.length);
    return intersect(lists);
  }

  return {
    async init() {
      meta = await fetchJson(`data/meta.json?t=${Date.now()}`);
      return meta;
    },

    // q: {terms, exclude, mode, field, endings, clean, source, lang, from, to,
    //     minMinutes, maxMinutes, channel, notChannels, sort}
    async start(q) {
      // A phrase is a list of words; each word is a list of accepted forms.
      // An entry is "text" or ["text", "translation", ...]; any one of them counts.
      const parse = (list) => list.map((entry) => [entry].flat().map(tokenize).filter((t) => t.length)
        .map((p) => p.map((t) => (q.endings ? variants(t) : [t])))).filter((g) => g.length);
      const terms = parse(q.terms);
      const exclude = parse(q.exclude);
      const facets = await load("data/facets.json");
      let ids;
      if (terms.length) {
        const sets = await Promise.all(terms.map(async (g) => union(await Promise.all(g.map(candidates)))));
        ids = q.mode === "any" ? union(sets) : intersect(sets);
      } else {
        ids = Array.from({ length: meta.count }, (_, i) => i);
      }
      ids = ids.filter((id) => {
        const [newest, oldest] = meta.dates[Math.floor(id / meta.chunk)];
        const secs = facets.secs[id];
        return (!q.from || newest >= q.from) && (!q.to || oldest <= q.to) &&
          (!q.source || facets.src[id] === q.source) &&
          (!q.lang || facets.lang[id] === q.lang) &&
          (!q.maxSubs || (facets.subs[id] >= 0 && facets.subs[id] < q.maxSubs)) &&
          (!q.minMinutes || secs >= q.minMinutes * 60) &&
          (!q.maxMinutes || (secs > 0 && secs <= q.maxMinutes * 60));
      });
      if (q.sort === "oldest") ids.reverse();
      if (q.sort === "longest") ids.sort((a, b) => facets.secs[b] - facets.secs[a]);
      if (q.sort === "shortest") ids.sort((a, b) => (facets.secs[a] || 1e9) - (facets.secs[b] || 1e9));
      const size = (i) => (facets.subs[i] >= 0 ? facets.subs[i] : 1e12);
      if (q.sort === "smallest") ids.sort((a, b) => size(a) - size(b));
      if (q.sort === "random") {
        for (let i = ids.length - 1; i > 0; i--) {
          const k = Math.floor(Math.random() * (i + 1));
          [ids[i], ids[k]] = [ids[k], ids[i]];
        }
      }

      const fold = (s) => (s || "").normalize("NFKC").toLowerCase().trim();
      const channel = fold(q.channel);
      const hidden = (q.notChannels || []).map(fold).filter(Boolean);
      let pos = 0;

      const check = ([id, title, desc, cn, date, secs, src, url, thumb]) => {
        if (q.from && date < q.from) return null;
        if (q.to && date > q.to) return null;
        const name = fold(cn);
        if (channel && !name.includes(channel)) return null;
        if (hidden.some((h) => name.includes(h))) return null;
        const fields = [];
        if (q.field !== "t") fields.push(tokenize(q.clean ? stripNoise(desc) : desc));
        if (q.field !== "d") fields.push(tokenize(title));
        const found = (group) => group.some((p) => fields.some((f) => hasPhrase(f, p)));
        if (terms.length && !(q.mode === "any" ? terms.some(found) : terms.every(found))) return null;
        if (exclude.some(found)) return null;
        return { id, title, desc, channel: cn, date, secs, src, url, thumb };
      };

      return {
        get done() { return pos >= ids.length; },
        // Returns up to `size` more verified matches, loading only the files needed.
        async next(size = 24, maxFiles = 40) {
          const out = [];
          const used = new Set();
          while (pos < ids.length && out.length < size) {
            const c = Math.floor(ids[pos] / meta.chunk);
            if (!used.has(c) && used.size >= maxFiles) break;
            used.add(c);
            const docs = await load(`data/docs/${c}.json`);
            const hit = check(docs[ids[pos++] % meta.chunk]);
            if (hit) out.push(hit);
          }
          return out;
        },
      };
    },
  };
}

export const terms = { TOKEN, CJK };
