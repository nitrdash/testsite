export const LANGUAGES = { es: "Spanish", pt: "Portuguese", fr: "French", de: "German",
  ru: "Russian", ja: "Japanese", ko: "Korean", "zh-CN": "Chinese" };

// Wording ASMRtists commonly use; "|" separates alternatives. Order matches LANGUAGES.
const GLOSSARY = {
  "no talking": ["sin hablar", "sem falar|sem conversa", "sans parler", "ohne reden|kein reden", "без разговоров", "声なし", "노토킹", "无人声"],
  "whispering": ["susurros|susurrando", "sussurros|sussurrando", "chuchotement|chuchotements", "flüstern", "шепот|шёпот", "囁き|ささやき", "속삭임", "耳语|低语"],
  "soft spoken": ["voz suave", "voz suave", "voix douce", "leise stimme|sanfte stimme", "тихий голос", "地声", "소프트스포큰", "轻声"],
  "tapping": ["golpecitos", "batidinhas", "tapotement|tapotements", "klopfen", "таппинг|постукивания", "タッピング", "탭핑|태핑", "敲击"],
  "scratching": ["rascar|arañazos", "arranhando|arranhões", "grattage|grattements", "kratzen", "царапанье", "スクラッチ|ひっかき", "긁는 소리", "抓挠"],
  "brushing": ["cepillado", "escovação|escovando", "brossage", "bürsten", "расчесывание", "ブラッシング", "브러싱", "刷子"],
  "mouth sounds": ["sonidos de boca", "sons de boca", "bruits de bouche", "mundgeräusche", "звуки рта", "マウスサウンド", "입소리", "口腔音"],
  "ear cleaning": ["limpieza de oídos", "limpeza de ouvido", "nettoyage d'oreilles|nettoyage des oreilles", "ohrenreinigung", "чистка ушей|чистка ушек", "耳かき", "귀청소", "采耳|掏耳"],
  "eating": ["comiendo", "comendo", "manger|mukbang", "essen", "итинг|поедание", "咀嚼音", "이팅", "咀嚼"],
  "roleplay": ["juego de rol", "interpretação de papéis", "jeu de rôle", "rollenspiel", "ролевая игра", "ロールプレイ", "롤플레이|상황극", "角色扮演"],
  "personal attention": ["atención personal", "atenção pessoal", "attention personnelle", "persönliche aufmerksamkeit", "персональное внимание", "パーソナルアテンション", "관심", "贴身关注"],
  "rain": ["lluvia", "chuva", "pluie", "regen", "дождь", "雨音", "빗소리", "雨声"],
  "keyboard": ["teclado", "teclado", "clavier", "tastatur", "клавиатура", "キーボード", "키보드", "键盘"],
  "sleep": ["dormir", "dormir", "dormir|sommeil", "einschlafen|schlaf", "сон|для сна", "睡眠", "수면", "助眠"],
};

const cache = new Map();

export async function translate(term, lang) {
  const key = term.toLowerCase().trim();
  if (Object.hasOwn(GLOSSARY, key)) return GLOSSARY[key][Object.keys(LANGUAGES).indexOf(lang)].split("|");
  const id = `${lang}\n${key}`;
  if (!cache.has(id)) {
    const url = "https://api.mymemory.translated.net/get?" + new URLSearchParams({ q: key, langpair: `en|${lang}` });
    const job = fetch(url).then((r) => r.json()).then((d) => {
      if (Number(d.responseStatus) !== 200) throw new Error("translation unavailable");
      const text = d.responseData.translatedText.replace(/[.。!！]+$/, "").trim();
      return text && text.length <= 80 ? [text] : [];
    });
    job.catch(() => cache.delete(id));
    cache.set(id, job);
  }
  return cache.get(id);
}
