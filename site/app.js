import { createSearcher, tokenize, terms as rx } from "./search.js";
import { LANGUAGES, translate } from "./translate.js";
import { GOOGLE_SEARCH_ID } from "./config.js";

const $ = (id) => document.getElementById(id);
const searcher = createSearcher(async (url) => {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
});

const el = (tag, props = {}, ...kids) => {
  const n = Object.assign(document.createElement(tag), props);
  n.append(...kids);
  return n;
};
const list = (s) => s.split(",").map((x) => x.trim()).filter(Boolean);
const FIELDS = ["q", "not", "mode", "field", "channel", "notch", "source", "lang", "age", "from", "to", "min", "max", "sort", "endings", "clean", "size", "tr", "langs"];
const DEFAULTS = { mode: "all", field: "d", sort: "newest" };
const CHIPS = ["no talking", "whispering", "soft spoken", "tapping", "scratching", "mouth sounds", "ear cleaning",
  "roleplay", "personal attention", "rain", "keyboard", "brushing", "eating", "binaural"];
const SITES = { yt: "YouTube", dm: "Dailymotion", pt: "PeerTube" };
const boxes = () => [...document.querySelectorAll("#langs input")];
const get = (f) => {
  if (f === "langs") return boxes().filter((b) => b.checked).map((b) => b.value).join(" ");
  return $(f).type === "checkbox" ? ($(f).checked ? "1" : "") : $(f).value;
};
const skipped = new Set(); // translations the visitor switched off

let session = null, shown = 0, run = 0, words = [];

function query() {
  let from = $("from").value;
  if ($("age").value) from = new Date(Date.now() - Number($("age").value) * 864e5).toISOString().slice(0, 10);
  return {
    terms: list($("q").value), exclude: list($("not").value), mode: $("mode").value,
    field: $("field").value, channel: $("channel").value, notChannels: list($("notch").value),
    source: $("source").value, lang: $("lang").value, from, to: $("to").value,
    minMinutes: Number($("min").value) || 0, maxMinutes: Number($("max").value) || 0,
    endings: $("endings").checked, maxSubs: Number($("size").value) || 0, clean: $("clean").checked, sort: $("sort").value,
  };
}

const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
function highlighter(phrases) {
  const cjk = new RegExp(`[${rx.CJK}]`, "u");
  const sources = phrases.map(tokenize).filter((t) => t.length).map((t) => {
    const ends = $("endings").checked ? "(?:[bdgmnprt]?(?:ing|ed|ers?)|e?s)?" : "";
    const body = t.map((w) => esc(w) + (/^[a-z]{3,}$/.test(w) ? ends : "")).join(`[^\\p{L}\\p{M}\\p{N}]${cjk.test(t[0]) ? "*" : "+"}`);
    return cjk.test(t[0]) ? body : `(?<![\\p{L}\\p{N}])${body}(?![\\p{L}\\p{N}])`;
  });
  return sources.length ? new RegExp(sources.join("|"), "giu") : null;
}

function marked(text, re) {
  const frag = document.createDocumentFragment();
  let last = 0;
  if (re) for (const m of text.matchAll(re)) {
    frag.append(text.slice(last, m.index), el("mark", { textContent: m[0] }));
    last = m.index + m[0].length;
  }
  frag.append(text.slice(last));
  return frag;
}

