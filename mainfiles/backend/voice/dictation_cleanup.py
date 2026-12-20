"""voice/dictation_cleanup.py — Phase 16 P16-REF2: dictation that
lands as writing, not as a raw transcript.

Mechanisms adapted idea-level from a local push-to-talk dictation app
(MIT; see THIRD_PARTY_NOTICES.md): spoken punctuation, filler removal,
and a personal word list ("your words") so names and terms come out
right. Deterministic, on this computer, no model, no network: the
speech engine still does the hearing; this only tidies its text.
The raw transcript is always returned alongside, so nothing is hidden.
"""
from __future__ import annotations

import json
import re

_MAX_CUSTOM_WORDS = 200
_MAX_WORD_CHARS = 80

# Spoken punctuation, longest first. Applied case-insensitively with
# word boundaries; "period" only when it is clearly spoken punctuation
# (preceded by a word, followed by space/end) to spare "period drama"
# as little as a deterministic rule can — the raw text stays visible.
_SPOKEN: list[tuple[str, str]] = [
    (r"\bnew paragraph\b", "\n\n"),
    (r"\bnew line\b", "\n"),
    (r"\bquestion mark\b", "?"),
    (r"\bexclamation (?:mark|point)\b", "!"),
    (r"\bfull stop\b", "."),
    (r"(?<=\w)\s+period(?=\s|$)", "."),
    (r"(?<=\w)\s+comma(?=\s|$)", ","),
    # P51B6-A: "semi colon" became "Semi:" — the colon rule ate
    # its tail. The pair is one spoken mark, matched first.
    # P51B11-A: "std double colon cout" half-converted to
    # "Std double: cout" — the pair is one mark, matched first.
    (r"(?<=\w)\s+double colon\s+(?=\w)", "::"),
    (r"\bsemi[ -]?colon\b", ";"),
    (r"(?<=\w)\s+colon(?=\s|$)", ":"),
    (r"\bopen quote\b", "“"),
    (r"\bclose quote\b", "”"),
    # P51B6-A: spoken brackets were left as words in the prompt.
    (r"\bopen square bracket\b", "["),
    (r"\bclose square bracket\b", "]"),
    (r"\bopen (?:bracket|parenthesis|paren)\b", "("),
    (r"\bclose (?:bracket|parenthesis|paren)\b", ")"),
    # P51B8-A: curly braces for code dictation stayed words.
    (r"\bopen curly (?:bracket|brace)\b", "{"),
    (r"\bclose curly (?:bracket|brace)\b", "}"),
    # P51B8-A: Hinglish spoken punctuation (transliterated Hindi
    # marks) stayed words in the editable prompt.
    (r"\bpurn viram\b", "।"),
    (r"\bprashna? (?:chinh|chihn)\b", "?"),
    (r"\balp viram\b", ","),
    # P51B10-A: ardh/vismay roman twins stayed words.
    (r"\bardh viram\b", ";"),
    (r"\bvismay(?:adibodhak)? (?:chinh|chihn)\b", "!"),
    (r"\bhash ?tag\s+(?=\w)", "#"),
    (r"\bem dash\b", " \u2014 "),
    (r"\ben dash\b", "\u2013"),
    # P51B7-B: spoken symbols for code/email dictation stayed
    # words ("snake underscore game", "gmail dot com", Indian
    # English "at the rate" for @). Only between word characters,
    # so the words as content ("slash command" opening a prompt,
    # "dot dot dot" for an ellipsis) are left alone.
    (r"(?<=\w)\s+(?:at the rate|at sign)\s+(?=\w)", "@"),
    (r"(?<!dot)(?<=[A-Za-z0-9])\s+dot\s+"
     r"(?=(?!dot\b)[A-Za-z0-9])", "."),
    # P51B8-A: a dictated URL/drive path broke at the colon —
    # "http colon slash slash example" landed "Http: slash/…"
    # and "c colon back slash users" landed "C: back/users".
    (r"(?<=:)\s+slash\s+slash\s+(?=\w)", "//"),
    (r"(?<=[A-Za-z]:)\s+back ?slash\s+(?=\w)", r"\\"),
    # P51B11-A: "underscore underscore init underscore
    # underscore" landed "Underscore_init_underscore".
    (r"\bunderscore underscore\s+(\w+)\s+underscore underscore\b",
     r"__\1__"),
    # P51B11-A: "rahul at gmail dot com" kept the word "at"
    # while "at the rate" converted — a plain "at" before a
    # dotted domain is the @ of an email address.
    (r"(?<=\w)\s+at\s+(?=[\w-]+\.(?:com|in|org|net|edu|gov|io|co)\b)",
     "@"),
    (r"(?<=\w)\s+underscore\s+(?=\w)", "_"),
    (r"(?<=\w)\s+hyphen\s+(?=\w)", "-"),
    (r"(?<=\w)\s+(?:back ?slash)\s+(?=\w)", r"\\"),
    (r"(?<=\w)\s+(?:forward slash|slash)\s+(?=\w)", "/"),
    (r"\bhash sign\s+(?=\w)", "#"),
    (r"(?<=[\d)\]}])\s+squared\b", "\u00b2"),  # P51B10-A: (a+b) squared
    (r"(?<=[\d)\]}])\s+cubed\b", "\u00b3"),
    # P51B11-A: letter variables stayed words ("x squared plus
    # y squared = r squared") while digit squares converted.
    (r"(?<![A-Za-z])([A-Za-z])\s+squared\b", "\\1²"),
    (r"(?<![A-Za-z])([A-Za-z])\s+cubed\b", "\\1³"),
    (r"(?<=\d)\s+plus sign\s+(?=\d)", "+"),
    # P51B8-A: spoken maths/comparison/currency stayed words
    # ("2 plus 2 equal to 4", "50 percent", "dollar sign 100",
    # "x greater than y"). Operand-guarded, so content phrases
    # ("plus points", "percentile") stay words.
    (r"(?<=[\d²³½¼¾⅓⅔])\s+plus\s+(?=[\d½¼¾⅓⅔])", "+"),
    (r"(?<=[\d²³½¼¾⅓⅔])\s+minus\s+(?=[\d½¼¾⅓⅔])", "-"),
    # P51B11-A: "x² plus y²" / "x plus 2" / "2 plus x" glued
    # half in words — a square/fraction or a lone letter is
    # an operand too. Content phrases stay words.
    (r"(?<=[²³½¼¾⅓⅔])\s+plus\s+(?=[A-Za-z](?![A-Za-z]))", " + "),
    (r"(?<=[²³½¼¾⅓⅔])\s+minus\s+(?=[A-Za-z](?![A-Za-z]))", " - "),
    (r"(?<![A-Za-z])([A-Za-z])\s+plus\s+(\d)", r"\1 + \2"),
    (r"(?<![A-Za-z])([A-Za-z])\s+minus\s+(\d)", r"\1 - \2"),
    (r"(?<=\d)\s+plus\s+([A-Za-z])(?![A-Za-z])", r" + \1"),
    (r"(?<=\d)\s+minus\s+([A-Za-z])(?![A-Za-z])", r" - \1"),
    # P51B11-A: word operands divided/times stayed words
    # ("distance divided by time", "a times b") while the
    # equals beside them converted — half a formula.
    (r"(?<=[A-Za-z])\s+divided by\s+(?=\w)", " \u00f7 "),
    (r"(?<![A-Za-z])([A-Za-z])\s+(?:times|into)\s+([A-Za-z])(?![A-Za-z])",
     "\\1 × \\2"),
    (r"(?<=\d)\s+(?:mod|modulo)\s+(?=\d)", " % "),
    (r"(?<![A-Za-z])([A-Za-z])\s+(?:mod|modulo)\s+([A-Za-z])(?![A-Za-z])",
     r"\1 % \2"),
    (r"(?<=\d)\s+(?:times|multiplied by)\s+(?=\d)", "×"),
    (r"(?<=\d)\s+divided by\s+(?=\d)", "÷"),
    # P51B10-A: code operators half-converted ("x not = 5",
    # "if x double = 5", "x plus = 1") — worse than words.
    (r"(?<=[\w)])\s+(?:is\s+)?double equals?\s+(?=[\w(])", " == "),
    (r"(?<=[\w)])\s+(?:is\s+)?not equals\s+(?=[\w(])", " != "),
    (r"(?<=[\w)])\s+plus equals\s+(?=[\w(])", " += "),
    (r"(?<=[\w)])\s+minus equals\s+(?=[\w(])", " -= "),
    (r"(?<=[\w)])\s+times equals\s+(?=[\w(])", " *= "),
    (r"(?<![A-Za-z])([A-Za-z]\w*)\s+plus plus\b(?!\s+\d)", r"\1++"),
    (r"(?<![A-Za-z])([A-Za-z]\w*)\s+minus minus\b(?!\s+\d)", r"\1--"),
    (r"(?<=[\w)])\s+(?:is\s+)?greater than equal to\s+(?=[\w(])", " \u2265 "),
    (r"(?<=[\w)])\s+(?:is\s+)?less than equal to\s+(?=[\w(])", " \u2264 "),
    (r"(?<=[\w)])\s+(?:is\s+)?approximately equal to\s+(?=[\w(])", " \u2248 "),
    (r"\bplus minus\s+(?=[\d(])", "\u00b1"),
    # P51B11-A: "to the power minus 3" kept the word minus.
    (r"(?<=[\w)])\s+to the power(?: of)? minus\s+(?=[\w(])", " ^ -"),
    (r"(?<=[\w)])\s+to the power(?: of)?\s+(?=[\w(])", " ^ "),
    # P51B11-A: "x arrow y" stayed words; lone operands only,
    # so "press arrow key" as content is untouched.
    (r"(?<![A-Za-z])([A-Za-z\d])\s+arrow\s+(?=[A-Za-z\d](?![A-Za-z]))",
     "\\1 \u2192 "),
    # P51B11-A: signs stayed words ("negative five plus
    # three" -> "Negative 5+3", "minus 10 degrees" ->
    # "Minus 10°"). A sign before a number/lone letter only.
    (r"\bnegative\s+(\d)", r"-\1"),
    (r"\bnegative\s+([A-Za-z])(?![A-Za-z])", r"-\1"),
    (r"(?<![A-Za-z])([A-Za-z])\s+minus\s+(-[A-Za-z])(?![A-Za-z])",
     r"\1 - \2"),
    (r"\b(temperature|temp)\s+minus\s+(?=\d)", r"\1 -"),
    (r"^minus\s+(?=\d)", "-"),
    (r"\bsquare root of\s+(?=[\w(])", "\u221a"),
    (r"\bcube root of\s+(?=[\w(])", "\u221b"),
    (r"(?<=\d)\s+factorial\b", "!"),
    (r"(?<![A-Za-z])([A-Za-z])\s+factorial\b", r"\1!"),
    # P51B9-A: "x less than or equal to y" half-converted to
    # "x < or equal to y" — the or-equal/not-equal forms are
    # one mark, matched before their shorter tails. A spoken
    # "is" before a comparison is grammar, not content.
    (r"(?<=[\w)])\s+(?:is\s+)?greater than or equal to\s+(?=[\w(])", " \u2265 "),
    (r"(?<=[\w)])\s+(?:is\s+)?less than or equal to\s+(?=[\w(])", " \u2264 "),
    (r"(?<=[\w)])\s+(?:is\s+)?not equal to\s+(?=[\w(])", " \u2260 "),
    (r"(?<=[\w)])\s+(?:is\s+)?not equal\s+(?=[\w(])", " \u2260 "),  # P51B10-A
    (r"(?<=[\w)])\s+(?:is\s+)?equal to\s+(?=[\w(])", " = "),
    (r"(?<=[\w)])\s+equals(?: sign)?\s+(?=[\w(])", " = "),
    (r"(?<=[\w)])\s+(?:is\s+)?greater than\s+(?=[\w(])", " > "),
    (r"(?<=[\w)])\s+(?:is\s+)?less than\s+(?=[\w(])", " < "),
    # P51B9-A: decimal point, Indian-English "into" multiply,
    # squared/cubed and degrees stayed words ("3 point 14",
    # "5 into 4", "30 degrees celsius"). Operand-guarded.
    (r"(?<=\d)\s+point\s+(?=\d)", "."),
    (r"(?<=\d)\s+into\s+(?=\d)", "\u00d7"),
    (r"(?<=\d)\s+degrees?\s+celsius\b", "\u00b0C"),
    (r"(?<=\d)\s+degrees?\s+fahrenheit\b", "\u00b0F"),
    (r"(?<=\d)\s+degrees\b", "\u00b0"),
    # P51B9-A: variable maths ("return x plus y") stayed words
    # while digit maths converted; single letters both sides,
    # so "plus points" / "a plus grade" stay words.
    (r"(?<![A-Za-z])([A-Za-z])\s+plus\s+([A-Za-z])(?![A-Za-z])",
     r"\1 + \2"),
    (r"(?<![A-Za-z])([A-Za-z])\s+minus\s+([A-Za-z])(?![A-Za-z])",
     r"\1 - \2"),
    (r"(?<=\d)\s+percent(?: sign)?\b", "%"),
    (r"\bdollar sign\s+(?=\d)", "$"),
    (r"\brupee sign\s+(?=\d)", "₹"),
    (r"\beuro sign\s+(?=\d)", "€"),
    (r"\bpound sign\s+(?=\d)", "£"),
    # P51B9-A: spoken quotes/backtick/symbols for code dictation
    # and a spoken bullet stayed words in the prompt.
    (r"\bdouble asterisk\s+(?=\w)", "**"),
    (r"\basterisk (?:sign|symbol)\s+(?=\w)", "*"),
    (r"\bpipe (?:sign|symbol)\s+(?=\w)", "| "),
    (r"\bampersand (?:sign|symbol)\s+(?=\w)", "&"),
    (r"\btilde (?:sign|symbol)\s+(?=\w)", "~"),
    (r"\bcaret (?:sign|symbol)\s+(?=\w)", "^"),
    (r"\bfat arrow\s+(?=\w)", "=> "),
    (r"\b(?:right )?arrow (?:sign|symbol)\s+(?=\w)", "\u2192 "),
    (r"\binfinity (?:sign|symbol)\b", "\u221e"),
    (r"\bellipsis\b", "\u2026"),
    (r"\bbullet point\s+(?=\w)", "- "),
    # Hindi spoken punctuation, same standing. P51B9-A: only
    # purn viram/prashn chinh converted; alp/ardh viram and the
    # exclamation mark stayed Devanagari words.
    (r"पूर्ण विराम", "।"),
    (r"प्रश्न चिह्न", "?"),
    (r"अल्प विराम", ","),
    (r"अर्ध विराम", ";"),
    (r"विस्मयादिबोधक चिह्न", "!"),
]

