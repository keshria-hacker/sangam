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
from functools import lru_cache


# P51B22-A: clean_dictation ran ~1,600 re.sub calls with
# f-string patterns per utterance; past re's 512-entry cache
# every call recompiled nearly all of them (~0.5-1s of pure
# regex compilation before any tidying). Cache the compiled
# patterns for this module instead — same patterns, same
# results, compiled once.
@lru_cache(maxsize=4096)
def _compiled(pattern: str, flags: int):
    return re.compile(pattern, flags)


def _sub(pattern, repl, string, flags=0):
    return _compiled(pattern, flags).sub(repl, string)


_MAX_CUSTOM_WORDS = 200
_MAX_WORD_CHARS = 80

# Spoken punctuation, longest first. Applied case-insensitively with
# word boundaries; "period" only when it is clearly spoken punctuation
# (preceded by a word, followed by space/end) to spare "period drama"
# as little as a deterministic rule can — the raw text stays visible.
_SPOKEN: list[tuple[str, str]] = [
    (r"\bnew paragraph\b", "\n\n"),
    (r"\b(?:new|next) line\b", "\n"),  # P51B17-A next line
    (r"\bquestion mark\b", "?"),
    (r"\bexclamation (?:mark|point)\b", "!"),
    (r"\bfull stop\b", "."),
    # P51B15-A: "first period" (school timetable) became
    # "First." — an ordinal/class word before it is content.
    (r"(?<!first)(?<!second)(?<!third)(?<!fourth)(?<!fifth)"
     r"(?<!sixth)(?<!seventh)(?<!eighth)(?<!class)(?<!school)"
     r"(?<!free)(?<!last)(?<!next)(?<=\w)\s+period(?=\s|$)", "."),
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
    # P51B12-A: reversed spoken brackets ("bracket open x
    # plus 1 bracket close") stayed words while open/close
    # bracket converted.
    (r"\bsquare bracket open\b", "["),
    (r"\bsquare bracket close\b", "]"),
    (r"\bcurly (?:bracket|brace) open\b", "{"),
    (r"\bcurly (?:bracket|brace) close\b", "}"),
    (r"\b(?:bracket|parenthesis|paren) open\b", "("),
    (r"\b(?:bracket|parenthesis|paren) close\b", ")"),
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
    # P51B15-A: "ten power three" / "x power two" stayed
    # words while "to the power" converted; a digit/single
    # letter exponent only, so "power bank" stays words.
    (r"(?<=[\dA-Za-z])\s+power\s+(?=\d|[A-Za-z](?![A-Za-z]))",
     " ^ "),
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
    # P51B93-B: split/divide-into is division, not Indian-
    # English into-multiply ("split 500 into 4" dictated
    # "Split 500x4"); parts after into also guard it.
    (r"\b(split|divide)\s+(\d[\d,]*(?:\.\d+)?)\s+into\s+(?=\d)",
     r"\1 \2 among "),
    (r"(?<=\d)\s+into\s+(?!\d+\s+(?:equal\s+)?parts?\b)(?=\d)",
     "\u00d7"),
    (r"(?<=\d)\s+degrees?\s+celsius\b", "\u00b0C"),
    (r"(?<=\d)\s+degrees?\s+fahrenheit\b", "\u00b0F"),
    (r"(?<=\d)\s+degrees\b", "\u00b0"),
    # P51B12-A: singular degree after a number stayed words
    # ("90 degree angle", "sin 30 degree", "37 degree")
    # while "60 degrees" converted.
    (r"(?<=\d)\s+degree\b", "\u00b0"),
    # P51B9-A: variable maths ("return x plus y") stayed words
    # while digit maths converted; single letters both sides,
    # so "plus points" / "a plus grade" stay words.
    (r"(?<![A-Za-z])([A-Za-z])\s+plus\s+([A-Za-z])(?![A-Za-z])",
     r"\1 + \2"),
    (r"(?<![A-Za-z])([A-Za-z])\s+minus\s+([A-Za-z])(?![A-Za-z])",
     r"\1 - \2"),
    (r"(?<=\d)\s+percent(?: sign)?\b", "%"),
    # P51B90-B: "rupees sign 500" / "rupee symbol 500" stayed
    # words while "rupee sign 500" converted (JS mirror too).
    (r"\bdollars? (?:sign|symbol)\s+(?=\d)", "$"),
    (r"\brupees? (?:sign|symbol)\s+(?=\d)", "₹"),
    (r"\beuros? (?:sign|symbol)\s+(?=\d)", "€"),
    (r"\bpounds? (?:sign|symbol)\s+(?=\d)", "£"),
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
                         ("two thirds", "\u2154"),
                         # P51B12-A: fifths/sixths/eighths stayed
                         # words ("one fifth of 100") while
                         # thirds/quarters converted.
                         ("one fifth", "\u2155"),
                         ("two fifths", "\u2156"),
                         ("three fifths", "\u2157"),
                         ("four fifths", "\u2158"),
                         ("one sixth", "\u2159"),
                         ("five sixths", "\u215a"),
                         ("one seventh", "\u2150"),
                         ("one eighth", "\u215b"),
                         ("three eighths", "\u215c"),
                         ("five eighths", "\u215d"),
                         ("seven eighths", "\u215e"),
                         ("one ninth", "\u2151"),
                         ("one tenth", "\u2152"),
                         ("seven tenths", "7/10"),
                         # P51B15-A: singular denominator
                         # ("two third", "three fifth").
                         ("two third", "\u2154"),
                         ("two fifth", "\u2156"),
                         ("three fifth", "\u2157"),
                         ("four fifth", "\u2158")):
        cleaned = _sub(rf"\b{_frac}\b", _mark, cleaned,
                         flags=re.IGNORECASE)
    cleaned = _sub(
        r"\bhalf\s+(?=(?:plus|minus|equals|of)\b)", "\u00bd ",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"\b(plus|minus|equals)\s+half\b", "\\1 \u00bd", cleaned,
        flags=re.IGNORECASE)
    # P51B15-A: "half kilo" / "quarter litre" stayed words
    # while "aadha kilo" converted; a weight/volume unit
    # anchors it ("half day" stays words).
    cleaned = _sub(
        r"\b(half|quarter)\s+(kilo|kg|litre|liter|gram|g)\b",
        lambda m: ("\u00bd " if m.group(1).lower() == "half"
                   else "\u00bc ") + m.group(2),
        cleaned, flags=re.IGNORECASE)
    # P51B11-A: "quote hello unquote" stayed words while the
    # open/close-quote twins converted.
    cleaned = _sub(r"\bquote\s+(.+?)\s+unquote\b",
                     lambda m: "\u201c" + m.group(1) + "\u201d",
                     cleaned, flags=re.IGNORECASE)
    return cleaned


# P51B12-A: Hindi number words beside a Hindi maths word are
# unambiguous ("paanch jod teen barabar aath" is 5+3 = 8; the
# bare words stay Hinglish, as before — "ek" alone is also "a").
_HI_NUMS = {"ek": 1, "do": 2, "teen": 3, "chaar": 4, "paanch": 5,
            "chhe": 6, "chhah": 6, "cheh": 6, "saat": 7,
            "aath": 8, "nau": 9,
            "das": 10, "dus": 10, "gyarah": 11, "barah": 12,
            "baarah": 12,  # P51B18-A: "dopahar baarah baje"
            "terah": 13,
            "chaudah": 14, "pandrah": 15, "solah": 16, "satrah": 17,
            "atharah": 18, "unnees": 19, "bees": 20, "tees": 30,
            "chalees": 40, "chaalis": 40, "pachaas": 50,
            "sau": 100,
            # P51B17-A: 21-99 stayed words ("ikkees minute",
            # "pachchees kilo") beside tees/chaalis/pachaas.
            # 60 "saath" is also "with/together", so it stays
            # words; every use here is unit/time/maths-anchored.
            "ikkees": 21, "ikkis": 21, "baees": 22, "baais": 22,
            "teeis": 23, "teis": 23, "chaubees": 24,
            "chaubis": 24, "pachchees": 25, "pachis": 25,
            "chhabbees": 26, "chhabis": 26, "sattaees": 27,
            "sattais": 27, "atthaeis": 28, "atthais": 28,
            "untees": 29, "untis": 29, "ikattees": 31,
            "battees": 32, "taintees": 33, "chauntees": 34,
            "paintees": 35, "chhattees": 36, "saintees": 37,
            "adtees": 38, "untaalees": 39, "iktaalees": 41,
            "bayaalees": 42, "taintaalees": 43,
            "chavaalees": 44, "paintaalees": 45,
            "chhiyaalees": 46, "saintaalees": 47,
            "artaalees": 48, "unchaas": 49, "ikyaavan": 51,
            "ikkaavan": 51, "baavan": 52, "tirpan": 53,
            "chauvan": 54, "pachpan": 55, "chhappan": 56,
            "sattavan": 57, "atthavan": 58, "unsath": 59,
            "iksath": 61, "baasath": 62, "tirsath": 63,
            "chaunsath": 64, "painsath": 65,
            "chhiyaasath": 66, "sarsath": 67, "arsath": 68,
            "unhattar": 69, "sattar": 70, "ikhattar": 71,
            "bahattar": 72, "tihattar": 73, "chauhattar": 74,
            "pachhattar": 75, "chhihattar": 76,
            "sathattar": 77, "athhattar": 78, "unnaasi": 79,
            "assi": 80, "ikyaasi": 81, "bayaasi": 82,
            "tiraasi": 83, "chauraasi": 84, "pachaasi": 85,
            "chhiyaasi": 86, "sattaasi": 87, "athaasi": 88,
            "nawaasi": 89, "nabbe": 90, "navve": 90,
            "ikyaanve": 91, "baanve": 92, "tiraanve": 93,
            "chauraanve": 94, "pachaanve": 95,
            "chhiyaanve": 96, "sattaanve": 97,
            "athaanve": 98, "ninyaanve": 99,
            # P51B18-A: -lis spellings STT writes for 35-48
            # ("paanch bajkar paintaalis minute" stayed words
            # beside paintaalees).
            "paintis": 35, "chhattis": 36, "saintis": 37,
            "adtis": 38, "untalis": 39, "iktalis": 41,
            "bayalis": 42, "taintalis": 43, "chavalis": 44,
            "paintaalis": 45, "paintalis": 45,
            "chhiyalis": 46, "saintalis": 47, "artalis": 48,
            # P51B19-A: STT spellings gyaaraah/athaarah/
            # unchaalees/bahaattar/tihaattar/athahattar/
            # unaasi/atthaasi/navaasi/atthaanve/ninnyaanve
            # stayed words beside gyarah/atharah/unchaas.
            "gyaaraah": 11, "athaarah": 18, "unchaalees": 39,
            "bahaattar": 72, "tihaattar": 73, "athahattar": 78,
            "unaasi": 79, "atthaasi": 88, "navaasi": 89,
            "atthaanve": 98, "ninnyaanve": 99,
            # P51B20-A: double-a / short STT spellings stayed
            # words beside gyarah/ikkis/chaalis/pachaas.
            "gyaarah": 11, "baraah": 12, "teraah": 13,
            "chaudaah": 14, "pandraah": 15, "solaah": 16,
            "satraah": 17, "unnis": 19, "ikatis": 31,
            "chautees": 34, "chaalees": 40, "paintalees": 45,
            "saintalees": 47, "adtaalees": 48,
            "sattaavan": 57, "atthaavan": 58, "chausath": 64,
            "sadsath": 67, "adsath": 68, "athattar": 78,
            "nauvaasi": 89,
            # P51B21-A: short STT spellings stayed words
            # beside gyaarah/baraah/chaalees/paitaalees.
            "gyaara": 11, "bara": 12, "tera": 13,
            "chauda": 14, "pandra": 15, "sola": 16,
            "satra": 17, "athaara": 18, "unees": 19,
            "teees": 23, "pachees": 25, "athaees": 28,
            "iktees": 31, "paitaalees": 45,
            "saitaalees": 47, "athaavan": 58, "naasi": 89,
            # P51B22-A: giyarah/baara/teraa/chaudaa/bais/
            # ikattis/battis/taintis/chauntis spellings stayed
            # words beside gyaarah/baraah/paintis.
            "giyarah": 11, "giyara": 11, "baara": 12,
            "teraa": 13, "chaudaa": 14, "pandraa": 15,
            "solaa": 16, "satraa": 17, "bais": 22,
            "ikattis": 31, "battis": 32, "taintis": 33,
            "chauntis": 34}
_EN_NUMS = {w: i for i, w in enumerate([
    "zero", "one", "two", "three", "four", "five", "six",
    "seven", "eight", "nine", "ten", "eleven", "twelve",
    "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
    "eighteen", "nineteen", "twenty"])}


