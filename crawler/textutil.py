"""Tokenizer shared by the index builder. site/search.js must match it exactly."""
import unicodedata
import regex

CJK = r"\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}\p{Script=Thai}"
# Each CJK/Thai character is its own token, so terms match inside unspaced text.
TOKEN = regex.compile(rf"[{CJK}]|(?:(?![{CJK}])[\p{{L}}\p{{M}}\p{{N}}])+", regex.V1)


def tokenize(text):
    return TOKEN.findall(unicodedata.normalize("NFKC", text or "").lower())


def shard_of(token, shards):
    """32-bit FNV-1a over UTF-8."""
    h = 0x811C9DC5
    for b in token.encode("utf-8"):
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h % shards