function card(v, re) {
  const url = v.src === "yt" ? `https://www.youtube.com/watch?v=${encodeURIComponent(v.id)}` : v.url;
  const thumb = v.src === "yt" ? `https://i.ytimg.com/vi/${encodeURIComponent(v.id)}/mqdefault.jpg` : v.thumb;
  const link = (kids) => el("a", { href: url, target: "_blank", rel: "noopener" }, ...kids);
  const hide = el("button", { type: "button", className: "hide", textContent: "Hide this channel" });
  hide.addEventListener("click", () => {
    $("notch").value = [...list($("notch").value), v.channel.replaceAll(",", " ").trim()].join(", ");
    search();
  });
  let start = 0;
  if (re) {
    re.lastIndex = 0;
    const m = re.exec(v.desc);
    if (m) start = Math.max(0, m.index - 80);
    re.lastIndex = 0;
  }
  const snippet = (start ? "…" : "") + v.desc.slice(start, start + 220) +
    (v.desc.length > start + 220 ? "…" : "");
  const h = Math.floor(v.secs / 3600), m = Math.floor((v.secs % 3600) / 60), s = v.secs % 60;
  const length = v.secs ? (h ? `${h}:${String(m).padStart(2, "0")}` : m) + ":" + String(s).padStart(2, "0") : "live";

  const full = el("p", { className: "desc" });
  const more = el("details", {}, el("summary", { textContent: "Full description" }), full);
  more.addEventListener("toggle", () => { if (more.open && !full.hasChildNodes()) full.append(marked(v.desc, re)); });

  return el("article", {},
    link(thumb ? [el("img", { src: thumb, alt: "", loading: "lazy", referrerPolicy: v.src === "yt" ? "" : "no-referrer" })] : []),
    el("h2", {}, link([marked(v.title, re)])),
    el("p", { className: "sub", textContent: `${SITES[v.src]} · ${v.channel} · ${v.date} · ${length}` }),
    el("p", { className: "snip" }, marked(snippet, re)),
    more, hide);
}

async function loadMore(mine) {
  $("more").hidden = true;
  $("status").textContent = "Searching…";
  try {
    const hits = await session.next();
    if (mine !== run) return;
    const re = highlighter(words);
    $("results").append(...hits.map((v) => card(v, re)));
    shown += hits.length;
    $("status").textContent = session.done
      ? `${shown.toLocaleString()} result${shown === 1 ? "" : "s"}`
      : `${shown.toLocaleString()} shown, more to check`;
    $("more").hidden = session.done;
  } catch (e) {
    if (mine !== run) return;
    $("status").textContent = `Couldn't load search data (${e.message}). Try again.`;
    $("more").hidden = false;
  }
}

// Plain links to other sites' own search pages; nothing from them is copied here.
function elsewhere() {
  const words = list($("q").value);
  const plain = ["asmr", ...words].join(" ");
  const quoted = ["asmr", ...words.map((w) => `"${w.replaceAll('"', "")}"`)].join(" ");
  const e = encodeURIComponent;
  const sites = [
    ["Google (all sites)", `https://www.google.com/search?q=${e(quoted)}`],
    ["Google videos", `https://www.google.com/search?tbm=vid&q=${e(quoted)}`],
    ["YouTube", `https://www.youtube.com/results?search_query=${e(quoted)}`],
    ["VK", `https://vk.com/video?q=${e(plain)}`],
    ["Bilibili", `https://search.bilibili.com/all?keyword=${e(plain)}`],
    ["Dailymotion", `https://www.dailymotion.com/search/${e(plain)}/videos`],
    ["Reddit", `https://www.reddit.com/search/?q=${e(quoted)}`],
  ];
  $("links").replaceChildren(...sites.flatMap(([name, href]) =>
    [el("a", { href, target: "_blank", rel: "noopener", textContent: name }), " "]));
}

// Adds translations to each term and shows them, so wrong ones can be unticked.
async function expand(q) {
  const box = $("translations");
  box.replaceChildren();
  if (!$("tr").checked) return q;
  const langs = get("langs").split(" ").filter(Boolean);
  let failed = false;
  const widen = (term) => Promise.all(langs.map((l) => translate(term, l).catch(() => { failed = true; return []; })))
    .then((found) => {
      const extra = [...new Set(found.flat())].filter((t) => t.toLowerCase() !== term.toLowerCase());
      for (const t of extra) {
        const tick = el("input", { type: "checkbox", checked: !skipped.has(t) });
        tick.addEventListener("change", () => { tick.checked ? skipped.delete(t) : skipped.add(t); search(); });
        box.append(el("label", { className: "tr" }, tick, `${t}`));
      }
      return [term, ...extra.filter((t) => !skipped.has(t))];
    });
  const terms = [], exclude = [];
  for (const t of q.terms) terms.push(await widen(t));
  for (const t of q.exclude) exclude.push(await widen(t));
  if (box.hasChildNodes()) box.prepend("Also searching: ");
  if (failed) box.append(" Some translations couldn't be fetched.");
  return { ...q, terms, exclude };
}