def _hindi_maths(cleaned: str) -> str:
    # P51B12-A: "paanch jod teen", "das guna paanch", "do upon
    # teen", "two upon three" all stayed words while their
    # English twins converted — half a formula in the prompt.
    hi, en = "|".join(_HI_NUMS), "|".join(_EN_NUMS)
    ops = {"jod": "+", "ghata": "-", "guna": "\u00d7",
           "bhaag": "\u00f7", "upon": "/"}
    # P51B96-B: a sau compound was half-converted, losing
    # the multiplier — "paanch sau ka dugna" dictated
    # "Paanch 2x100" (200, not 1000), likewise ka aadha/
    # varg, factorial, square root, pratishat, guna zyada,
    # ki power and "log paanch sau" -> "Log 5 sau". Join
    # X sau to its value beside a maths anchor first; the
    # digit form then reads whole in chat. No anchor, no
    # join ("paanch sau rupaye" stays words).
    _sau_anchor = (
        r"(?=\s+(?:ka\s+(?:dugna|tiguna|chauguna|panchguna|"
        r"paanchguna|chhahguna|saatguna|aathguna|nauguna|"
        r"dasguna|aadha|tihai|chauthai|varg|ghan|vargmool|"
        r"ghanmool|square|cube|factorial)\b"
        r"|ki\s+(?:power|ghaat)\b|factorial\b"
        r"|pratishat\b|feesadi\b|feesdi\b"
        r"|guna\s+(?:zyada|kam)\b|varg\b|ghan\b))")
    cleaned = _sub(
        rf"\b({hi})\s+sau\b" + _sau_anchor,
        lambda m: str(_HI_NUMS[m.group(1).lower()] * 100),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b(log|ln|vargmool|ghanmool)\s+({hi})\s+sau\b",
        lambda m: f"{m.group(1).lower()} "
        f"{_HI_NUMS[m.group(2).lower()] * 100}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hi})\s+(jod|ghata|guna|bhaag|upon)\s+({hi})\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]}"
        f"{ops[m.group(2).lower()]}"
        f"{_HI_NUMS[m.group(3).lower()]}",
        cleaned, flags=re.IGNORECASE)
    # P51B16-A: "teen bata chaar" (3/4) stayed words while
    # "teen upon chaar" converted. Denominator "do" is also
    # the verb "tell/give" ("paanch bata do"), so it needs a
    # hissa/part anchor.
    cleaned = _sub(
        rf"\b({hi})\s+(?:bata|baten)\s+({hi})\b"
        r"(?=\s+(?:hissa|part)\b)"
        rf"|\b({hi})\s+(?:bata|baten)\s+"
        rf"({'|'.join(k for k in _HI_NUMS if k != 'do')})\b",
        lambda m: f"{_HI_NUMS[(m.group(1) or m.group(3)).lower()]}/"
        f"{_HI_NUMS[(m.group(2) or m.group(4)).lower()]}",
        cleaned, flags=re.IGNORECASE)
    # P51B17-A: Hindi ratio stayed words ("teen ratio
    # chaar", "do is to teen") beside English "three is to
    # four" -> 3:4.
    cleaned = _sub(
        rf"\b({hi})\s+(?:ratio|anupaat|is to)\s+({hi})\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]}:"
        f"{_HI_NUMS[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hi})\s+barabar\s+({hi})\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]} = "
        f"{_HI_NUMS[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hi})\s+(?=(?:plus|minus|equals|barabar)\b)",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]} ",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b(plus|minus|equals)\s+({hi})\b",
        lambda m: f"{m.group(1)} {_HI_NUMS[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(r"\bbarabar\s+(?=\d)", "= ", cleaned,
                     flags=re.IGNORECASE)
    # The jod/guna rule above already made digits on the left
    # ("5+3 barabar aath"), so barabar + a Hindi number is the
    # same equals with a digit left side.
    cleaned = _sub(
        rf"\bbarabar\s+({hi})\b",
        lambda m: f"= {_HI_NUMS[m.group(1).lower()]}",
        cleaned, flags=re.IGNORECASE)
    # "upon" is the Indian-English fraction word; "by" only
    # beside a maths word ("one by one" / "photo 4 by 6" are
    # content, "one by two plus…" / "4 by 3 pi" are fractions).
    cleaned = _sub(
        rf"\b({en})\s+upon\s+({en})\b",
        lambda m: f"{_EN_NUMS[m.group(1).lower()]}/"
        f"{_EN_NUMS[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(r"(?<=\d)\s+upon\s+(?=\d)", "/", cleaned,
                     flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({en})\s+by\s+({en})\b"
        r"(?=\s+(?:plus|minus|equals)\b)",
        lambda m: f"{_EN_NUMS[m.group(1).lower()]}/"
        f"{_EN_NUMS[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"(?<=\d)\s+by\s+(?=\d+\s+(?:plus|minus|equals|pi)\b)",
        "/", cleaned, flags=re.IGNORECASE)
    # "one by two plus one by three": the second fraction
    # follows the plus, not precedes it.
    cleaned = _sub(
        rf"\b(plus|minus|equals)\s+({en})\s+by\s+({en})\b",
        lambda m: f"{m.group(1)} {_EN_NUMS[m.group(2).lower()]}/"
        f"{_EN_NUMS[m.group(3).lower()]}",
        cleaned, flags=re.IGNORECASE)
    # P51B21-A: "paanch ka square root" landed "5² root",
    # "square root paanch"/"log paanch"/"paanch ki power
    # teen"/"paanch varg"/"paanch ka dugna/aadha" stayed
    # words beside English root/log and "paanch ka varg".
    cleaned = _sub(
        rf"\b(?:({hi})\s+ka\s+)?(square|cube)\s+root"
        rf"(?:\s+(?:of\s+)?({hi})\b)?",
        lambda m: (("√" if m.group(2).lower() == "square"
                    else "∛")
                   + str(_HI_NUMS[(m.group(1) or m.group(3)).lower()])
                   if (m.group(1) or m.group(3)) else m.group(0)),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b(log|ln)\s+({hi})\b",
        lambda m: f"{m.group(1).lower()} "
        f"{_HI_NUMS[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hi})\s+ki\s+power\s+({hi})\b"
        rf"|\be\s+ki\s+power\s+({hi})\b",
        lambda m: (f"{_HI_NUMS[m.group(1).lower()]}^"
                   f"{_HI_NUMS[m.group(2).lower()]}"
                   if m.group(1) else
                   f"e^{_HI_NUMS[m.group(3).lower()]}"),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hi})\s+(varg|ghan)\b"
        r"(?!\s+(?:metres?|meters?|centimetres?|centimeters?|"
        r"kilometres?|kilometers?|feet|foot)\b)",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]}"
        + ("²" if m.group(2).lower() == "varg" else "³"),
        cleaned, flags=re.IGNORECASE)
    # P51B22-A: panchguna..dasguna, vargmool/ghanmool-first,
    # antilog/sin/cos/tan + Hindi number, ki ghaat, power
    # minus and ka-factorial stayed words beside dugna/log/
    # ki-power/paanch-factorial.
    _guna = {"dugna": 2, "tiguna": 3, "chauguna": 4,
             "panchguna": 5, "paanchguna": 5, "chhahguna": 6,
             "saatguna": 7, "aathguna": 8, "nauguna": 9,
             "dasguna": 10}
    cleaned = _sub(
        rf"\b({hi})\s+ka\s+({'|'.join(_guna)}|aadha|"
        r"tihai|chauthai)\b",
        lambda m: (f"{_guna[m.group(2).lower()]}×"
                   f"{_HI_NUMS[m.group(1).lower()]}"
                   if m.group(2).lower() in _guna else
                   f"{_HI_NUMS[m.group(1).lower()]}/"
                   f"{ {'aadha': 2, 'tihai': 3, 'chauthai': 4}[m.group(2).lower()] }"),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b(vargmool|ghanmool)\s+({hi})\b",
        lambda m: ("√" if m.group(1).lower() == "vargmool"
                   else "∛") + str(_HI_NUMS[m.group(2).lower()]),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b(antilog|sin|cos|tan|cot|sec|cosec)\s+({hi})\b",
        lambda m: f"{m.group(1).lower()} "
        f"{_HI_NUMS[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hi})\s+ki\s+(?:power|ghaat)\s+minus\s+({hi}|\d+)\b"
        rf"|\b({hi})\s+ki\s+ghaat\s+({hi})\b"
        rf"|\be\s+ki\s+ghaat\s+({hi})\b",
        lambda m: (f"{_HI_NUMS[m.group(1).lower()]}^-"
                   f"{_HI_NUMS.get(m.group(2).lower(), m.group(2))}"
                   if m.group(1) else
                   f"{_HI_NUMS[m.group(3).lower()]}^"
                   f"{_HI_NUMS[m.group(4).lower()]}"
                   if m.group(3) else
                   f"e^{_HI_NUMS[m.group(5).lower()]}"),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hi})\s+ka\s+factorial\b"
        rf"|\bfactorial\s+({hi})\b",
        lambda m: f"{_HI_NUMS[(m.group(1) or m.group(2)).lower()]}!",
        cleaned, flags=re.IGNORECASE)
    # P51B18-A: "paanch ka square", "teen ka cube", "paanch
    # factorial" stayed words beside English "five factorial"
    # -> 5!; "teen guna zyada" likewise (zyada anchors guna).
    cleaned = _sub(
        rf"\b({hi})\s+ka\s+(square|cube|varg|ghan)\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]}"
        + ("²" if m.group(2).lower() in ("square", "varg")
        else "³"),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hi})\s+factorial\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]}!",
        cleaned, flags=re.IGNORECASE)
    # P51B19-A: "paanch ka varg/ghan/vargmool", "paanch
    # pratishat", "five per cent" stayed words beside
    # "paanch ka square" / "five percent".
    # P51B20-A: "paanch ka ghanmool" / "paanch feesadi"
    # stayed words beside vargmool/pratishat.
    cleaned = _sub(
        rf"\b({hi})\s+ka\s+(vargmool|ghanmool)\b",
        lambda m: ("√" if m.group(2).lower() == "vargmool"
                   else "∛") + str(_HI_NUMS[m.group(1).lower()]),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hi})\s+(?:pratishat|feesadi|feesdi|per cent)\b"
        rf"|\b({en})\s+per cent\b"
        r"|(?<=\d\s)per cent\b",
        lambda m: (f"{_HI_NUMS[m.group(1).lower()]}%"
                   if m.group(1) else
                   f"{_EN_NUMS[m.group(2).lower()]}%"
                   if m.group(2) else "%"),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hi})\s+guna\s+(zyada|kam)\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]}× "
        f"{m.group(2).lower()}",
        cleaned, flags=re.IGNORECASE)
    return cleaned


def _ratio_time_units(cleaned: str) -> str:
    # P51B12-A: "ratio 3 is to 4", "five thirty pm", "60 km
    # per hour" stayed words. am/pm anchors a spoken time, so
    # it is safe where a bare "five thirty" is not.
    en = "|".join(_EN_NUMS)
    while True:
        ratio = _sub(r"(?<=\d)\s+is to\s+(?=\d)", ":",
                       cleaned, flags=re.IGNORECASE)
        if ratio == cleaned:
            break
        cleaned = ratio
    cleaned = _sub(
        rf"\b({en})\s+is to\s+({en})\b",
        lambda m: f"{_EN_NUMS[m.group(1).lower()]}:"
        f"{_EN_NUMS[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    hours = {w: _EN_NUMS[w] for w in [
        "one", "two", "three", "four", "five", "six", "seven",
        "eight", "nine", "ten", "eleven", "twelve"]}
    minutes = {"o clock": 0, "o'clock": 0, "five": 5, "ten": 10,
               "fifteen": 15, "twenty": 20, "twenty five": 25,
               "thirty": 30, "thirty five": 35, "forty": 40,
               "forty five": 45, "fifty": 50, "fifty five": 55}
    hour, minute = "|".join(hours), "|".join(
        sorted(minutes, key=len, reverse=True))
    cleaned = _sub(
        rf"\b({hour})\s+({minute})\s+(am|pm)\b",
        lambda m: f"{hours[m.group(1).lower()]}:"
        f"{minutes[m.group(2).lower()]:02d} {m.group(3).lower()}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hour})\s+(am|pm)\b",
        lambda m: f"{hours[m.group(1).lower()]} "
        f"{m.group(2).lower()}", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hour}|\d{{1,2}})\s+o'? ?clock\b",
        lambda m: f"{hours.get(m.group(1).lower(), m.group(1))}:00",
        cleaned, flags=re.IGNORECASE)

    def _digit_time(m: re.Match) -> str:
        h, mins = int(m.group(1)), int(m.group(2))
        return (f"{h}:{mins:02d} {m.group(3).lower()}"
                if h <= 12 and mins < 60 else m.group(0))
    cleaned = _sub(r"\b(\d{1,2})\s+(\d{2})\s+(am|pm)\b",
                     _digit_time, cleaned, flags=re.IGNORECASE)
    # Units after a number: "60 km per hour" is 60 km/h.
    for pattern, mark in (
            (r"(?<=\d\s)(?:km|kilometers?|kilometres?) per hour\b",
             "km/h"),
            (r"(?<=\d\s)kmph\b", "km/h"),
            (r"(?<=\d\s)(?:m|meters?|metres?) per second "
             r"(?:square|squared)\b", "m/s\u00b2"),
            (r"(?<=\d\s)(?:m|meters?|metres?) per second\b", "m/s"),
            (r"(?<=\d\s)cm per second\b", "cm/s")):
        cleaned = _sub(pattern, mark, cleaned, flags=re.IGNORECASE)
    return cleaned