# FIX8-CHAT: 'uh-huh' / 'um-hmm' are answers, not fillers.
# FIX9-CHAT: STT usually writes them unhyphenated ('uh huh',
# 'mm hmm') — the first half was still eaten as a filler.
# FIX33-BACKEND: the mm/uh/um lookbehinds protecting the hmm of
# an answer also protected every repeated filler after the
# first ("um um um hello" kept two). Only hmm needs the
# lookbehind; um/uh/erm repeats are fillers again.
_FILLERS = re.compile(
    r"(?<![A-Za-z]-)"
    r"\b(?:um+|uh+|erm+)\b"
    r"(?![-\s](?:huh|hmm)\b)[,\s]*", re.IGNORECASE)
_FILLER_HMM = re.compile(
    r"(?<![A-Za-z]-)(?<!mm )(?<!uh )(?<!um )"
    r"\bhmm+\b"
    r"(?![-\s]huh\b)[,\s]*", re.IGNORECASE)


def parse_custom_words(raw: str | dict | None) -> dict[str, str]:
    """Parse the your-words map: JSON object of heard -> written.

    Bounded (200 entries, 80 chars a side); anything else is a plain
    ValueError the route turns into 422 — never a silent ignore."""
    if raw is None or raw == "":
        return {}
    data = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, RecursionError) as exc:
            # FIX15-BACKEND: deep-nested JSON raised RecursionError
            # past the route's ValueError mapping — a 500 for a
            # plain bad your-words map.
            raise ValueError("your words must be a JSON object") from exc
    if not isinstance(data, dict):
        raise ValueError("your words must be a JSON object")  # noqa: TRY004 — route maps ValueError to 422
    if len(data) > _MAX_CUSTOM_WORDS:
        raise ValueError(f"your words holds at most {_MAX_CUSTOM_WORDS} entries")
    out: dict[str, str] = {}
    for heard, written in data.items():
        if not isinstance(heard, str) or not isinstance(written, str) \
                or not heard.strip() or not written.strip() \
                or len(heard) > _MAX_WORD_CHARS \
                or len(written) > _MAX_WORD_CHARS:
            raise ValueError("each of your words needs a short heard and written form")
        # FIX10-CHAT: 'AI' and 'ai' (or padded spellings) are one
        # heard form — keeping both let dict order silently pick
        # the written form. Refuse plainly like other bad maps.
        if heard.strip().lower() in {k.lower() for k in out}:
            raise ValueError(
                "each of your words needs a unique heard form")
        out[heard.strip()] = written.strip()
    return out