async function search() {
  elsewhere();
  const mine = ++run;
  const params = new URLSearchParams();
  for (const f of FIELDS) if (get(f) && get(f) !== DEFAULTS[f] && (f !== "langs" || $("tr").checked)) params.set(f, get(f));
  history.replaceState(null, "", params.size ? `#${params}` : location.pathname);
  $("results").replaceChildren();
  shown = 0;
  $("status").textContent = "Searching…";
  try {
    const q = await expand(query());
    if (mine !== run) return;
    words = q.terms.flat();
    const s = await searcher.start(q);
    if (mine !== run) return;
    session = s;
    await loadMore(mine);
  } catch (e) {
    if (mine === run) $("status").textContent = `Couldn't load search data (${e.message}). Reload the page.`;
  }
}

$("form").addEventListener("submit", (e) => { e.preventDefault(); search(); });
$("more").addEventListener("click", () => loadMore(run));
$("clear").addEventListener("click", () => { $("form").reset(); skipped.clear(); search(); });
for (const [code, name] of Object.entries(LANGUAGES)) {
  $("langs").append(el("label", { className: "tr" }, el("input", { type: "checkbox", value: code, checked: true }), name));
}

// Google's own search box, loaded only when asked for (it sets Google cookies).
if (GOOGLE_SEARCH_ID) {
  $("google").hidden = false;
  let element;
  const run_google = () => element.execute(["asmr", ...list($("q").value).map((w) => `"${w.replaceAll('"', "")}"`)].join(" "));
  $("google-go").addEventListener("click", () => {
    if (element) return run_google();
    window.__gcse = { parsetags: "explicit", callback: () => {
      const make = () => {
        google.search.cse.element.render({ div: "google-results", tag: "searchresults-only", gname: "web" });
        element = google.search.cse.element.getElement("web");
        run_google();
      };
      document.readyState === "complete" ? make() : google.setOnLoadCallback(make, true);
    } };
    document.body.append(el("script", { src: `https://cse.google.com/cse.js?cx=${encodeURIComponent(GOOGLE_SEARCH_ID)}`, async: true }));
  });
}
for (const word of CHIPS) {
  const chip = el("button", { type: "button", className: "chip", textContent: word });
  chip.addEventListener("click", () => {
    const have = list($("q").value);
    $("q").value = (have.includes(word) ? have.filter((w) => w !== word) : [...have, word]).join(", ");
    search();
  });
  $("chips").append(chip);
}

try {
  const meta = await searcher.init();
  const counts = Object.entries(meta.sources).map(([s, n]) => `${n.toLocaleString()} ${SITES[s]}`).join(", ");
  $("stats").textContent = `${counts || "0"} videos · updated ${new Date(meta.updated).toLocaleString()}`;
  const names = new Intl.DisplayNames(["en"], { type: "language" });
  for (const code of meta.languages) {
    let label = code;
    try { label = names.of(code); } catch { /* unknown code */ }
    $("lang").append(el("option", { value: code, textContent: label }));
  }
  for (const [k, v] of new URLSearchParams(location.hash.slice(1))) {
    if (!FIELDS.includes(k)) continue;
    if (k === "langs") for (const b of boxes()) b.checked = v.split(" ").includes(b.value);
    else if ($(k).type === "checkbox") $(k).checked = true;
    else $(k).value = v;
  }
  search();
} catch (e) {
  elsewhere();
  $("status").textContent = "The index hasn't been built yet. Run the update workflow, then reload.";
}