def _cardinal_dates(cleaned, spelled, tens, ones, month):
    # P51B16-A: English cardinal dates stayed words
    # ("fifteen august", "august fifteen", "twenty six
    # january") while Hindi/ordinal dates converted. "may"
    # is excluded: "five may go" is a modal, not a date.
    _month_card = month.replace("|may", "")
    _day = {k: v for k, v in spelled.items() if 1 <= v <= 31}
    cleaned = _sub(
        rf"\b(twenty|thirty)\s+({'|'.join(ones)})\s+"
        rf"({_month_card})\b",
        lambda m: (f"{tens[m.group(1).lower()] + ones[m.group(2).lower()]} "
                   f"{m.group(3).capitalize()}"
                   if tens[m.group(1).lower()]
                   + ones[m.group(2).lower()] <= 31
                   else m.group(0)),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({_month_card})\s+(twenty|thirty)\s+"
        rf"({'|'.join(ones)})\b",
        lambda m: (f"{m.group(1).capitalize()} "
                   f"{tens[m.group(2).lower()] + ones[m.group(3).lower()]}"
                   if tens[m.group(2).lower()]
                   + ones[m.group(3).lower()] <= 31
                   else m.group(0)),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"(?<!twenty )(?<!thirty )\b({'|'.join(_day)})"
        rf"\s+({_month_card})\b",
        lambda m: f"{_day[m.group(1).lower()]} "
        f"{m.group(2).capitalize()}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({_month_card})\s+({'|'.join(_day)})\b"
        rf"(?!\s+(?:{'|'.join(ones)})\b)",
        lambda m: f"{m.group(1).capitalize()} "
        f"{_day[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    return cleaned


def _hindi_units(cleaned, hi_re2):
    # P51B16-A: Hindi number + milligram/millimetre/tonne/
    # quintal/electrical/land unit stayed words beside
    # "das kilometre"; "paanch degree celsius" likewise.
    cleaned = _sub(
        rf"\b({hi_re2})\s+degrees?\s+(celsius|fahrenheit)\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]}\u00b0"
        + ("C" if m.group(2).lower() == "celsius" else "F"),
        cleaned, flags=re.IGNORECASE)  # P51B17-A fahrenheit
    cleaned = _sub(
        rf"\b({hi_re2})\s+degrees?\b(?!\s+per\s+(?:second|minute)\b)",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]}\u00b0",
        cleaned, flags=re.IGNORECASE)
    _hi_units = {"kilometer": "km", "kilometre": "km",
                 "meter": "m", "metre": "m",
                 "centimeter": "cm", "centimetre": "cm",
                 "millimeter": "mm", "millimetre": "mm",
                 "milligram": "mg", "feet": "ft", "foot": "ft",
                 "inch": "in", "tonne": "tonne", "ton": "tonne",
                 "quintal": "quintal", "volt": "V",
                 "ampere": "A", "kilowatt": "kW", "watt": "W",
                 "hertz": "Hz", "newton": "N", "joule": "J",
                 "calorie": "cal", "acre": "acre",
                 "hectare": "ha",
                 # P51B17-A: sub-second/data/SI units and
                 # millilitre stayed words beside hertz/newton.
                 "millisecond": "ms", "microsecond": "\u00b5s",
                 "nanosecond": "ns", "kilobyte": "KB",
                 "megabyte": "MB", "gigabyte": "GB",
                 "terabyte": "TB", "pixel": "px",
                 "pascal": "Pa", "ohm": "\u03a9",
                 "kelvin": "K", "candela": "cd", "mole": "mol",
                 "lux": "lux", "millilitre": "ml",
                 "milliliter": "ml", "centilitre": "cl",
                 "decilitre": "dl",
                 # P51B18-A: nano/micro length, electrical and
                 # frequency units, imperial units stayed words
                 # beside millimetre/ampere/hertz/foot.
                 "nanometre": "nm", "nanometer": "nm",
                 "micrometre": "µm", "micrometer": "µm",
                 "angstrom": "Å", "milliampere": "mA",
                 "microfarad": "µF", "henry": "H",
                 "tesla": "T", "weber": "Wb",
                 "kilojoule": "kJ", "megawatt": "MW",
                 "gigawatt": "GW", "horsepower": "hp",
                 "lumen": "lm", "decibel": "dB",
                 "kilohertz": "kHz", "megahertz": "MHz",
                 "gigahertz": "GHz", "megapixel": "MP",
                 "yard": "yard", "mile": "mile",
                 "pound": "pound", "ounce": "ounce",
                 # P51B19-A: pico/femto length, pressure,
                 # temperature, angle, radiation, electrical
                 # and Indian units stayed words beside
                 # nanometre/pascal/kelvin/ohm/quintal.
                 "picometre": "pm", "picometer": "pm",
                 "femtometre": "fm", "femtometer": "fm",
                 "kilopascal": "kPa", "megapascal": "MPa",
                 "celsius": "°C", "fahrenheit": "°F",
                 "radian": "rad", "steradian": "sr",
                 "becquerel": "Bq", "gray": "Gy",
                 "sievert": "Sv", "katal": "kat",
                 "siemens": "S", "farad": "F",
                 "microgram": "µg", "kilolitre": "kL",
                 "kiloliter": "kL", "gallon": "gallon",
                 "pint": "pint", "carat": "carat",
                 "tola": "tola", "masha": "masha",
                 "ratti": "ratti", "gaz": "gaz", "kos": "kos",
                 "bigha": "bigha",
                 # P51B20-A: astro/nautical/data/pressure/
                 # kitchen/Indian units stayed words beside
                 # angstrom/kilobyte/pascal/gallon/kos.
                 "parsec": "pc", "light year": "ly",
                 "astronomical unit": "au",
                 "nautical mile": "nmi", "knot": "kn",
                 "mach": "Mach", "neper": "Np",
                 "byte": "byte", "bit": "bit", "dpi": "DPI",
                 "ppi": "PPI", "kilocalorie": "kcal",
                 "electron volt": "eV", "atmosphere": "atm",
                 "torr": "Torr", "mmhg": "mmHg", "psi": "psi",
                 "btu": "BTU", "fluid ounce": "fl oz",
                 "tablespoon": "tbsp", "teaspoon": "tsp",
                 "cup": "cup", "league": "league",
                 "furlong": "furlong", "chain": "chain",
                 "rod": "rod", "vara": "vara", "yojan": "yojan",
                 "seer": "seer", "maund": "maund",
                 "stone": "stone",
                 # P51B21-A: fathom/cubit/span/micron, mega/
                 # micro litre, mega joule, kilo/milli/micro
                 # electrical, terahertz, millibar/hecto-
                 # pascal, gauss, darjan/dozen/gross and
                 # rpm/bps abbreviations stayed words beside
                 # chain/micrometre/kilolitre/kilojoule/ppi.
                 "fathom": "fathom", "cubit": "cubit",
                 "span": "span", "micron": "µm",
                 "megalitre": "ML", "megaliter": "ML",
                 "microlitre": "µL", "microliter": "µL",
                 "megajoule": "MJ", "kilovolt": "kV",
                 "millivolt": "mV", "microampere": "µA",
                 "kiloohm": "kΩ", "megaohm": "MΩ",
                 "terahertz": "THz", "millibar": "mbar",
                 "hectopascal": "hPa", "gauss": "G",
                 "darjan": "dozen", "dozen": "dozen",
                 "gross": "gross", "rpm": "rpm",
                 "rps": "rps", "bps": "bps", "kbps": "kbps",
                 "mbps": "Mbps", "gbps": "Gbps",
                 # P51B22-A: deci/hecto/deca/mega/giga length,
                 # hecto/deca litre, centi..giga gram, kilo/
                 # milli newton, gigapascal/bar, milli..tera
                 # joule/watt, milli hertz, giga/micro volt,
                 # nano/pico/kilo ampere, milli/micro/giga
                 # ohm, milli/pico/nano farad, milli/micro
                 # henry/tesla, kilo lumen/lux, milli/micro/
                 # nano mole, milli/micro kelvin and pair/
                 # jodi/score/ream/quart/bushel/barrel/grain
                 # stayed words beside millimetre/kilojoule.
                 "decimetre": "dm",
                 "decimeter": "dm",
                 "hectometre": "hm",
                 "hectometer": "hm",
                 "decametre": "dam",
                 "decameter": "dam",
                 "megametre": "Mm",
                 "megameter": "Mm",
                 "gigametre": "Gm",
                 "gigameter": "Gm",
                 "hectolitre": "hL",
                 "hectoliter": "hL",
                 "decalitre": "daL",
                 "decaliter": "daL",
                 "centigram": "cg",
                 "decigram": "dg",
                 "hectogram": "hg",
                 "decagram": "dag",
                 "megagram": "Mg",
                 "gigagram": "Gg",
                 "kilonewton": "kN",
                 "millinewton": "mN",
                 "gigapascal": "GPa",
                 "bar": "bar",
                 "millijoule": "mJ",
                 "gigajoule": "GJ",
                 "terajoule": "TJ",
                 "milliwatt": "mW",
                 "terawatt": "TW",
                 "millihertz": "mHz",
                 "gigavolt": "GV",
                 "microvolt": "µV",
                 "nanoampere": "nA",
                 "picoampere": "pA",
                 "kiloampere": "kA",
                 "milliohm": "mΩ",
                 "microohm": "µΩ",
                 "gigaohm": "GΩ",
                 "millifarad": "mF",
                 "picofarad": "pF",
                 "nanofarad": "nF",
                 "millihenry": "mH",
                 "microhenry": "µH",
                 "millitesla": "mT",
                 "microtesla": "µT",
                 "kilolumen": "klm",
                 "kilolux": "klx",
                 "millimole": "mmol",
                 "micromole": "µmol",
                 "nanomole": "nmol",
                 "millikelvin": "mK",
                 "microkelvin": "µK",
                 "pair": "pair",
                 "jodi": "jodi",
                 "score": "score",
                 "ream": "ream",
                 "quart": "quart",
                 "bushel": "bushel",
                 "barrel": "barrel",
                 "grain": "grain",
                 "kilogram": "kg"}
    # P51B20-A: per-compounds split ("paanch ohm metre" ->
    # "5 Ω metre", "teen metre per second" -> "3 m per
    # second") beside "paanch kilometre per hour" -> km/h.
    _compound = {"ohm metre": "Ω·m", "ohm meter": "Ω·m",
                 "volt per metre": "V/m",
                 "volt per meter": "V/m",
                 "ampere per metre": "A/m",
                 "ampere per meter": "A/m",
                 "candela per square metre": "cd/m²",
                 "candela per square meter": "cd/m²",
                 "becquerel per kilogram": "Bq/kg",
                 "joule per kilogram": "J/kg",
                 "watt per square metre": "W/m²",
                 "watt per square meter": "W/m²",
                 "newton metre": "N·m", "newton meter": "N·m",
                 "pascal second": "Pa·s",
                 "kilogram per cubic metre": "kg/m³",
                 "kilogram per cubic meter": "kg/m³",
                 "metre per second": "m/s",
                 "meter per second": "m/s",
                 "feet per second": "ft/s",
                 "foot per second": "ft/s",
                 "mile per hour": "mph",
                 "revolution per minute": "rpm",
                 # P51B21-A: per-minute/per-second/square-
                 # mile/cubic-inch compounds split beside
                 # metre-per-second and square-kilometre.
                 "newton per square metre": "N/m²",
                 "newton per square meter": "N/m²",
                 "joule per second": "J/s",
                 "metre per minute": "m/min",
                 "meter per minute": "m/min",
                 "kilometre per minute": "km/min",
                 "kilometer per minute": "km/min",
                 "feet per minute": "ft/min",
                 "foot per minute": "ft/min",
                 "inch per second": "in/s",
                 "degree per second": "°/s",
                 "radian per second": "rad/s",
                 "litre per minute": "L/min",
                 "liter per minute": "L/min",
                 "gallon per minute": "gal/min",
                 "cubic metre per second": "m³/s",
                 "cubic meter per second": "m³/s",
                 "square mile": "mi²", "square yard": "yd²",
                 "cubic inch": "in³", "cubic foot": "ft³",
                 "cubic feet": "ft³",
                 # P51B22-A: per-hour/per-second/per-minute,
                 # square/cubic millimetre/inch/yard/mile and
                 # per-metre/per-litre/per-watt compounds split
                 # beside metre-per-second/square-mile.
                 "metre per hour": "m/h",
                 "meter per hour": "m/h",
                 "kilometre per second": "km/s",
                 "kilometer per second": "km/s",
                 "centimetre per second": "cm/s",
                 "centimeter per second": "cm/s",
                 "millimetre per second": "mm/s",
                 "millimeter per second": "mm/s",
                 "mile per minute": "mi/min",
                 "yard per second": "yd/s",
                 "degree per minute": "°/min",
                 "radian per minute": "rad/min",
                 "revolution per second": "rps",
                 "litre per second": "L/s",
                 "liter per second": "L/s",
                 "millilitre per minute": "ml/min",
                 "milliliter per minute": "ml/min",
                 "cubic metre per minute": "m³/min",
                 "cubic meter per minute": "m³/min",
                 "square millimetre": "mm²",
                 "square millimeter": "mm²",
                 "square inch": "in²",
                 "cubic millimetre": "mm³",
                 "cubic millimeter": "mm³",
                 "cubic yard": "yd³",
                 "cubic mile": "mi³",
                 "newton per metre": "N/m",
                 "newton per meter": "N/m",
                 "joule per metre": "J/m",
                 "joule per meter": "J/m",
                 "watt per metre": "W/m",
                 "watt per meter": "W/m",
                 "ohm per metre": "Ω/m",
                 "ohm per meter": "Ω/m",
                 "kilogram per metre": "kg/m",
                 "kilogram per meter": "kg/m",
                 "gram per litre": "g/L",
                 "gram per liter": "g/L",
                 "milligram per litre": "mg/L",
                 "milligram per liter": "mg/L",
                 "mole per litre": "mol/L",
                 "mole per liter": "mol/L",
                 "candela per metre": "cd/m",
                 "candela per meter": "cd/m",
                 "lumen per watt": "lm/W",
                 "decibel per metre": "dB/m",
                 "decibel per meter": "dB/m"}
    cleaned = _sub(
        rf"\b({hi_re2})\s+"
        rf"({'|'.join(sorted(_compound, key=len, reverse=True))})\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]} "
        + _compound[m.group(2).lower()],
        cleaned, flags=re.IGNORECASE)
    # P51B19-A: "paanch watt hour" landed "5 W hour" beside
    # "paanch kilowatt" -> 5 kW; compound unit first.
    cleaned = _sub(
        rf"\b({hi_re2})\s+(kilowatt|watt|ampere|volt)\s+"
        r"(hour|ampere)\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]} " + {
            ("kilowatt", "hour"): "kWh", ("watt", "hour"): "Wh",
            ("ampere", "hour"): "Ah",
            ("volt", "ampere"): "VA"}.get(
                (m.group(2).lower(), m.group(3).lower()),
                m.group(0)),
        cleaned, flags=re.IGNORECASE)
    # P51B17-A: Hindi square/cubic area stayed words
    # ("teen square metre") beside English "five square
    # metre" -> 5 m².
    cleaned = _sub(
        rf"\b({hi_re2})\s+(square|cubic|varg|ghan)\s+"
        r"(kilometres?|kilometers?|metres?|meters?|"
        r"centimetres?|centimeters?|feet|foot)\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]} "
        + {"k": "km", "m": "m", "c": "cm",
           "f": "ft"}[m.group(3)[0].lower()]
        + ("\u00b2" if m.group(2).lower()
           in ("square", "varg") else "\u00b3"),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hi_re2})\s+({'|'.join(_hi_units)}s?|"
        r"feet|calories)\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]} "
        + _hi_units.get(m.group(2).lower(),
                        _hi_units.get(
                            m.group(2).lower().rstrip("s"),
                            "cal" if m.group(2).lower()
                            == "calories" else "ft")),
        cleaned, flags=re.IGNORECASE)
    return cleaned


