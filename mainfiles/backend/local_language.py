"""local_language.py — P8-CONN-2 offline dictionary/thesaurus/POS/entity.

Harper-shape, Sangam-native and honest about scope: a bundled common
wordlist (shared with the writing linter), a curated synonym/antonym/
part-of-speech lexicon for common words, ranked spelling suggestions
(edit distance + wordlist order as frequency proxy), a rule-based POS
tagger (lexicon first, suffix/context rules after — a Brill-style
tagger in spirit, not a trained model), and a deterministic entity
typer. Unknown words stay unknown: no invented definitions. The user's
own wordlist additions are stored per account by the route layer.
"""
from __future__ import annotations

import difflib
import re

from .writing_lint import _wordlist

# Curated lexicon: word -> (pos, synonyms, antonyms). Common words only;
# absence means "not in the local lexicon", never a guessed entry.
_LEXICON: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]] = {
    "happy": ("adjective", ("glad", "joyful", "pleased", "delighted"), ("sad", "unhappy")),
    "sad": ("adjective", ("unhappy", "sorrowful", "downcast"), ("happy", "glad")),
    "big": ("adjective", ("large", "huge", "great", "vast"), ("small", "tiny")),
    "small": ("adjective", ("little", "tiny", "compact"), ("big", "large")),
    "fast": ("adjective", ("quick", "rapid", "swift", "speedy"), ("slow",)),
    "slow": ("adjective", ("gradual", "unhurried", "sluggish"), ("fast", "quick")),
    "good": ("adjective", ("fine", "sound", "excellent", "beneficial"), ("bad", "poor")),
    "bad": ("adjective", ("poor", "awful", "harmful"), ("good", "fine")),
    "important": ("adjective", ("significant", "key", "vital", "essential"), ("trivial", "minor")),
    "easy": ("adjective", ("simple", "straightforward", "effortless"), ("hard", "difficult")),
    "hard": ("adjective", ("difficult", "tough", "firm"), ("easy", "soft")),
    "new": ("adjective", ("fresh", "novel", "recent"), ("old",)),
    "old": ("adjective", ("aged", "ancient", "former"), ("new", "young")),
    "strong": ("adjective", ("sturdy", "powerful", "robust"), ("weak",)),
    "weak": ("adjective", ("feeble", "fragile", "faint"), ("strong",)),
    "beautiful": ("adjective", ("lovely", "pretty", "attractive"), ("ugly",)),
    "smart": ("adjective", ("clever", "bright", "intelligent"), ("dull",)),
    "begin": ("verb", ("start", "commence", "open"), ("end", "finish")),
    "end": ("verb", ("finish", "conclude", "close"), ("begin", "start")),
    "make": ("verb", ("create", "build", "produce"), ("destroy",)),
    "build": ("verb", ("construct", "assemble", "make"), ("demolish",)),
    "show": ("verb", ("display", "reveal", "demonstrate"), ("hide",)),
    "hide": ("verb", ("conceal", "cover", "mask"), ("show", "reveal")),
    "help": ("verb", ("assist", "aid", "support"), ("hinder",)),
    "use": ("verb", ("apply", "employ", "utilize"), ()),
    "get": ("verb", ("obtain", "receive", "gain"), ("lose", "give")),
    "give": ("verb", ("provide", "offer", "hand"), ("take", "receive")),
    "take": ("verb", ("grab", "seize", "accept"), ("give",)),
    "ask": ("verb", ("inquire", "question", "request"), ("answer",)),
    "answer": ("verb", ("reply", "respond"), ("ask",)),
    "idea": ("noun", ("concept", "notion", "thought"), ()),
    "problem": ("noun", ("issue", "difficulty", "trouble"), ("solution",)),
    "solution": ("noun", ("answer", "fix", "resolution"), ("problem",)),
    "result": ("noun", ("outcome", "consequence", "effect"), ("cause",)),
    "way": ("noun", ("method", "path", "manner"), ()),
    "work": ("noun", ("job", "labour", "task"), ("rest", "play")),
    "time": ("noun", ("period", "moment", "duration"), ()),
    "people": ("noun", ("folk", "public", "persons"), ()),
    "quickly": ("adverb", ("rapidly", "swiftly", "fast"), ("slowly",)),
    "very": ("adverb", ("extremely", "highly", "greatly"), ("barely",)),
    "often": ("adverb", ("frequently", "regularly"), ("rarely", "seldom")),
}

_FUNCTION_POS: dict[str, str] = {}
for _pos, _words in {
    "determiner": "the a an this that these those each every any no some",
    "pronoun": "i you he she it we they me him her us them my your his its our their who what which",
    "preposition": "in on at to from with by for of about over under after before between through during without within",
    "conjunction": "and but or nor so yet because although if when while unless since",
    "auxiliary": "is are was were be been being am do does did have has had will would can could shall should may might must",
    "adverb": "not very often always never now then here there how why when where also just only even still already",
}.items():
    for _w in _words.split():
        _FUNCTION_POS[_w] = _pos

_WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")