def _fractions_and_quote(cleaned: str) -> str:
    # P51B11-A: fractions half-converted ("one half plus one
    # fourth" -> "One half plus 1 fourth"). Fraction phrases
    # land as one mark before number words are touched; a
    # bare "half" only beside a maths word ("half hour" and
    # "half day" stay words).
    for _frac, _mark in (("one half", "\u00bd"),
                         ("one quarter", "\u00bc"),
                         ("one fourth", "\u00bc"),
                         ("three quarters", "\u00be"),
                         ("three fourths", "\u00be"),
                         ("three fourth", "\u00be"),
                         ("one third", "\u2153"),
                         ("two thirds", "\u2154")):
        cleaned = re.sub(rf"\b{_frac}\b", _mark, cleaned,
                         flags=re.IGNORECASE)
    cleaned = re.sub(
        r"\bhalf\s+(?=(?:plus|minus|equals|of)\b)", "\u00bd ",
        cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(
        r"\b(plus|minus|equals)\s+half\b", "\\1 \u00bd", cleaned,
        flags=re.IGNORECASE)
    # P51B11-A: "quote hello unquote" stayed words while the
    # open/close-quote twins converted.
    cleaned = re.sub(r"\bquote\s+(.+?)\s+unquote\b",
                     lambda m: "\u201c" + m.group(1) + "\u201d",
                     cleaned, flags=re.IGNORECASE)
    return cleaned


def _spelled_maths(cleaned: str) -> str:
    # P51B10-A: spelled maths half-converted ("two plus two
    # = four"). Number words convert only beside a maths word.
    _nums = {w: str(i) for i, w in enumerate(
        "zero one two three four five six seven eight nine ten "
        "eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen twenty".split())}
    _nums.update(thirty="30", forty="40", fifty="50", sixty="60",
                 seventy="70", eighty="80", ninety="90",
                 hundred="100")  # P51B11-A: "hundred percent"
    _num = "|".join(_nums)
    _op = (r"plus|minus|times|into|divided by|equals?|equal to|"
           r"point|squared|cubed|factorial|percent|degrees?|"
           r"to the power(?: of)?|mod|modulo")  # P51B11-A
    # P51B11-A: "one hundred percent" would land "One 100%".
    cleaned = re.sub(rf"\bone hundred\s+(?=(?:{_op})\b)", "100 ",
                     cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(rf"\b({_num})\s+(?=(?:{_op})\b)",
                     lambda m: _nums[m.group(1).lower()] + " ",
                     cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(rf"\b({_op})\s+({_num})\b",
                     lambda m: m.group(1) + " "
                     + _nums[m.group(2).lower()],
                     cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?<=\d)\s+point\s+(?=\d)", ".", cleaned)
    # Decimal tail digits: "3 point one four" -> 3.14.
    while True:
        _dec = re.sub(rf"(?<=\.\d)\s+({_num})\b",
                      lambda m: _nums[m.group(1).lower()]
                      if len(_nums[m.group(1).lower()]) == 1
                      else " " + m.group(1),
                      cleaned, flags=re.IGNORECASE)
        if _dec == cleaned:
            break
        cleaned = _dec
    # P51B11-A: a leading "point five" landed "Point 5"; as a
    # maths phrase it is 0.5 ("point 5 batao" is a Hinglish
    # list item and stays words).
    cleaned = re.sub(
        r"(^|\b(?:plus|minus|equals|times)\s+)point\s+(\d)"
        r"(?=\s+(?:plus|minus|equals|times)\b|$)",
        r"\g<1>0.\2", cleaned, flags=re.IGNORECASE)
    return cleaned


def clean_dictation(text: str, *, custom_words: dict | None = None) -> dict:
    """Tidy one transcript. Returns {text, raw_text, changed}."""
    raw = text or ""
    cleaned = raw.strip()
    if not cleaned:
        return {"text": "", "raw_text": raw, "changed": False}
    cleaned = _FILLERS.sub("", cleaned)
    # Repeated hmm: each pass removes the first unprotected one
    # ("hmm hmm hello"); an answer's hmm ("mm hmm") is stable.
    while True:
        stripped = _FILLER_HMM.sub("", cleaned)
        if stripped == cleaned:
            break
        cleaned = stripped
    # P51B9-A: spoken quote/backtick PAIRS — single rules ate
    # the closing mark as an opener ("\u2018hello \u2018\u201d
    # world\u201d", "`print x`chalao"). Pair first, hug after.
    for _mark, _open, _close in (("single quote", "\u2018", "\u2019"),
                                 ("double quote", "\u201c", "\u201d"),
                                 ("back ?ticks?", "`", "`")):
        cleaned = re.sub(
            rf"\b{_mark}\s+(.+?)\s+{_mark}(?=\s|$)",
            lambda m, o=_open, c=_close: f"{o}{m.group(1)}{c}",
            cleaned, flags=re.IGNORECASE)
    cleaned = _fractions_and_quote(cleaned)
    cleaned = _spelled_maths(cleaned)
    for pattern, replacement in _SPOKEN:
        cleaned = re.sub(pattern, replacement, cleaned, flags=re.IGNORECASE)
    # P51B11-A: month/weekday names stayed lowercase mid-
    # sentence ("meeting on 5 january", "monday ko school")
    # while a sentence-start twin capitalised.
    cleaned = re.sub(
        r"\b(january|february|march|april|may|june|july|august|"
        r"september|october|november|december|monday|tuesday|"
        r"wednesday|thursday|friday|saturday|sunday)\b",
        lambda m: m.group(1).capitalize(), cleaned,
        flags=re.IGNORECASE)
    # Your words win over everything, longest heard form first.
    # FIX8-CHAT: one pass, so a written form is never re-matched by
    # another entry ('automation' -> 'ai workflow' then 'ai' ->
    # 'artificial intelligence' cascaded into words never chosen).
    # FIX7-CHAT: the written form is literal text, not a regex
    # replacement template. Boundaries only where the heard form
    # starts/ends with a word character, so 'C++' can match.
    words = {heard.lower(): written
             for heard, written in (custom_words or {}).items() if heard}
    if words:
        alternatives = []
        for heard in sorted(words, key=len, reverse=True):
            left = r"\b" if heard[:1].isalnum() or heard[:1] == "_" else ""
            right = (r"\b" if heard[-1:].isalnum() or heard[-1:] == "_"
                     else "")
            alternatives.append(f"{left}{re.escape(heard)}{right}")
        cleaned = re.sub(
            "|".join(alternatives),
            lambda m: words[m.group(0).lower()], cleaned,
            flags=re.IGNORECASE)
    # Tidy spacing the substitutions left behind.
    cleaned = re.sub(r"[ \t]+([.,!?:;।…])(?!=)", r"\1", cleaned)  # P51B10-A: != space
    # P51B11-A: the % hug ate the mod operator's space
    # ("5 % 2" -> "5% 2"); a percent still hugs its number.
    cleaned = re.sub(r"[ \t]+%(?!\s+[A-Za-z0-9])", "%", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r" *\n *", "\n", cleaned).strip()
    # FIX8-CHAT: spoken quotes hug their words ('“sangam”', not
    # '“ sangam ”'); the pronoun I is capitalised like writing.
    cleaned = re.sub(r"“\s+", "“", cleaned)
    cleaned = re.sub(r"\s+”", "”", cleaned)
    # P51B9-A: spoken single quotes/backticks hug like double.
    cleaned = re.sub(r"‘\s+", "‘", cleaned)
    cleaned = re.sub(r"\s+’", "’", cleaned)
    # (backtick pairs already hug; a hug rule here ate the
    # space after the closing tick: "`print x`chalao")
    # P51B6-A: spoken brackets hug ("(hello)", not "( hello )"),
    # and a dictated time/ratio colon between digits hugs both
    # sides ("5: 30" read as a list, not a time).
    cleaned = re.sub(r"([\(\[{])\s+", r"\1", cleaned)
    cleaned = re.sub(r"\s+([\)\]}])", r"\1", cleaned)
    cleaned = re.sub(r"(\d):\s+(\d)", r"\1:\2", cleaned)
    # FIX11-CHAT: "i.e." mid-sentence became "I.e." — the i of an
    # abbreviation is not the pronoun.
    cleaned = re.sub(r"(?<!for )(?<!For )(?<!print )(?<!Print )(?<!return )(?<!Return )(?<!\= )\bi(?='|\s|$|[.,!?;:](?![A-Za-z]))(?!\s+(?:in|equals|plus|minus)\b)(?!\+\+|--)", "I", cleaned)  # P51B10-A: print/return/= i, i++
    # Capitalise sentence starts (never inside your-words output at
    # position 0 if the user chose lowercase — first letter only when
    # the word is not a custom replacement is unknowable; plain rule).
    # FIX8-CHAT: an abbreviation is not a sentence end — 'e.g. the'
    # became 'E.g. The'. Capitalise only after a real boundary.
    abbreviations = {"e.g", "i.e", "etc", "dr", "mr", "mrs", "ms",
                     "prof", "vs", "approx", "fig", "no", "st"}

    def _capitalise(match: re.Match) -> str:
        before = cleaned[:match.start()].rstrip()
        word = re.search(r"([A-Za-z]+(?:\.[A-Za-z]+)*)$", before)
        if word and (word.group(1).lower() in abbreviations
                     # FIX9-CHAT: a dotted acronym (U.S.A.) mid-
                     # sentence is not a sentence end either.
                     or re.fullmatch(r"(?:[A-Za-z]\.)*[A-Za-z]",
                                     word.group(1)) and "." in word.group(1)):
            return match.group(0)
        return match.group(1) + match.group(2).upper()

    # FIX9-CHAT: a quoted sentence start capitalises too.
    # P51B8-A: a Hindi danda ends a sentence too ("ठीक है। phir…").
    cleaned = re.sub(r"(^|[.!?।]\s+“|[.!?।]\s+|\n|^“|^- |\n- )([a-z])",  # P51B9-A bullet item cap
                     _capitalise, cleaned)
    # P51B11-A: that capital landed inside an address dictated
    # first ("Example@gmail.com", "Https://…", "Www.…").
    _first = re.match(r"\S+", cleaned)
    if _first and ("@" in _first.group(0) or "://" in _first.group(0)
                   or _first.group(0).lower().startswith("www.")):
        cleaned = cleaned[:1].lower() + cleaned[1:]
    return {"text": cleaned, "raw_text": raw,
            "changed": cleaned != raw.strip()}