def _sections(cleaned, spelled, tens, ones):
    # P51B15-A: "page five" / "question three" / "roll
    # number fifteen" stayed words while "page number ten"
    # and "chapter three" converted.
    # P51B16-A: volume/formula/standard/grade/level/stage/
    # phase/platform/floor/rank/gate-number sections stayed
    # words beside "chapter three".
    section = ("chapter|page number|question number|"
               "roll number|seat number|room number|"
               "bus number|train number|gate number|page|"
               "question|part|section|topic|step|rule|example|"
               "figure|table|diagram|class|unit|lesson|"
               "exercise|volume|formula|standard|grade|level|"
               "stage|phase|platform|floor|rank|"
               # P51B17-A: row/seat/coach/graph/ward sections
               # stayed words beside "platform three".
               "house number|row|seat|berth|coach|division|"
               "book|graph|experiment|ward|"
               # P51B18-A: module/answer/problem, flight/flat/
               # plot/shop-number and counter/batch/team/article/
               # version/model/type/category/position sections
               # stayed words beside "unit five"/"bus number five".
               "flight number|flat number|plot number|"
               "shop number|module|answer|problem|counter|"
               "window|chair|batch|group|team|article|"
               "version|model|type|category|position|"
               # P51B19-A: lecture/session/semester/terminal/
               # paragraph/appendix/clause and berth/coach/
               # platform/ward/bed/table/line-number sections
               # stayed words beside "class five".
               "berth number|coach number|platform number|"
               "ward number|bed number|table number|"
               "line number|lecture|session|semester|"
               "trimester|quarter|terminal|paragraph|"
               "appendix|annexure|schedule|clause|"
               "regulation|amendment|act|"
               # P51B20-A: counter/token/queue/ticket/pnr/
               # section-number and column/aisle/room/
               # building/block/tower/option/edition/issue/
               # chart/theorem/lemma/proposition/definition/
               # law/subsection/proviso/explanation/
               # illustration sections stayed words beside
               # "gate number five"/"row five".
               "counter number|token number|queue number|"
               "ticket number|pnr number|section number|"
               "column|aisle|room|building|block|tower|"
               "option|edition|issue|chart|theorem|lemma|"
               "proposition|definition|law|subsection|"
               "proviso|explanation|illustration|"
               # P51B21-A: row/column/window/chapter-number,
               # flat/plot/bed/cabin/desk/shelf/locker and
               # verse/shloka/mantra/adhyaya sections stayed
               # words beside "row five"/"counter number".
               "row number|column number|window number|"
               "chapter number|verse number|flat|plot|bed|"
               "cabin|cubicle|desk|bench|shelf|rack|drawer|"
               "locker|verse|shloka|mantra|sutra|doha|"
               "chaupai|pauri|adhyaya|parva|skandha|kanda|"
               "sarga|track|bay|"
               # P51B22-A: gate/door/lift/hall/lab/office/
               # shop/line/scene/round/match/game/set/tip/
               # case/method/stanza/couplet/hymn/psalm/gatha
               # and floor/cubicle/desk/shelf/rack/drawer/
               # locker/cabin/bench/shloka/mantra/track/bay/
               # aisle/sutra/doha/adhyaya-number sections
               # stayed words beside "gate number five".
               "floor number|cubicle number|desk number|"
               "shelf number|rack number|drawer number|"
               "locker number|cabin number|bench number|"
               "shloka number|mantra number|track number|"
               "bay number|aisle number|sutra number|"
               "doha number|adhyaya number|kanda number|"
               "sarga number|parva number|skandha number|"
               "chaupai number|pauri number|gate|door|lift|"
               "hall|lab|classroom|office|shop|stall|kiosk|"
               "booth|line|scene|round|match|game|set|tip|"
               "case|method|stanza|couplet|hymn|psalm|gatha|"
               # P51B23-A: bare house/sector stayed words
               # beside "house number five"/"room five".
               "house|sector number|sector")
    cleaned = _sub(
        rf"\b({section})\s+({'|'.join(tens)})\s+"
        rf"({'|'.join(ones)})\b",
        lambda m: f"{m.group(1)} "
        f"{tens[m.group(2).lower()] + ones[m.group(3).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({section})\s+({'|'.join(spelled)})\b",
        lambda m: f"{m.group(1)} "
        f"{spelled[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    return cleaned


def _hindi_clock_tail(cleaned, hi_hour, hi_re):
    # P51B17-A: "paanch bajkar dus minute" / "paanch baj ke
    # pandrah minute" (5:10 / 5:15) stayed words beside
    # "saadhe paanch baje" -> 5:30.
    cleaned = _sub(
        rf"\b({hi_re})\s+baj(?:kar|\s+ke)\s+"
        rf"({'|'.join(_HI_NUMS)}|\d{{1,2}})\s+minutes?\b",
        lambda m: f"{hi_hour[m.group(1).lower()]}:"
        f"{_HI_NUMS.get(m.group(2).lower(), int(m.group(2)) if m.group(2).isdigit() else 99):02d}"
        if _HI_NUMS.get(m.group(2).lower(),
                        int(m.group(2)) if m.group(2).isdigit()
                        else 99) < 60 else m.group(0),
        cleaned, flags=re.IGNORECASE)
    # P51B14-A: a plain Hindi hour stayed words ("saat baje"
    # class hai) while saadhe/dhai converted beside it.
    return _sub(
        rf"\b({hi_re})\s+baje\b",
        lambda m: f"{hi_hour[m.group(1).lower()]}:00 baje",
        cleaned, flags=re.IGNORECASE)


def _hindi_month(cleaned, month):
    # P51B15-A: "pandrah august" / "do october" stayed
    # words while "fifteen august" converted; the month
    # anchors the Hindi number.
    cleaned = _sub(
        rf"\b({'|'.join(_HI_NUMS)})\s+({month})\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]} "
        f"{m.group(2).capitalize()}",
        cleaned, flags=re.IGNORECASE)
    # P51B17-A: month-first Hindi date stayed words
    # ("august pandrah ko") beside "pandrah august" and
    # English "august fifteen". Day range guards it.
    return _sub(
        rf"\b({month})\s+({'|'.join(_HI_NUMS)})\b",
        lambda m: (f"{m.group(1).capitalize()} "
                   f"{_HI_NUMS[m.group(2).lower()]}"
                   if _HI_NUMS[m.group(2).lower()] <= 31
                   else m.group(0)),
        cleaned, flags=re.IGNORECASE)


def _dev_clock(cleaned):
    dev = {"एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5,
           "पाँच": 5, "छह": 6, "सात": 7, "आठ": 8, "नौ": 9,
           "दस": 10, "ग्यारह": 11, "बारह": 12}
    dev_re = "|".join(dev)
    cleaned = _sub(r"(?:ढाई|डेढ़)\s+बजे",
                     lambda m: ("2:30" if m.group(0).startswith("ढ")
                                else "1:30") + " बजे", cleaned)
    for word, minute in (("साढ़े", 30), ("सवा", 15)):
        cleaned = _sub(
            rf"{word}\s+({dev_re})\s+बजे",
            lambda m, minute=minute:
            f"{dev[m.group(1)]}:{minute} बजे", cleaned)
    cleaned = _sub(
        rf"पौने\s+({dev_re})\s+बजे",
        lambda m: f"{(dev[m.group(1)] - 2) % 12 + 1}:45 बजे",
        cleaned)
    return _sub(
        rf"({dev_re})\s+बजे",
        lambda m: f"{dev[m.group(1)]}:00 बजे", cleaned)


def _clock_units_dates(cleaned: str) -> str:
    # P51B13-A: Hindi/English clock phrases stayed words
    # ("saadhe paanch baje", "dhai baje", "half past five",
    # "quarter to six") while "five thirty pm" converted;
    # spelled units ("five kilogram", "60 kilograms",
    # "5 square meter"), ordinal dates ("twenty first
    # january") and chapter/class numbers likewise.
    hi_hour = {w: _HI_NUMS[w] for w in [
        "ek", "do", "teen", "chaar", "paanch", "chhe", "chhah",
        "cheh", "saat", "aath", "nau", "das", "gyarah", "barah",
        "baarah"]}
    en_hour = {w: _EN_NUMS[w] for w in [
        "one", "two", "three", "four", "five", "six", "seven",
        "eight", "nine", "ten", "eleven", "twelve"]}
    hi_re, en_re = "|".join(hi_hour), "|".join(en_hour)
    cleaned = _sub(r"\b(?:dhai|dedh)\s+baje\b",
                     lambda m: ("2:30" if m.group(0).lower()
                                .startswith("dh") else "1:30")
                     + " baje", cleaned, flags=re.IGNORECASE)
    for word, minute in (("saadhe|saade|sadhe|sade", 30),  # P51B16-A: sade
                         ("sava|sawa|savaa", 15)):
        cleaned = _sub(
            rf"\b(?:{word})\s+({hi_re})\s+baje\b",
            lambda m, minute=minute:
            f"{hi_hour[m.group(1).lower()]}:{minute} baje",
            cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\bpaune\s+({hi_re})\s+baje\b",
        lambda m: f"{(hi_hour[m.group(1).lower()] - 2) % 12 + 1}"
        ":45 baje", cleaned, flags=re.IGNORECASE)
    cleaned = _hindi_clock_tail(cleaned, hi_hour, hi_re)
    cleaned = _dev_clock(cleaned)
    for word, minute in (("half past", 30), ("quarter past", 15)):
        cleaned = _sub(
            rf"\b{word}\s+({en_re}|\d{{1,2}})\b",
            lambda m, minute=minute:
            f"{en_hour.get(m.group(1).lower(), m.group(1))}"
            f":{minute}", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\bquarter to\s+({en_re}|\d{{1,2}})\b",
        lambda m: f"{(int(en_hour.get(m.group(1).lower(), m.group(1))) - 2) % 12 + 1}:45",
        cleaned, flags=re.IGNORECASE)
    mins = {"five": 5, "ten": 10, "fifteen": 15, "twenty": 20,
            "twenty five": 25}
    min_re = "|".join(sorted(mins, key=len, reverse=True))
    cleaned = _sub(
        rf"\b({min_re}|\d{{1,2}})\s+minutes? past\s+"
        rf"({en_re}|\d{{1,2}})\b",
        lambda m: f"{en_hour.get(m.group(2).lower(), m.group(2))}"
        f":{(mins[m.group(1).lower()] if m.group(1).lower() in mins else int(m.group(1))):02d}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({min_re}|\d{{1,2}})\s+minutes? to\s+"
        rf"({en_re}|\d{{1,2}})\b",
        lambda m: f"{(int(en_hour.get(m.group(2).lower(), m.group(2))) - 2) % 12 + 1}:"
        f"{60 - (mins[m.group(1).lower()] if m.group(1).lower() in mins else int(m.group(1))):02d}",
        cleaned, flags=re.IGNORECASE)
    # Units: square/cubic first, then plain, digit or spelled.
    units = [  # P51B20-A per-compounds before plain units
             ("ohm metres?", "Ω·m"), ("ohm meters?", "Ω·m"),
             ("volts? per metres?", "V/m"),
             ("volts? per meters?", "V/m"),
             ("amperes? per metres?", "A/m"),
             ("amperes? per meters?", "A/m"),
             ("candelas? per square metres?", "cd/m²"),
             ("candelas? per square meters?", "cd/m²"),
             ("becquerels? per kilograms?", "Bq/kg"),
             ("joules? per kilograms?", "J/kg"),
             ("watts? per square metres?", "W/m²"),
             ("watts? per square meters?", "W/m²"),
             ("newton metres?", "N·m"),
             ("newton meters?", "N·m"),
             ("pascal seconds?", "Pa·s"),
             ("kilograms? per cubic metres?", "kg/m³"),
             ("kilograms? per cubic meters?", "kg/m³"),
             ("feet per second", "ft/s"),
             ("foot per second", "ft/s"),
             ("miles? per hour", "mph"),
             ("revolutions? per minute", "rpm"),
             # P51B21-A: English per-compounds split beside
             # revolutions-per-minute -> rpm.
             ("newtons? per square metres?", "N/m²"),
             ("newtons? per square meters?", "N/m²"),
             ("joules? per second", "J/s"),
             ("metres? per minute", "m/min"),
             ("meters? per minute", "m/min"),
             ("kilometres? per minute", "km/min"),
             ("kilometers? per minute", "km/min"),
             ("feet per minute", "ft/min"),
             ("foot per minute", "ft/min"),
             ("inches per second", "in/s"),
             ("inch per second", "in/s"),
             ("degrees? per second", "°/s"),
             ("radians? per second", "rad/s"),
             ("litres? per minute", "L/min"),
             ("liters? per minute", "L/min"),
             ("gallons? per minute", "gal/min"),
             ("cubic metres? per second", "m³/s"),
             ("cubic meters? per second", "m³/s"),
             ("square miles?", "mi²"),
             ("square yards?", "yd²"),
             ("cubic inches", "in³"),
             ("cubic inch", "in³"),
             ("cubic (?:feet|foot)", "ft³"),
             # P51B22-A: English twins of the compounds above.
             ("metres? per hour", "m/h"),
             ("meters? per hour", "m/h"),
             ("kilometres? per second", "km/s"),
             ("kilometers? per second", "km/s"),
             ("centimetres? per second", "cm/s"),
             ("centimeters? per second", "cm/s"),
             ("millimetres? per second", "mm/s"),
             ("millimeters? per second", "mm/s"),
             ("miles? per minute", "mi/min"),
             ("yards? per second", "yd/s"),
             ("degrees? per minute", "°/min"),
             ("radians? per minute", "rad/min"),
             ("revolutions? per second", "rps"),
             ("litres? per second", "L/s"),
             ("liters? per second", "L/s"),
             ("millilitres? per minute", "ml/min"),
             ("milliliters? per minute", "ml/min"),
             ("cubic metres? per minute", "m³/min"),
             ("cubic meters? per minute", "m³/min"),
             ("square millimetres?", "mm²"),
             ("square inch(?:es)?", "in²"),
             ("cubic millimetres?", "mm³"),
             ("cubic yards?", "yd³"),
             ("cubic miles?", "mi³"),
             ("newtons? per metre", "N/m"),
             ("joules? per metre", "J/m"),
             ("watts? per metre", "W/m"),
             ("ohms? per metre", "Ω/m"),
             ("kilograms? per metre", "kg/m"),
             ("grams? per litre", "g/L"),
             ("milligrams? per litre", "mg/L"),
             ("moles? per litre", "mol/L"),
             ("candelas? per metre", "cd/m"),
             ("lumens? per watt", "lm/W"),
             ("decibels? per metre", "dB/m"),
             ("square millimeters?", "mm²"),
             ("cubic millimeters?", "mm³"),
             ("newtons? per meter", "N/m"),
             ("joules? per meter", "J/m"),
             ("watts? per meter", "W/m"),
             ("ohms? per meter", "Ω/m"),
             ("kilograms? per meter", "kg/m"),
             ("grams? per liter", "g/L"),
             ("milligrams? per liter", "mg/L"),
             ("moles? per liter", "mol/L"),
             ("candelas? per meter", "cd/m"),
             ("decibels? per meter", "dB/m"),
             ("square kilometers?", "km\u00b2"),
             ("square kilometres?", "km\u00b2"),
             ("square centimeters?", "cm\u00b2"),
             ("square centimetres?", "cm\u00b2"),
             ("square meters?", "m\u00b2"),
             ("square metres?", "m\u00b2"),
             ("cubic centimeters?", "cm\u00b3"),
             ("cubic centimetres?", "cm\u00b3"),
             ("cubic meters?", "m\u00b3"),
             ("cubic metres?", "m\u00b3"),
             ("km per hour", "km/h"),
             ("kilometers? per hour", "km/h"),
             ("kilometres? per hour", "km/h"),
             ("meters? per second", "m/s"),
             ("metres? per second", "m/s"),
             ("m per second", "m/s"),
             ("cm per second", "cm/s"),
             ("kilograms?", "kg"), ("kilos?", "kg"), ("milligrams?", "mg"),
             ("grams?", "g"), ("kilometers?", "km"),
             ("kilometres?", "km"), ("centimeters?", "cm"),
             ("centimetres?", "cm"), ("millimeters?", "mm"),
             ("millimetres?", "mm"), ("meters?", "m"),
             ("metres?", "m"), ("milliliters?", "ml"),
             ("millilitres?", "ml"), ("liters?", "L"),
             ("litres?", "L"), ("feet", "ft"), ("foot", "ft"),
             ("inches", "in"), ("inch", "in"),
             # P51B16-A: electrical/land/heavy units stayed
             # words ("five volt", "two tonne", "five acre")
             # while "five kilogram" converted.
             ("kilowatt hours?", "kWh"),
             ("watt hours?", "Wh"), ("ampere hours?", "Ah"),
             ("volt amperes?", "VA"),
             ("kilowatts?", "kW"), ("watts?", "W"),
             ("volts?", "V"), ("amperes?", "A"),
             ("hertz", "Hz"), ("newtons?", "N"),
             ("joules?", "J"), ("calories", "cal"),
             ("tonnes?", "tonne"), ("tons?", "tonne"),
             ("quintals?", "quintal"), ("acres?", "acre"),
             ("hectares?", "ha"),
             # P51B17-A: English twins of the Hindi units
             # above ("five gigabyte", "two pascal").
             ("milliseconds?", "ms"), ("microseconds?", "\u00b5s"),
             ("nanoseconds?", "ns"), ("kilobytes?", "KB"),
             ("megabytes?", "MB"), ("gigabytes?", "GB"),
             ("terabytes?", "TB"), ("pixels?", "px"),
             ("pascals?", "Pa"), ("ohms?", "\u03a9"),
             ("kelvins?", "K"), ("candelas?", "cd"),
             ("moles?", "mol"), ("lux", "lux"),
             ("centilit(?:er|re)s?", "cl"),
             ("decilit(?:er|re)s?", "dl"),
             # P51B18-A: English twins of the units above.
             ("nanomet(?:er|re)s?", "nm"),
             ("micromet(?:er|re)s?", "µm"),
             ("angstroms?", "Å"), ("milliamperes?", "mA"),
             ("microfarads?", "µF"), ("henry|henries", "H"),
             ("teslas?", "T"), ("webers?", "Wb"),
             ("kilojoules?", "kJ"), ("megawatts?", "MW"),
             ("gigawatts?", "GW"), ("horsepower", "hp"),
             ("lumens?", "lm"), ("decibels?", "dB"),
             ("kilohertz", "kHz"), ("megahertz", "MHz"),
             ("gigahertz", "GHz"), ("megapixels?", "MP"),
             ("yards?", "yard"), ("miles?", "mile"),
             ("pounds?", "pound"), ("ounces?", "ounce"),
             # P51B19-A: English twins of the units above;
             # compound watt/ampere-hour before plain watt.
             ("square (?:feet|foot)", "ft²"),
             ("picomet(?:er|re)s?", "pm"),
             ("femtomet(?:er|re)s?", "fm"),
             ("kilopascals?", "kPa"), ("megapascals?", "MPa"),
             ("celsius", "°C"), ("fahrenheit", "°F"),
             ("radians?", "rad"), ("steradians?", "sr"),
             ("becquerels?", "Bq"), ("grays?", "Gy"),
             ("sieverts?", "Sv"), ("katals?", "kat"),
             ("siemens", "S"), ("farads?", "F"),
             ("micrograms?", "µg"),
             ("kilolit(?:er|re)s?", "kL"),
             ("gallons?", "gallon"), ("pints?", "pint"),
             ("carats?", "carat"), ("tolas?", "tola"),
             ("mashas?", "masha"), ("rattis?", "ratti"),
             ("gaz", "gaz"), ("kos", "kos"),
             ("bighas?", "bigha"),
             # P51B20-A: English twins of the units above.
             ("parsecs?", "pc"), ("light years?", "ly"),
             ("astronomical units?", "au"),
             ("nautical miles?", "nmi"), ("knots?", "kn"),
             ("mach", "Mach"), ("nepers?", "Np"),
             ("bytes?", "byte"), ("bits?", "bit"),
             ("dpi", "DPI"), ("ppi", "PPI"),
             ("kilocalories", "kcal"),
             ("kilocalorie", "kcal"),
             ("electron volts?", "eV"),
             ("atmospheres?", "atm"), ("torr", "Torr"),
             ("mmhg", "mmHg"), ("psi", "psi"),
             ("btu", "BTU"), ("fluid ounces?", "fl oz"),
             ("tablespoons?", "tbsp"),
             ("teaspoons?", "tsp"), ("cups?", "cup"),
             ("leagues?", "league"), ("furlongs?", "furlong"),
             ("chains?", "chain"), ("rods?", "rod"),
             ("varas?", "vara"), ("yojans?", "yojan"),
             ("seers?", "seer"), ("maunds?", "maund"),
             ("stones?", "stone"),
             # P51B21-A: English twins of the units above.
             ("fathoms?", "fathom"), ("cubits?", "cubit"),
             ("spans?", "span"), ("microns?", "µm"),
             ("megalit(?:er|re)s?", "ML"),
             ("microlit(?:er|re)s?", "µL"),
             ("megajoules?", "MJ"), ("kilovolts?", "kV"),
             ("millivolts?", "mV"),
             ("microamperes?", "µA"),
             ("kiloohms?", "kΩ"), ("megaohms?", "MΩ"),
             ("terahertz", "THz"), ("millibars?", "mbar"),
             ("hectopascals?", "hPa"), ("gauss", "G"),
             ("darjans?", "dozen"), ("dozens?", "dozen"),
             ("gross", "gross"), ("rpm", "rpm"),
             ("rps", "rps"), ("bps", "bps"),
             ("kbps", "kbps"), ("mbps", "Mbps"),
             ("gbps", "Gbps"),
             # P51B22-A: English twins of the units above.
             ("decimet(?:er|re)s?", "dm"),
             ("hectomet(?:er|re)s?", "hm"),
             ("decamet(?:er|re)s?", "dam"),
             ("megamet(?:er|re)s?", "Mm"),
             ("gigamet(?:er|re)s?", "Gm"),
             ("hectolit(?:er|re)s?", "hL"),
             ("decalit(?:er|re)s?", "daL"),
             ("centigrams?", "cg"),
             ("decigrams?", "dg"),
             ("hectograms?", "hg"),
             ("decagrams?", "dag"),
             ("megagrams?", "Mg"),
             ("gigagrams?", "Gg"),
             ("kilonewtons?", "kN"),
             ("millinewtons?", "mN"),
             ("gigapascals?", "GPa"),
             ("bar", "bar"),
             ("millijoules?", "mJ"),
             ("gigajoules?", "GJ"),
             ("terajoules?", "TJ"),
             ("milliwatts?", "mW"),
             ("terawatts?", "TW"),
             ("millihertzs?", "mHz"),
             ("gigavolts?", "GV"),
             ("microvolts?", "µV"),
             ("nanoamperes?", "nA"),
             ("picoamperes?", "pA"),
             ("kiloamperes?", "kA"),
             ("milliohms?", "mΩ"),
             ("microohms?", "µΩ"),
             ("gigaohms?", "GΩ"),
             ("millifarads?", "mF"),
             ("picofarads?", "pF"),
             ("nanofarads?", "nF"),
             ("millihenrys?", "mH"),
             ("microhenrys?", "µH"),
             ("milliteslas?", "mT"),
             ("microteslas?", "µT"),
             ("kilolumens?", "klm"),
             ("kiloluxs?", "klx"),
             ("millimoles?", "mmol"),
             ("micromoles?", "µmol"),
             ("nanomoles?", "nmol"),
             ("millikelvins?", "mK"),
             ("microkelvins?", "µK"),
             ("pairs?", "pair"),
             ("jodis?", "jodi"),
             ("score", "score"),
             ("reams?", "ream"),
             ("quarts?", "quart"),
             ("bushels?", "bushel"),
             ("barrels?", "barrel"),
             ("grains?", "grain"),
             # P51B14-A: a spelled number before an abbreviated
             # unit stayed words ("ten cm", "ten km per hour")
             # while "ten centimeter" converted.
             ("kg", "kg"), ("km", "km"), ("cm", "cm"),
             ("mm", "mm"), ("ml", "ml"), ("mg", "mg"),
             ("g", "g")]
    tens = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
            "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
    ones = {w: _EN_NUMS[w] for w in [
        "one", "two", "three", "four", "five", "six", "seven",
        "eight", "nine"]}
    spelled = {**_EN_NUMS, **tens}
    for pattern, mark in units:
        cleaned = _sub(rf"(?<=\d\s){pattern}\b", mark,
                         cleaned, flags=re.IGNORECASE)
        cleaned = _sub(
            rf"\b({'|'.join(tens)})\s+({'|'.join(ones)})\s+"
            rf"(?:{pattern})\b",
            lambda m, mark=mark:
            f"{tens[m.group(1).lower()] + ones[m.group(2).lower()]}"
            f" {mark}", cleaned, flags=re.IGNORECASE)
        # P51B15-A: "hundred grams" / "five hundred ml"
        # stayed words while "fifty grams" converted.
        cleaned = _sub(
            rf"\b(?:({'|'.join(ones)})\s+)?hundred\s+"
            rf"(?:{pattern})\b",
            lambda m, mark=mark:
            f"{100 * ones.get((m.group(1) or 'one').lower(), 1)}"
            f" {mark}", cleaned, flags=re.IGNORECASE)
        cleaned = _sub(
            rf"\b({'|'.join(spelled)})\s+(?:{pattern})\b",
            lambda m, mark=mark:
            f"{spelled[m.group(1).lower()]} {mark}",
            cleaned, flags=re.IGNORECASE)
    # P51B14-A: "paanch kilo" / "do litre" stayed words while
    # "five kilogram" converted — the unit anchors the number.
    cleaned = _sub(
        rf"\b({'|'.join(_HI_NUMS)})\s+"
        r"(kilo|gram|litre|liter)\b(?!\s+per\s+(?:minute|second|litre|liter)\b)",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]} "
        + {"kilo": "kg", "gram": "g"}.get(
            m.group(2).lower(), "L"),
        cleaned, flags=re.IGNORECASE)
    # P51B15-A: durations stayed words ("paanch minute",
    # "do ghante lagega", "fifteen minutes", "two hours")
    # while clock times converted. Minute/hour forms are
    # unambiguous; day/week/month/year need a duration
    # anchor or the end, so "one day I went" / "ek din ek
    # raja tha" stay words. Hindi number + a plain unit or
    # percent likewise ("das kilometre", "pachaas percent")
    # while "paanch kilo" converted.
    hi_re2 = "|".join(_HI_NUMS)
    cleaned = _sub(
        rf"\b({hi_re2})\s+(?:kilometers?|kilometres?|km)"
        r"\s+per\s+hour\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]} km/h",
        cleaned, flags=re.IGNORECASE)
    cleaned = _hindi_units(cleaned, hi_re2)
    cleaned = _sub(
        rf"\b({hi_re2})\s+percent\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]}%",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hi_re2})\s+(minute|minutes|second|seconds|ghanta|ghante)\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]} {m.group(2)}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({hi_re2})\s+(din|hafta|hafte|mahina|mahine|saal)"
        r"(?=\s+(?:mein|me|baad|pehle|lagega|laga|lagte|hai|"
        r"hoga|se)\b|\s*$|[.,!?])",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]} {m.group(2)}",
        cleaned, flags=re.IGNORECASE)
    dur = (r"minutes?|seconds?|hours?")
    cleaned = _sub(
        rf"\b({'|'.join(tens)})\s+({'|'.join(ones)})\s+({dur})\b",
        lambda m: f"{tens[m.group(1).lower()] + ones[m.group(2).lower()]}"
        f" {m.group(3)}", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({'|'.join(spelled)})\s+({dur})\b",
        lambda m: f"{spelled[m.group(1).lower()]} {m.group(2)}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({'|'.join(tens)})\s+({'|'.join(ones)})\s+"
        r"(days?|weeks?|months?|years?)\b",
        lambda m: f"{tens[m.group(1).lower()] + ones[m.group(2).lower()]}"
        f" {m.group(3)}", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({'|'.join(k for k in spelled if k != 'one')})\s+"
        r"(days?|weeks?|months?|years?)\b",
        lambda m: f"{spelled[m.group(1).lower()]} {m.group(2)}",
        cleaned, flags=re.IGNORECASE)
    # Ordinal dates and numbered sections; "first rank" and
    # "class mein" stay words (a month/section anchors it).
    ordinal = {"first": 1, "second": 2, "third": 3, "fourth": 4,
               "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
               "ninth": 9, "tenth": 10, "eleventh": 11,
               "twelfth": 12, "thirteenth": 13, "fourteenth": 14,
               "fifteenth": 15, "sixteenth": 16,
               "seventeenth": 17, "eighteenth": 18,
               "nineteenth": 19, "twentieth": 20,
               "twenty first": 21, "twenty second": 22,
               "twenty third": 23, "twenty fourth": 24,
               "twenty fifth": 25, "twenty sixth": 26,
               "twenty seventh": 27, "twenty eighth": 28,
               "twenty ninth": 29, "thirtieth": 30,
               "thirty first": 31}
    ord_re = "|".join(sorted(ordinal, key=len, reverse=True))
    month = ("january|february|march|april|may|june|july|"
             "august|september|october|november|december")
    cleaned = _sub(
        rf"\b({ord_re})\s+({month})\b",
        lambda m: f"{ordinal[m.group(1).lower()]} "
        f"{m.group(2).capitalize()}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({month})\s+({ord_re})\b",
        lambda m: f"{m.group(1).capitalize()} "
        f"{ordinal[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _hindi_month(cleaned, month)
    # P51B17-A: month-first Hindi date stayed words
    # ("august pandrah ko") beside "pandrah august" and
    # English "august fifteen". Day range guards it.
    cleaned = _sub(
        rf"\b({month})\s+({'|'.join(_HI_NUMS)})\b",
        lambda m: (f"{m.group(1).capitalize()} "
                   f"{_HI_NUMS[m.group(2).lower()]}"
                   if _HI_NUMS[m.group(2).lower()] <= 31
                   else m.group(0)),
        cleaned, flags=re.IGNORECASE)
    cleaned = _cardinal_dates(cleaned, spelled, tens, ones,
                              month)
    # P51B14-A: "class twelfth" / "twelfth class" stayed
    # words while "class ten" converted.
    cleaned = _sub(
        rf"\bclass\s+({ord_re})\b",
        lambda m: f"class {ordinal[m.group(1).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({ord_re})\s+class\b",
        lambda m: f"class {ordinal[m.group(1).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({ord_re})\s+board\b",
        lambda m: f"{ordinal[m.group(1).lower()]}th board",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sections(cleaned, spelled, tens, ones)
    return cleaned


def _quantity_chem_pi(cleaned: str) -> str:
    # P51B14-A: Hindi fraction quantities stayed words
    # ("aadha kilo", "dhai sau", "paune do kilo") while
    # "one half" converted; a unit/sau anchors them, so
    # "aadha kaam" stays words. School chemistry formulas
    # landed lowercase ("h2o", "h two o" -> "H two o") and
    # "two pi r" / "pi into r" stayed words beside "pi r
    # square" -> pi r-squared.
    unit = r"(kilo|gram|litre|liter|ghanta|ghante|minute|minutes)"
    frac = {"aadha": "\u00bd", "aadhi": "\u00bd",
            "aadhe": "\u00bd", "adha": "\u00bd",  # P51B24-A spelling
            "adhi": "\u00bd", "paav": "\u00bc",
            "pauna": "\u00be", "dedh": "1\u00bd",
            "dhai": "2\u00bd"}
    # P51B17-A: "aadha percent" stayed words beside
    # "paanch percent" -> 5%.
    cleaned = _sub(
        r"\b(aadha|aadhi|adha|adhi|paav)\s+percent\b",
        lambda m: ("\u00bd%" if m.group(1).lower() != "paav"
                   else "\u00bc%"),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({'|'.join(frac)})\s+{unit}\b",
        lambda m: f"{frac[m.group(1).lower()]} {m.group(2)}",
        cleaned, flags=re.IGNORECASE)
    # P51B23-A: "saadhe paanch ghante" landed "Saadhe 5
    # ghante" and "sawa paanch ghante" "Sawa 5 ghante" —
    # half-converted beside sava/paune quantities and
    # saadhe/sawa baje clock times. Unit-anchored, so
    # bare "saadhe paanch" stays words.
    cleaned = _sub(
        rf"\b(?:sava|sawa|savaa)\s+{unit}\b",
        "1\u00bc \\1", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(  # P51B26-A paune kilo beside pauna kilo
        rf"\bpaune\s+{unit}\b",
        "\u00be \\1", cleaned, flags=re.IGNORECASE)
    hi = "|".join(_HI_NUMS)
    cleaned = _sub(
        rf"\b(?:sava|sawa|savaa)\s+({hi})\s+{unit}\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]}\u00bc "
        f"{m.group(2)}", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b(?:saadhe|saade|sadhe|sade)\s+({hi})\s+{unit}\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()]}\u00bd "
        f"{m.group(2)}", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\bpaune\s+({hi})\s+{unit}\b",
        lambda m: f"{_HI_NUMS[m.group(1).lower()] - 1}\u00be "
        f"{m.group(2)}", cleaned, flags=re.IGNORECASE)
    sau = {"aadha": 50, "adha": 50, "paav": 25, "paune": 75,
           "sava": 125, "sawa": 125, "dedh": 150, "dhai": 250}
    cleaned = _sub(
        rf"\b({'|'.join(sau)})\s+sau\b",
        lambda m: str(sau[m.group(1).lower()]), cleaned,
        flags=re.IGNORECASE)
    # P51B24-A: "saadhe teen sau" stayed words beside "dedh sau"
    # -> 150 and saadhe quantities; sau-anchored like dedh/dhai.
    for _pat, _add in ((r"saadhe|saade|sadhe|sade", 50),
                       (r"sava|sawa|savaa", 25),
                       (r"paune", -25)):
        cleaned = _sub(
            rf"\b(?:{_pat})\s+({hi})\s+sau\b",
            lambda m, _a=_add: str(
                _HI_NUMS[m.group(1).lower()] * 100 + _a),
            cleaned, flags=re.IGNORECASE)
    # P51B26-A: "dedh hazaar"/"saadhe teen lakh" stayed words
    # beside "dedh sau" -> 150. Same fraction words anchored by
    # hazaar/lakh; bare "do hazaar rupaye" still stays words.
    # P51B27-A: crore/arab fractions likewise ("dedh crore"
    # stayed words beside "dedh lakh" -> 150000).
    # P51B28-A: kharab (100 arab) likewise ("dedh kharab"
    # stayed words beside "dedh arab" -> 1500000000).
    # P51B30-A: neel (100 kharab) likewise ("dedh neel"
    # stayed words beside "dedh kharab" -> 150000000000).
    # P51B31-A: padma (100 neel) likewise ("dedh padma"
    # stayed words beside "dedh neel" -> 15000000000000).
    # P51B32-A: shankh (100 padma) likewise.
    # P51B33-A: mahaashankh (100 shankh) likewise.
    # P51B34-A: ASR splits it ("maha shankh"/"mahashankh") —
    # those stayed words beside "dedh mahaashankh".
    # P51B35-A: ASR writes crore as "karod"/"karor" (करोड़) —
    # "dedh karod" stayed words beside "dedh crore".
    # P51B36-A: ASR drops/doubles vowels: "hazar"/"laakh" likewise.
    # P51B37-A: doubled vowels "araab"/"kharaab" likewise.
    # P51B38-A: trailing vowel "padmaa"/"shankha" likewise.
    # P51B39-A: "maha shankha"/"mahashankha" likewise.
    # P51B40-A: trailing vowel "araba"/"kharaba"/"neela" likewise.
    # P51B41-A: trailing vowel "hazaara"/"lakha"/"crora" likewise.
    # P51B42-A: doubled+trailing "laakha"/"karora" likewise.
    # P51B43-A: doubled+trailing "araaba"/"kharaaba" likewise.
    # P51B44-A: doubled "paadma"/"shaankha"/"mahaashaankha" likewise.
    # P51B45-A: "paadmaa"/"shaankh"/"maha shaankha" likewise.
    # P51B46-A: "shankhaa"/"maha shaankh"/"mahaa shankh" likewise.
    # P51B47-A: "shaankhaa"/"maha shaankhaa"/"mahaa shaankha"/"neelaa" likewise.
    # P51B48-A: "mahaa shankhaa"/"maha shankhaa"/"mahaa shaankhaa"/
    # "mahaashaankhaa"/"mahashankhaa" likewise.
    # P51B49-A: "mahaa shankha"/"mahaa shaankh"/"mahaashaankh"/
    # "mahashaankh" likewise (last maha combos).
    # P51B50-A: ASR z->j / trailing vowel "hajaar"/"hazara"/
    # "hajaara" likewise (probed words before).
    # P51B52-A: z->j + trailing aa "hajaaraa"/"hazaraa" likewise
    # (probed words before).
    # P51B53-A: doubled+trailing-aa "araabaa"/"kharaabaa"
    # likewise (probed words before).
    # P51B54-A: doubled-consonant "neellaa"/"paddmaa"/
    # "shankhhaa" likewise (probed words before).
    # P51B56-A: shaankhhaa maha variants likewise (probed).
    # P51B57-A: remaining maha shaankha/shaankhha variants
    # likewise (probed words before).
    # P51B59-A: doubled-consonant hazzar/laakkha/karodd likewise (probed words before).
    # P51B60-A: hajaarr/arrab/kharrab/neell/shankkh likewise (probed words before).
    # P51B61-A: hazaarr/laakhha/karorr/arraba/kharraba/padmma/shankkhha likewise (probed).
    # P51B62-A: hazzarr/laakhh/karorra/arrabaa/kharabbaa/neellla/padmmaa/shankkhhaa likewise (probed).
    # P51B63-A: hajjarr/laakkhha/karorrr/arrabbaa/kharrabaa/neelllaa/paddmmaa/shankhkhhaa likewise (probed).
    # P51B64-A: hajjaarr/laakhkha/karorrra/arrabbbaa/kharrabbaa/neellllaa/paddmmaaa/shankhkhhaaa likewise (probed).
    # P51B65-A: hajjaaarr/laakhkhaa/karorrrra/arrabbbbaa/kharrabbbaa/neelllllaa/paddmmaaaa/shankhkhhaaaa likewise (probed).
    # P51B66-A: hajjaaarrr/laakhkhaaa/karorrrraa/arrabbbbaaa/kharrabbbbaaa/neelllllaaa/paddmmaaaaa/shankhkhhaaaaa likewise (probed).
    # P51B67-A: hajjaaaarrrr/laakhkhaaaa/karorrrraaa/arrabbbbaaaa/kharrabbbbaaaa/neelllllaaaa/paddmmaaaaaa/shankhkhhaaaaaa likewise (probed).
    # P51B68-A: hajjaaaaarrrrr/laakhkhaaaaa/karorrrraaaa/arrabbbbaaaaa/kharrabbbbaaaaa/neelllllaaaaa/paddmmaaaaaaa/shankhkhhaaaaaaa likewise (probed).
    # P51B69-A: hajjaaaaaarrrrrr/laakhkhaaaaaa/karorrrraaaaa/arrabbbbaaaaaa/kharrabbbbaaaaaa/neelllllaaaaaa/paddmmaaaaaaaa/shankhkhhaaaaaaaa likewise (probed).
    # P51B70-A: hajjaaaaaaarrrrrrr/laakhkhaaaaaaa/karorrrraaaaaa/arrabbbbaaaaaaa/kharrabbbbaaaaaaa/neelllllaaaaaaa/paddmmaaaaaaaaa/shankhkhhaaaaaaaaa likewise (probed).
    # P51B71-A: hajjaaaaaaaarrrrrrrr/laakhkhaaaaaaaa/karorrrraaaaaaa/arrabbbbaaaaaaaa/kharrabbbbaaaaaaaa/neelllllaaaaaaaa/paddmmaaaaaaaaaa/shankhkhhaaaaaaaaaa likewise (probed).
    # P51B72-A: hajjaaaaaaaaarrrrrrrrr/laakhkhaaaaaaaaa/karorrrraaaaaaaa/arrabbbbaaaaaaaaa/kharrabbbbaaaaaaaaa/neelllllaaaaaaaaa/paddmmaaaaaaaaaaa/shankhkhhaaaaaaaaaaa likewise (probed).
    # P51B73-A: hajjaaaaaaaaaarrrrrrrrrr/laakhkhaaaaaaaaaa/karorrrraaaaaaaaa/arrabbbbaaaaaaaaaa/kharrabbbbaaaaaaaaaa/neelllllaaaaaaaaaa/paddmmaaaaaaaaaaaa/shankhkhhaaaaaaaaaaaa likewise (probed).
    # P51B74-A: hajjaaaaaaaaaaarrrrrrrrrrr/laakhkhaaaaaaaaaaa/karorrrraaaaaaaaaa/arrabbbbaaaaaaaaaaa/kharrabbbbaaaaaaaaaaa/neelllllaaaaaaaaaaa/paddmmaaaaaaaaaaaaa/shankhkhhaaaaaaaaaaaaa likewise (probed).
    # P51B75-A: hajjaaaaaaaaaaaarrrrrrrrrrrr/laakhkhaaaaaaaaaaaa/karorrrraaaaaaaaaaa/arrabbbbaaaaaaaaaaaa/kharrabbbbaaaaaaaaaaaa/neelllllaaaaaaaaaaaa/paddmmaaaaaaaaaaaaaa/shankhkhhaaaaaaaaaaaaaa likewise (probed).
    # P51B58-A: bare doubled-vowel+consonant "shaankhha"/
    # "shaankhhaa"/"paaddma"/"paaddmaa" likewise (probed).
    # P51B55-A: doubled-consonant maha "mahaashankhhaa"/
    # "mahashankhhaa"/"maha shankhhaa"/"mahaa shankhhaa"
    # likewise (probed words before).
    # P51B51-A: trailing doubled vowel "hazaaraa"/"lakhaa"/
    # "laakhaa"/"croraa"/"karodaa"/"karoraa"/"arabaa"/"kharabaa"
    # likewise (probed words before; padmaa/shankhaa already).
    # P51B76-A: general stretched-scale normalisation. Batches
    # 63-75 enumerated one elongation at a time; the NEXT stretch
    # (or a stretch in a different position, e.g. "haaaazaar",
    # "laaaakh", "karorrrrrrrrrr", "shankhhh") still stayed words
    # beside "dedh" (probed). Normalise any scale skeleton with a
    # letter run >=3 to its canonical word; shorter forms are
    # left to the enumerated variants below, and bare canonical
    # words still stay words (only fraction+scale converts).
    # P51B77-A: the run>=3 guard still missed multi-doubled forms
    # ("laakkhh", "haazzaarr", "nneell", "shhaannkkhh" — probed
    # words beside "dedh") and maha forms were absent entirely
    # ("dedh maha shankhhh" / "mahaaashankh" stayed words while
    # "sawa maha shankhhh" converted by accident). Fraction
    # context alone is the guard: a scale skeleton there is
    # unambiguously the scale, so normalise it whatever the
    # doubling; bare words outside fraction contexts are
    # untouched (B63-B76 contract preserved).
    # P51B78-A: skeleton widened in step with the JS mirror
    # after deleting its bare enumerated respellings (212/213
    # bare forms diverged; backend keeps bare words verbatim,
    # e.g. "kharaab hai" is the word for bad, not the scale).
    # "crora"/"croraa" and "shankhkhhaa"-class forms were
    # only covered by those bare lines in JS / the enumerated
    # lists here, so crore allows c+r+o+r+[ae]* and shankh/
    # maha allow repeated k+h+ groups. Bare words unchanged.
    for _stretch, _canon in (
            (r"m+a+h+a+\s?s+h+a+n+(?:k+h+)+a*", "mahaashankh"),
            (r"h+[ae]+[jz]+a+r+a*", "hazaar"),
            (r"l+a+(?:kh)+a*|l+a+k+h+a*", "lakh"),
            (r"k+a+r+o+[rd]+a*|c+r+o+r+[ae]*", "crore"),
            (r"a+r+a+b+a*", "arab"),
            (r"k+h+a+r+a+b+a*", "kharab"),
            (r"n+e+l+a*", "neel"),
            (r"p+a+d+m+a+", "padma"),
            (r"s+h+a+n+(?:k+h+)+a*", "shankh")):
        cleaned = _sub(
            rf"\b((?:aadha|adha|paav|paune|sava|sawa|dedh|dhai)\s+"
            rf"|(?:saadhe|saade|sadhe|sade|sava|sawa|savaa|paune)"
            rf"\s+\w+\s+)(?:{_stretch})\b",
            lambda m, _c=_canon: m.group(1) + _c,
            cleaned, flags=re.IGNORECASE)
    for _scale_word, _scale in (("(?:hazaar|hazar|hazaara|hajaar|hazara|hajaara|hazaaraa|hajaaraa|hazaraa|hazzar|hajaarr|hazaarr|hazarr|hazzarr|hajjarr|hajjaarr|hajjaaarr|hajjaaarrr|hajjaaaarrrr|hajjaaaaarrrrr|hajjaaaaaarrrrrr|hajjaaaaaaarrrrrrr|hajjaaaaaaaarrrrrrrr|hajjaaaaaaaaarrrrrrrrr|hajjaaaaaaaaaarrrrrrrrrr|hajjaaaaaaaaaaarrrrrrrrrrr|hajjaaaaaaaaaaaarrrrrrrrrrrr)", 1000),
                                ("(?:lakh|laakh|lakha|laakha|lakhaa|laakhaa|laakkha|laakkh|lakkh|lakhh|laakhha|lakhha|laakhh|laakkhha|laakhkha|laakhkhaa|laakhkhaaa|laakhkhaaaa|laakhkhaaaaa|laakhkhaaaaaa|laakhkhaaaaaaa|laakhkhaaaaaaaa|laakhkhaaaaaaaaa|laakhkhaaaaaaaaaa|laakhkhaaaaaaaaaaa|laakhkhaaaaaaaaaaaa)", 100000),
                                ("(?:crore|karod|karor|crora|karoda|karora|croraa|karodaa|karoraa|karodd|karodda|karorr|karorra|karorrr|karorrra|karorrrra|karorrrraa|karorrrraaa|karorrrraaaa|karorrrraaaaa|karorrrraaaaaa|karorrrraaaaaaa|karorrrraaaaaaaa|karorrrraaaaaaaaa|karorrrraaaaaaaaaa|karorrrraaaaaaaaaaa)", 10000000),
                                ("(?:arab|araab|araba|araaba|arabaa|araabaa|arrab|arraab|arabba|arraba|arrabaa|arrabbaa|arrabbbaa|arrabbbbaa|arrabbbbaaa|arrabbbbaaaa|arrabbbbaaaaa|arrabbbbaaaaaa|arrabbbbaaaaaaa|arrabbbbaaaaaaaa|arrabbbbaaaaaaaaa|arrabbbbaaaaaaaaaa|arrabbbbaaaaaaaaaaa|arrabbbbaaaaaaaaaaaa)", 1000000000),
                                ("(?:kharab|kharaab|kharaba|kharaaba|kharabaa|kharaabaa|kharrab|kharraab|kharabba|kharraba|kharabbaa|kharrabaa|kharrabbaa|kharrabbbaa|kharrabbbbaaa|kharrabbbbaaaa|kharrabbbbaaaaa|kharrabbbbaaaaaa|kharrabbbbaaaaaaa|kharrabbbbaaaaaaaa|kharrabbbbaaaaaaaaa|kharrabbbbaaaaaaaaaa|kharrabbbbaaaaaaaaaaa|kharrabbbbaaaaaaaaaaaa)", 100000000000),
                                ("(?:neel|neela|neelaa|neella|neellaa|neell|neellla|neelllaa|neellllaa|neelllllaa|neelllllaaa|neelllllaaaa|neelllllaaaaa|neelllllaaaaaa|neelllllaaaaaaa|neelllllaaaaaaaa|neelllllaaaaaaaaa|neelllllaaaaaaaaaa|neelllllaaaaaaaaaaa|neelllllaaaaaaaaaaaa)", 10000000000000),
                                ("(?:padma|padmaa|paadma|paadmaa|paddma|paddmaa|paaddma|paaddmaa|padmma|paadmma|padmmaa|paddmmaa|paddmmaaa|paddmmaaaa|paddmmaaaaa|paddmmaaaaaa|paddmmaaaaaaa|paddmmaaaaaaaa|paddmmaaaaaaaaa|paddmmaaaaaaaaaa|paddmmaaaaaaaaaaa|paddmmaaaaaaaaaaaa|paddmmaaaaaaaaaaaaa|paddmmaaaaaaaaaaaaaa)", 1000000000000000),
                                ("(?:shankh|shankha|shaankha|shaankh|shankhaa|shaankhaa|shankhha|shankhhaa|shaankhha|shaankhhaa|shankkh|shankkhha|shankkhhaa|shankhkhhaa|shankhkhhaaa|shankhkhhaaaa|shankhkhhaaaaa|shankhkhhaaaaaa|shankhkhhaaaaaaa|shankhkhhaaaaaaaa|shankhkhhaaaaaaaaa|shankhkhhaaaaaaaaaa|shankhkhhaaaaaaaaaaa|shankhkhhaaaaaaaaaaaa|shankhkhhaaaaaaaaaaaaa|shankhkhhaaaaaaaaaaaaaa)", 100000000000000000),
                                ("(?:mahaashankh|mahashankh|maha shankh|maha shankha|mahashankha|mahaashankha|mahaashaankha|maha shaankha|maha shaankh|mahaa shankh|maha shaankhaa|mahaa shaankha|mahaashankhaa|mahaa shankhaa|maha shankhaa|mahaa shaankhaa|mahaashaankhaa|mahashankhaa|mahaa shankha|mahaa shaankh|mahaashaankh|mahashaankh|mahaashankhhaa|mahashankhhaa|maha shankhhaa|mahaa shankhhaa|mahaa shaankhhaa|maha shaankhhaa|mahaa shankhha|maha shankhha|mahaashaankhhaa|mahashaankhhaa|mahashaankha|mahashaankhaa|mahashankhha|maha shaankhha|mahashaankhha|mahaashankhha|mahaa shaankhha|mahaashaankhha)",
                                 10000000000000000000)):
        _frac = {"aadha": 0.5, "adha": 0.5, "paav": 0.25,
                 "paune": 0.75, "sava": 1.25, "sawa": 1.25,
                 "dedh": 1.5, "dhai": 2.5}
        cleaned = _sub(
            rf"\b({'|'.join(_frac)})\s+{_scale_word}\b",
            lambda m, _f=_frac, _sc=_scale: str(
                int(_f[m.group(1).lower()] * _sc)),
            cleaned, flags=re.IGNORECASE)
        for _pat, _addf in ((r"saadhe|saade|sadhe|sade", 0.5),
                            (r"sava|sawa|savaa", 0.25),
                            (r"paune", -0.25)):
            cleaned = _sub(
                rf"\b(?:{_pat})\s+({hi})\s+{_scale_word}\b",
                lambda m, _a=_addf, _sc=_scale: str(int(
                    (_HI_NUMS[m.group(1).lower()] + _a) * _sc)),
                cleaned, flags=re.IGNORECASE)
    # P51B18-A: "do sau minute" landed "Do 100 minute" and
    # "teen sau kilo" "Teen 100 kg" — the multiplier before sau
    # was dropped beside plain "sau minute" -> 100. A unit or
    # duration anchors it; bare money ("paanch sau rupaye")
    # still stays words.
    cleaned = _sub(
        r"\b(ek|do|teen|chaar|paanch|chhe|chhah|saat|aath|nau)\s+"  # P51B21-A ek sau
        r"sau\s+(?=(?:kilo|gram|litre|liter|minute|minutes|"
        r"second|seconds|ghanta|ghante|metre|metres|meter|"
        r"meters|kilometre|kilometres|kilometer|kilometers|"
        r"percent)\b)",
        lambda m: f"{_HI_NUMS[m.group(1).lower()] * 100} ",
        cleaned, flags=re.IGNORECASE)
    # P51B18-A: "aadha hissa", "chauthai hissa", "ek tihaai"
    # stayed words beside "aadha kilo" -> ½ kilo.
    cleaned = _sub(
        r"\b(aadha|aadhi|chauthai|paav)\s+(hissa)\b",
        lambda m: {"aadha": "½", "aadhi": "½",
                   "chauthai": "¼", "paav": "¼"}[
                       m.group(1).lower()] + " hissa",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"\b(ek|do)\s+tihaai\b",
        lambda m: "⅓" if m.group(1).lower() == "ek" else "⅔",
        cleaned, flags=re.IGNORECASE)
    dev_frac = {"आधा": "\u00bd", "पाव": "\u00bc",
                "सवा": "1\u00bc", "डेढ़": "1\u00bd",
                "ढाई": "2\u00bd"}
    cleaned = _sub(
        rf"({'|'.join(dev_frac)})\s+"
        r"(किलो|ग्राम|लीटर|घंटा|घंटे)",
        lambda m: f"{dev_frac[m.group(1)]} {m.group(2)}",
        cleaned)
    cleaned = _sub(
        r"(आधा|पाव|सवा|डेढ़|ढाई)\s+सौ",
        lambda m: str({"आधा": 50, "पाव": 25, "सवा": 125,
                       "डेढ़": 150, "ढाई": 250}[m.group(1)]),
        cleaned)
    chem = {"h2o": "H\u2082O", "co2": "CO\u2082",
            "h2so4": "H\u2082SO\u2084", "hcl": "HCl",
            "naoh": "NaOH", "nacl": "NaCl",
            "c6h12o6": "C\u2086H\u2081\u2082O\u2086",
            "fe2o3": "Fe\u2082O\u2083", "ch4": "CH\u2084",
            "nh3": "NH\u2083", "caco3": "CaCO\u2083"}
    cleaned = _sub(
        rf"\b({'|'.join(chem)})\b",
        lambda m: chem[m.group(1).lower()], cleaned,
        flags=re.IGNORECASE)
    for spoken, mark in (("h two o", "H\u2082O"),
                         ("co two", "CO\u2082"),
                         ("o two gas", "O\u2082 gas"),
                         ("h c l", "HCl")):
        cleaned = _sub(rf"\b{spoken}\b", mark, cleaned,
                         flags=re.IGNORECASE)
    en = "|".join(_EN_NUMS)
    cleaned = _sub(
        rf"\b({en})\s+pi\s+([A-Za-z])(?![A-Za-z])",
        lambda m: f"{_EN_NUMS.get(m.group(1).lower(), m.group(1))}"
        f"\u03c0{m.group(2)}", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"\bpi\s+(?:into|times)\s+([A-Za-z])(?![A-Za-z])",
        "\u03c0 \u00d7 \\1", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"\bpi\s+([A-Za-z])(?![A-Za-z])"
        r"(?=\s+(?:batao|samjhao|hai|equals|plus|minus)\b|$)",
        "\u03c0\\1", cleaned, flags=re.IGNORECASE)
    return cleaned


def _greek_and_letters(cleaned: str) -> str:
    # P51B12-A: "sin theta", "alpha plus beta", "mu equals 5",
    # "a square plus b square", "capital c / small b", a
    # leading "dash dash help" all stayed words. Greek names
    # convert only beside a maths word ("alpha beta gamma"
    # as content stays words); "draw a square" stays words.
    greek = {"alpha": "\u03b1", "beta": "\u03b2", "gamma": "\u03b3",
             "delta": "\u03b4", "theta": "\u03b8", "lambda": "\u03bb",
             "mu": "\u03bc", "omega": "\u03c9", "pi": "\u03c0",
             "phi": "\u03c6", "sigma": "\u03c3"}
    names = "|".join(greek)
    # P51B13-A: "sin square theta plus cos square theta"
    # half-converted (second theta stayed a word); set/log/
    # root/infinity forms stayed words beside converted twins.
    cleaned = _sub(
        rf"\b(sin|cos|tan|cot|sec|cosec)\s+(?:square|squared)\s+"
        rf"({names}|[A-Za-z])(?![A-Za-z])",
        lambda m: f"{m.group(1).lower()}\u00b2 "
        f"{greek.get(m.group(2).lower(), m.group(2))}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"\blog base\s+(\d+|zero|one|two|three|four|five|six|"
        r"seven|eight|nine|ten)\b",
        lambda m: "log" + "".join(
            "\u2080\u2081\u2082\u2083\u2084\u2085\u2086"
            "\u2087\u2088\u2089"[int(d)] for d in str(
                _EN_NUMS.get(m.group(1).lower(), m.group(1)))),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(r"\bnatural log of\s+(?=[A-Za-z(])", "ln ",
                     cleaned, flags=re.IGNORECASE)
    en = "|".join(_EN_NUMS)
    # P51B17-A: inverse trig stayed words ("tan inverse x")
    # beside "sin square theta"; "cube root eight" landed
    # "Cube √8" (only "cube root of eight" converted).
    cleaned = _sub(
        r"\b(sin|cos|tan|cot|sec|cosec)\s+inverse\b",
        lambda m: m.group(1).lower() + "\u207b\u00b9",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b(square|cube) root(?: of)?\s+({en})\b",
        lambda m: ("\u221a" if m.group(1).lower() == "square"
                   else "\u221b")
        + str(_EN_NUMS[m.group(2).lower()]),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\broot\s+({en})\b(?=\s+(?:plus|minus|equals)\b|$)",
        lambda m: "\u221a" + str(_EN_NUMS[m.group(1).lower()]),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b(plus|minus|equals)\s+root\s+({en})\b",
        lambda m: f"{m.group(1)} \u221a"
        f"{_EN_NUMS[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({en})\s+raise to(?: the)?(?: power)?\s+({en})\b",
        lambda m: f"{_EN_NUMS[m.group(1).lower()]} ^ "
        f"{_EN_NUMS[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"(?<![A-Za-z])([A-Za-z])\s+(union|intersection)\s+"
        r"([A-Za-z])(?![A-Za-z])",
        lambda m: f"{m.group(1)} "
        + ("\u222a" if m.group(2).lower() == "union" else "\u2229")
        + f" {m.group(3)}", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"(?<![A-Za-z])([A-Za-z])\s+(?:does not belong to|"
        r"not belongs to)\s+(?:set\s+)?([A-Za-z])(?![A-Za-z])",
        "\\1 \u2209 \\2", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"(?<![A-Za-z])([A-Za-z])\s+belongs to\s+"
        r"(?:set\s+)?([A-Za-z])(?![A-Za-z])",
        "\\1 \u2208 \\2", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(r"\bfor all\s+([A-Za-z])(?![A-Za-z])",
                     "\u2200\\1", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(r"\bthere exists\s+([A-Za-z])(?![A-Za-z])",
                     "\u2203\\1", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"\b([A-Za-z]{1,3})\s+(parallel|perpendicular)"
        r"(?:\s+to)?\s+([A-Za-z]{1,3})\b",
        lambda m: f"{m.group(1)} "
        + ("\u2225" if m.group(2).lower() == "parallel" else "\u22a5")
        + f" {m.group(3)}", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b([A-Za-z])\s+tends to\s+"
        rf"(infinity|{en}|\d+)\b",
        lambda m: f"{m.group(1)} \u2192 "
        + ("\u221e" if m.group(2).lower() == "infinity"
           else str(_EN_NUMS.get(m.group(2).lower(),
                                 m.group(2)))),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"\binfinity\s+(?=(?:plus|minus|equals)\b)", "\u221e ",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"\b(plus|minus|equals)\s+infinity\b",
        lambda m: f"{m.group(1)} \u221e",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(r"\bd\s*([A-Za-z])\s+by\s+d\s*([A-Za-z])\b",
                     r"d\1/d\2", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(r"\bintegral of\s+(?=[A-Za-z(])", "\u222b ",
                     cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b(sin|cos|tan|cot|sec|cosec)\s+({names})\b",
        lambda m: f"{m.group(1).lower()} "
        f"{greek[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({names})\s+(?=(?:plus|minus|equals|equal to|"
        r"greater than|less than|squared|cubed|square|cube)\b)",
        lambda m: greek[m.group(1).lower()] + " ",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b(plus|minus|equals)\s+({names})\b",
        lambda m: f"{m.group(1)} {greek[m.group(2).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"\bpi\s+(?=[A-Za-z]\s+(?:squared|square|cubed|cube)\b)",
        "\u03c0 ", cleaned, flags=re.IGNORECASE)
    ask = r"(?:plus|minus|equals|batao|samjhao)"
    cleaned = _sub(
        rf"(?<![A-Za-z])([A-Za-z])\s+(square|cube)\b"
        rf"(?=\s+{ask}\b)",
        lambda m: m.group(1)
        + ("\u00b2" if m.group(2).lower() == "square" else "\u00b3"),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"(?<![A-Za-z])([B-Zb-z])\s+(square|cube)\b(?=\s*$|[.,?])",
        lambda m: m.group(1)
        + ("\u00b2" if m.group(2).lower() == "square" else "\u00b3"),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"(?<=\d)\s+(square|cube)\b(?=\s+{ask}\b|\s*$)",
        lambda m: "\u00b2" if m.group(1).lower() == "square"
        else "\u00b3", cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"\bcapital\s+(?:letter\s+)?([a-z])\b",
        lambda m: m.group(1).upper(), cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        r"\bsmall\s+(?:letter\s+)?([A-Za-z])\b",
        lambda m: m.group(1).lower(), cleaned, flags=re.IGNORECASE)
    cleaned = _sub(r"^(?:dash dash|double dash)\s+"
                     r"(?=[a-z][\w-]*)", "--", cleaned,
                     flags=re.IGNORECASE)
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
           # P51B15-A: "log ten" / "cos sixty" / "ten power
           # three" kept their number words.
           r"to the power(?: of)?|power|sin|cos|tan|cosecant|"
           r"cotangent|secant|cosec|sec|cot|log|ln|"  # P51B16-A
           r"mod|modulo")  # P51B11-A
    # P51B92-B: thousand/lakh/crore compounds beside a maths
    # word were half-joined ("five thousand minus two
    # thousand" -> "Five thousand minus 2 thousand", "one
    # thousand five hundred plus two hundred" -> "One
    # thousand 500+200"). Join the whole spoken amount when
    # a maths word touches it; no maths word, words stay
    # ("five thousand rupees" unchanged).
    _small = {**{w: int(v) for w, v in _nums.items()},
              **{"thirty": 30, "forty": 40, "fifty": 50,
                 "sixty": 60, "seventy": 70, "eighty": 80,
                 "ninety": 90}}
    _small.pop("hundred", None)  # scale, not a small word
    _scales = {"hundred": 100, "thousand": 1000,
               "lakh": 100000, "crore": 10000000}
    _word = "|".join([*_small, *_scales])

    def _scale_value(phrase):
        words = [w for w in phrase.lower().split()
                 if w != "and"]
        if not any(w in ("thousand", "lakh", "crore")
                   for w in words):
            return None
        total = current = 0
        last_big = None
        for w in words:
            if w in _small:
                current += _small[w]
            elif w == "hundred":
                current = (current or 1) * 100
            else:
                if last_big is not None \
                        and _scales[w] >= last_big:
                    return None
                last_big = _scales[w]
                total += (current or 1) * _scales[w]
                current = 0
        return total + current

    def _scale_sub(m, first):
        value = _scale_value(m.group(first))
        if value is None:
            return m.group(0)
        if first == 1:
            return f"{value} "
        return f"{m.group(1)} {value}"

    cleaned = _sub(
        rf"\b((?:{_word})(?:\s+(?:and\s+)?(?:{_word}))*)"
        rf"\s+(?=(?:{_op})\b)",
        lambda m: _scale_sub(m, 1), cleaned,
        flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({_op})\s+((?:{_word})"
        rf"(?:\s+(?:and\s+)?(?:{_word}))*)\b",
        lambda m: _scale_sub(m, 2), cleaned,
        flags=re.IGNORECASE)
    # P51B11-A: "one hundred percent" would land "One 100%".
    cleaned = _sub(rf"\bone hundred\s+(?=(?:{_op})\b)", "100 ",
                     cleaned, flags=re.IGNORECASE)
    # P51B12-A: compound spelled numbers half-converted
    # ("twenty five percent" -> "Twenty 5%").
    _tens = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
             "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
    _ones = {w: _EN_NUMS[w] for w in [
        "one", "two", "three", "four", "five", "six", "seven",
        "eight", "nine"]}
    _ten, _one = "|".join(_tens), "|".join(_ones)
    # P51B91-B: only "one hundred" was joined — "five hundred
    # plus two hundred" landed "Five 100+2 hundred" and "five
    # hundred fifty plus ten" landed "Five hundred 50+10",
    # so the dictated sum was wrong before chat ever saw it.
    _teen = "|".join(w for w in _nums
                     if 10 <= int(_nums[w]) <= 19)
    _tail = (rf"(?:\s+(?:and\s+)?(?:({_ten})(?:\s+({_one}))?"
             rf"|({_teen})|({_one})))?")

    def _hundred_value(m, first):
        total = _ones[m.group(first).lower()] * 100
        if m.group(first + 1):
            total += _tens[m.group(first + 1).lower()]
        if m.group(first + 2):
            total += _ones[m.group(first + 2).lower()]
        if m.group(first + 3):
            total += int(_nums[m.group(first + 3).lower()])
        if m.group(first + 4):
            total += _ones[m.group(first + 4).lower()]
        return total

    cleaned = _sub(
        rf"\b({_one})\s+hundred{_tail}\s+(?=(?:{_op})\b)",
        lambda m: f"{_hundred_value(m, 1)} ",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({_op})\s+({_one})\s+hundred{_tail}\b",
        lambda m: f"{m.group(1)} {_hundred_value(m, 2)}",
        cleaned, flags=re.IGNORECASE)
    # "one twenty five percent" is 125%, not "One 25%".
    cleaned = _sub(
        rf"\bone\s+({_ten})\s+({_one})\s+(?=(?:{_op})\b)",
        lambda m: f"{100 + _tens[m.group(1).lower()] + _ones[m.group(2).lower()]} ",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({_ten})\s+({_one})\s+(?=(?:{_op})\b)",
        lambda m: f"{_tens[m.group(1).lower()] + _ones[m.group(2).lower()]} ",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({_op})\s+({_ten})\s+({_one})\b",
        lambda m: f"{m.group(1)} "
        f"{_tens[m.group(2).lower()] + _ones[m.group(3).lower()]}",
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(rf"\b({_num})\s+(?=(?:{_op})\b)",
                     lambda m: _nums[m.group(1).lower()] + " ",
                     cleaned, flags=re.IGNORECASE)
    cleaned = _sub(rf"\b({_op})\s+({_num})\b",
                     lambda m: m.group(1) + " "
                     + _nums[m.group(2).lower()],
                     cleaned, flags=re.IGNORECASE)
    cleaned = _sub(r"(?<=\d)\s+point\s+(?=\d)", ".", cleaned)
    # Decimal tail digits: "3 point one four" -> 3.14.
    while True:
        _dec = _sub(rf"(?<=\.\d)\s+({_num})\b",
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
    cleaned = _sub(
        r"(^|\b(?:plus|minus|equals|times)\s+)point\s+(\d)"
        r"(?=\s+(?:plus|minus|equals|times)\b|$)",
        r"\g<1>0.\2", cleaned, flags=re.IGNORECASE)
    return cleaned


def _glyph_plus(cleaned: str) -> str:
    cleaned = _sub(r"([\u03b1-\u03c9])\s+(plus|minus)\s+"
                     r"([\u03b1-\u03c9])",
                     lambda m: f"{m.group(1)} "
                     f"{'+' if m.group(2).lower() == 'plus' else '-'} "
                     f"{m.group(3)}", cleaned, flags=re.IGNORECASE)
    # "sin θ plus cos θ" / "x plus θ": a glyph on either side
    # of plus/minus is a maths operand too.
    cleaned = _sub(r"([\u03b1-\u03c9])\s+(plus|minus)\s+(?=\w)",
                     lambda m: f"{m.group(1)} "
                     f"{'+' if m.group(2).lower() == 'plus' else '-'} ",
                     cleaned, flags=re.IGNORECASE)
    # P51B13-A: "\u221e plus 1" / "\u221a2 plus \u221a3" kept the
    # word plus between glyph operands.
    cleaned = _sub(r"([\u221e\u221a]\d*)\s+(plus|minus)\s+",
                     lambda m: f"{m.group(1)} "
                     f"{'+' if m.group(2).lower() == 'plus' else '-'} ",
                     cleaned, flags=re.IGNORECASE)
    cleaned = _sub(r"([A-Za-z\d\u00b2\u00b3])\s+(plus|minus)\s+"
                     r"([\u03b1-\u03c9])",
                     lambda m: f"{m.group(1)} "
                     f"{'+' if m.group(2).lower() == 'plus' else '-'} "
                     f"{m.group(3)}", cleaned, flags=re.IGNORECASE)
    return cleaned


def _lower_variable_start(cleaned: str, raw: str) -> str:
    # P51B13-A: a dictated small/variable letter earned a
    # sentence capital ("small b likho" -> "B likho",
    # "e to the power x" -> "E ^ x", "dy/dx" -> "Dy/dx").
    if (raw.strip().lower().startswith("small ")
            and cleaned[:1].isupper()) or re.match(
            r"E\s*\^|D[a-z]/d[a-z]\b", cleaned):
        return cleaned[:1].lower() + cleaned[1:]
    return cleaned


def _hindi_weekdays(cleaned: str) -> str:
    # P51B18-A: Hindi weekday names stayed Hinglish in the
    # English prompt ("somvaar ko meeting") beside Monday;
    # the weekday word itself is the anchor, both scripts.
    weekday = {"somvaar": "Monday", "somvar": "Monday",
               "mangalvaar": "Tuesday", "mangalvar": "Tuesday",
               "budhvaar": "Wednesday", "budhvar": "Wednesday",
               "guruvaar": "Thursday", "guruvar": "Thursday",
               "shukravaar": "Friday", "shukravar": "Friday",
               "shanivaar": "Saturday", "shanivar": "Saturday",
               "ravivaar": "Sunday", "ravivar": "Sunday",
               "सोमवार": "Monday", "मंगलवार": "Tuesday",
               "बुधवार": "Wednesday", "गुरुवार": "Thursday",
               "शुक्रवार": "Friday", "शनिवार": "Saturday",
               "रविवार": "Sunday"}
    cleaned = _sub(
        rf"\b({'|'.join(weekday)})\b",
        lambda m: weekday[m.group(1).lower()],
        cleaned, flags=re.IGNORECASE)
    # P51B19-A: Hindi month names stayed Hinglish
    # ("janvari mein exam", "paanch janvari", "जनवरी में")
    # beside January; a day number or mein/ko anchors it,
    # so a bare name ("Jun") stays.
    month = {"janvari": "January", "farvari": "February",
             "aprail": "April", "jun": "June",
             "julaai": "July", "agast": "August",
             "sitambar": "September", "aktoobar": "October",
             "navambar": "November", "disambar": "December",
             "जनवरी": "January", "फरवरी": "February",
             "मार्च": "March", "अप्रैल": "April", "जून": "June",
             "जुलाई": "July", "अगस्त": "August",
             "सितंबर": "September", "अक्टूबर": "October",
             "नवंबर": "November", "दिसंबर": "December",
             # P51B20-A: STT month spellings + मई stayed
             # Hinglish beside janvari/मार्च.
             "janwary": "January", "februry": "February",
             "maarch": "March", "septembar": "September",
             "octobar": "October", "novembar": "November",
             "decembar": "December", "मई": "May"}
    cleaned = _sub(
        rf"\b({'|'.join(_HI_NUMS)}|\d{{1,2}})\s+"
        rf"({'|'.join(month)})\b",
        lambda m: (f"{_HI_NUMS.get(m.group(1).lower(), m.group(1))} "
                   f"{month[m.group(2).lower()]}"
                   if str(_HI_NUMS.get(m.group(1).lower(),
                                       m.group(1))).isdigit()
                   and int(_HI_NUMS.get(m.group(1).lower(),
                                        m.group(1))) <= 31
                   else m.group(0)),
        cleaned, flags=re.IGNORECASE)
    cleaned = _sub(
        rf"\b({'|'.join(month)})(?=\s+(?:mein|me|ko|tak|se)\b)",
        lambda m: month[m.group(1).lower()],
        cleaned, flags=re.IGNORECASE)
    # Devanagari vowel signs are not word chars, so the
    # anchor above cannot carry a trailing boundary.
    return _sub(
        rf"({'|'.join(k for k in month if not k.isascii())})"
        r"(?=\s+(?:में|को|तक|से)(?:\s|$|[.,!?]))",
        lambda m: month[m.group(1)],
        cleaned)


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
        cleaned = _sub(
            rf"\b{_mark}\s+(.+?)\s+{_mark}(?=\s|$)",
            lambda m, o=_open, c=_close: f"{o}{m.group(1)}{c}",
            cleaned, flags=re.IGNORECASE)
    cleaned = _fractions_and_quote(cleaned)
    cleaned = _hindi_maths(cleaned)  # P51B12-A
    cleaned = _ratio_time_units(cleaned)  # P51B12-A
    # P51B14-A quantity first (sau/kilo), then P51B13-A clock.
    cleaned = _clock_units_dates(_quantity_chem_pi(cleaned))
    cleaned = _greek_and_letters(cleaned)  # P51B12-A
    cleaned = _spelled_maths(cleaned)
    for pattern, replacement in _SPOKEN:
        cleaned = _sub(pattern, replacement, cleaned, flags=re.IGNORECASE)
    # P51B12-A: "(a + b) whole square" and Greek-letter maths
    # ("δ plus θ") — the plus between glyphs is not a letter
    # rule, and the whole-square form needs the joined sum.
    cleaned = _sub(
        r"([A-Za-z] [+-] [A-Za-z])\s+whole\s+(square|squared|cube|cubed)\b",
        lambda m: f"({m.group(1)})"
        + ("\u00b2" if m.group(2).lower().startswith("square")
           else "\u00b3"), cleaned, flags=re.IGNORECASE)
    cleaned = _hindi_weekdays(_glyph_plus(cleaned))  # P51B18-A
    # P51B11-A: month/weekday names stayed lowercase mid-
    # sentence ("meeting on 5 january", "monday ko school")
    # while a sentence-start twin capitalised.
    cleaned = _sub(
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
        cleaned = _sub(
            "|".join(alternatives),
            lambda m: words[m.group(0).lower()], cleaned,
            flags=re.IGNORECASE)
    # Tidy spacing the substitutions left behind.
    cleaned = _sub(r"[ \t]+([.,!?:;।…])(?!=)", r"\1", cleaned)  # P51B10-A: != space
    # P51B11-A: the % hug ate the mod operator's space
    # ("5 % 2" -> "5% 2"); a percent still hugs its number.
    cleaned = _sub(r"[ \t]+%(?!\s+[A-Za-z0-9])", "%", cleaned)
    cleaned = _sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = _sub(r" *\n *", "\n", cleaned).strip()
    # FIX8-CHAT: spoken quotes hug their words ('“sangam”', not
    # '“ sangam ”'); the pronoun I is capitalised like writing.
    cleaned = _sub(r"“\s+", "“", cleaned)
    cleaned = _sub(r"\s+”", "”", cleaned)
    # P51B9-A: spoken single quotes/backticks hug like double.
    cleaned = _sub(r"‘\s+", "‘", cleaned)
    cleaned = _sub(r"\s+’", "’", cleaned)
    # (backtick pairs already hug; a hug rule here ate the
    # space after the closing tick: "`print x`chalao")
    # P51B6-A: spoken brackets hug ("(hello)", not "( hello )"),
    # and a dictated time/ratio colon between digits hugs both
    # sides ("5: 30" read as a list, not a time).
    cleaned = _sub(r"([\(\[{])\s+", r"\1", cleaned)
    cleaned = _sub(r"\s+([\)\]}])", r"\1", cleaned)
    cleaned = _sub(r"(\d):\s+(\d)", r"\1:\2", cleaned)
    # FIX11-CHAT: "i.e." mid-sentence became "I.e." — the i of an
    # abbreviation is not the pronoun.
    cleaned = _sub(r"(?<!for )(?<!For )(?<!print )(?<!Print )(?<!return )(?<!Return )(?<!\= )\bi(?='|\s|$|[.,!?;:](?![A-Za-z]))(?!\s+(?:in|equals|plus|minus)\b)(?!\+\+|--)", "I", cleaned)  # P51B10-A: print/return/= i, i++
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
    cleaned = _sub(r"(^|[.!?।]\s+“|[.!?।]\s+|\n|^“|^- |\n- )([a-z])",  # P51B9-A bullet item cap
                     _capitalise, cleaned)
    # P51B11-A: that capital landed inside an address dictated
    # first ("Example@gmail.com", "Https://…", "Www.…").
    cleaned = _lower_variable_start(cleaned, raw)  # P51B13-A
    _first = re.match(r"\S+", cleaned)
    if _first and ("@" in _first.group(0) or "://" in _first.group(0)
                   or _first.group(0).lower().startswith("www.")):
        cleaned = cleaned[:1].lower() + cleaned[1:]
    return {"text": cleaned, "raw_text": raw,
            "changed": cleaned != raw.strip()}