def lookup(word: str, user_words: set[str] | None = None) -> dict:
    """Dictionary + thesaurus entry for one word (local data only)."""
    w = (word or "").strip().lower()
    if not _WORD_RE.fullmatch(w):
        raise ValueError("word must be a single word (letters only)")
    wordlist = _wordlist()
    known = w in wordlist or w in _LEXICON or w in _FUNCTION_POS
    in_user = bool(user_words and w in user_words)
    pos, synonyms, antonyms = _LEXICON.get(w, (None, (), ()))
    if pos is None:
        pos = _FUNCTION_POS.get(w)
    return {
        "word": w,
        "known": known or in_user,
        "in_wordlist": w in wordlist,
        "in_user_wordlist": in_user,
        "part_of_speech": pos,  # None = local lexicon does not know
        "synonyms": list(synonyms),
        "antonyms": list(antonyms),
        "suggestions": [] if (known or in_user) else suggest(w),
        "source": "local",
    }


def suggest(word: str, limit: int = 8) -> list[dict]:
    """Ranked spelling suggestions: similarity first, then wordlist order."""
    w = word.lower()
    ordered = sorted(_wordlist())
    close = difflib.get_close_matches(w, ordered, n=limit * 3, cutoff=0.6)
    ranked = sorted(
        close,
        key=lambda c: (-difflib.SequenceMatcher(None, w, c).ratio(),
                       abs(len(c) - len(w)), c))
    return [{"word": c,
             "score": round(difflib.SequenceMatcher(None, w, c).ratio(), 3)}
            for c in ranked[:limit]]


def _suffix_pos(word: str) -> str | None:
    if word.endswith("ly") and len(word) > 3:
        return "adverb"
    if word.endswith(("tion", "sion", "ness", "ment", "ity", "ance", "ence")):
        return "noun"
    if word.endswith(("ous", "ful", "less", "able", "ible", "ive", "al")):
        return "adjective"
    if word.endswith(("ize", "ise", "ify", "ate")) and len(word) > 4:
        return "verb"
    if word.endswith("ing") and len(word) > 4:
        return "verb"
    if word.endswith("ed") and len(word) > 3:
        return "verb"
    if word.endswith("s") and len(word) > 3:
        return "noun"
    return None


def tag_text(text: str) -> list[dict]:
    """Rule POS tagger: lexicon, then context (after determiner/auxiliary),
    then suffix rules. Each tag names the rule that produced it."""
    tokens = _WORD_RE.findall(text or "")[:500]
    out: list[dict] = []
    prev_pos: str | None = None
    for token in tokens:
        w = token.lower()
        if w in _FUNCTION_POS:
            pos, rule = _FUNCTION_POS[w], "lexicon"
        elif w in _LEXICON:
            pos, rule = _LEXICON[w][0], "lexicon"
        elif prev_pos == "determiner":
            pos, rule = "noun", "after-determiner"
        elif prev_pos == "auxiliary":
            pos, rule = "verb", "after-auxiliary"
        elif prev_pos == "pronoun" and _suffix_pos(w) in (None, "noun", "verb"):
            pos, rule = "verb", "after-pronoun"
        elif _suffix_pos(w):
            pos, rule = _suffix_pos(w), "suffix"
        elif token[:1].isupper():
            pos, rule = "proper-noun", "capitalized"
        else:
            pos, rule = "noun", "default"
        out.append({"token": token, "pos": pos, "rule": rule})
        prev_pos = pos
    return out


# ---------------------------------------------------------------------------
# Entity typing (flowsint-shape): deterministic classifier, no model.
# ---------------------------------------------------------------------------

_ORG_SUFFIX = re.compile(
    r"\b(inc|corp|corporation|ltd|llc|gmbh|company|co|university|institute|"
    r"bank|labs|systems|technologies|foundation|agency|ministry)\.?$", re.I)
_PLACE_SUFFIX = re.compile(
    r"\b(city|town|village|river|mountain|street|road|avenue|airport|"
    r"island|country|state|province|district)$", re.I)
_TECH = {"python", "javascript", "typescript", "rust", "java", "kubernetes",
         "docker", "linux", "windows", "android", "ios", "api", "sql",
         "html", "css", "react", "postgres", "sqlite"}


def type_entity(name: str) -> dict:
    raw = (name or "").strip()
    if not raw:
        raise ValueError("entity name is required")
    low = raw.lower()
    if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", raw):
        kind, why = "email", "email shape"
    elif re.match(r"https?://", low) or re.fullmatch(r"[\w-]+(\.[\w-]+)+(/\S*)?", raw):
        kind, why = "url", "URL/domain shape"
    elif re.fullmatch(r"[$€£₹]\s?[\d,]+(\.\d+)?[kmb]?", low) or \
            re.fullmatch(r"[\d,]+(\.\d+)?\s?(usd|eur|gbp|inr|dollars|rupees)", low):
        kind, why = "money", "currency amount"
    elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw) or \
            re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(,?\s+\d{4})?\b", low):
        kind, why = "date", "date shape"
    elif re.fullmatch(r"\+?[\d][\d\s().-]{6,}\d", raw):
        kind, why = "phone", "phone shape"
    elif low in _TECH:
        kind, why = "technology", "known technology term"
    elif _ORG_SUFFIX.search(raw):
        kind, why = "organization", "organization suffix"
    elif _PLACE_SUFFIX.search(raw):
        kind, why = "place", "place suffix"
    elif re.fullmatch(r"[A-Z][a-z]+(\s+[A-Z][a-z]+){1,2}", raw):
        kind, why = "person", "capitalized name shape (heuristic)"
    elif re.fullmatch(r"[A-Z][A-Za-z0-9&.-]*(\s+[A-Z][A-Za-z0-9&.-]*)+", raw):
        kind, why = "organization", "capitalized multiword (heuristic)"
    else:
        kind, why = "other", "no rule matched"
    return {"name": raw, "type": kind, "reason": why}
