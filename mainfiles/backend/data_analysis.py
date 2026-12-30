"""data_analysis.py — deterministic, sandboxed data-analysis engine.

Ninth batch of the 298-partials programme (SG-0701–SG-0710): the
data-analysis workspace. This module is the pure engine — no FastAPI,
no database, no I/O — so unit tests can exercise it directly.

Sandboxing decision (D-DA2, recorded in RESUME.md before implementing):
there is NO arbitrary Python execution here. Two execution paths exist,
both sandboxed by construction:

* declarative ops from a fixed whitelist (``trim``, ``dedup``,
  ``drop_empty``, ``fill_missing``, ``normalize_numbers``, ``derive``),
  executed by pure-stdlib code with no I/O; and
* a sandboxed expression evaluator: a strict subset of Python
  expressions parsed with :mod:`ast`. Only literals, column names,
  arithmetic / comparison / boolean / conditional expressions and calls
  to ``abs`` / ``min`` / ``max`` / ``round`` are allowed. Attribute
  access, subscripting, imports, lambdas, comprehensions, assignment
  and dunder names are all rejected, the AST node count is capped, and
  evaluation runs with no builtins, no globals and no I/O.

Full arbitrary Python (imports, subprocess, file/network I/O) is out of
scope: no Docker exists in this environment, so the existing
``run_isolated_command`` fallback would run user code as a host
subprocess, which is not a sandbox. That boundary is recorded in the
SG-0701 decision text; see also SG-0648/SG-0658 (containment
verification blocked on the same grounds).

Caps: CSV at most 1 MB / 10,000 rows / 50 columns. Every run is
deterministic — no timestamps, no randomness — so a rerun of the same
spec over the same dataset bytes produces the identical result hash.
"""
from __future__ import annotations

import ast
import csv
import hashlib
import io
import json
import math
import re
import statistics
from datetime import datetime
from dataclasses import dataclass, field
from .tools.charts import MAX_CHART_ROWS  # single home: tools/charts.py (SG-0591, D-CQ-5)

MAX_CSV_BYTES = 1_000_000
MAX_ROWS = 10_000
MAX_COLUMNS = 50
PREVIEW_ROWS = 5
CONFIRM_ROW_THRESHOLD = 5_000
CONFIRM_CELL_THRESHOLD = 25_000
MAX_EXPR_NODES = 200
MAX_CHART_VALUE = 1e12

CLEAN_OPS = ("trim", "dedup", "drop_empty", "fill_missing", "normalize_numbers")
STAT_OPS = ("mean", "median", "min", "max", "sum", "count")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# P51B2-A: Indian spreadsheets write 01/12/2026 (day first),
# 01-12-2026 and 1 Dec 2026 — only ISO dates charted as a line,
# the rest read as categories. Day-first is this user's locale;
# a value that cannot be day-first (12/31/2026) is not guessed.
_DATE_FORMATS = ("%Y-%m-%d",
                 # P51B16-B: "2026/08/15" charted as categories
                 # while the sheet read it.
                 "%Y/%m/%d",
                 "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
                 "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y",
                 # P51B10-B: "15-Aug-2026" (the bank/Excel export
                 # form) charted as categories, not dates.
                 "%d-%b-%Y", "%d-%B-%Y",
                 # P51B17-B: "15/Aug/2026" charted as
                 # categories while "15-Aug-2026" made a
                 # date line.
                 "%d/%b/%Y", "%d/%B/%Y",
                 # P51B18-B: month-first dash / ISO dot
                 # ("Aug-15-2026", "2026.08.15") charted as
                 # categories while day-first twins were dates.
                 "%b-%d-%Y", "%B-%d-%Y", "%Y.%m.%d")
# P51B10-B: a Hindi date column ("15 अगस्त 2026") likewise.
_HINDI_MONTH_NUMBERS = {
    "जनवरी": 1, "फ़रवरी": 2, "फरवरी": 2, "मार्च": 3,
    "अप्रैल": 4, "मई": 5, "जून": 6, "जुलाई": 7, "अगस्त": 8,
    "सितंबर": 9, "सितम्बर": 9, "अक्टूबर": 10, "अक्तूबर": 10,
    "नवंबर": 11, "नवम्बर": 11, "दिसंबर": 12, "दिसम्बर": 12,
    # P51B13-B: Hinglish month spellings ("15 janvari 2026",
    # "15 sitambar 2026") charted as categories in file order
    # while the Devanagari and English twins made a date line.
    "janvari": 1, "farvari": 2, "maarch": 3, "aprail": 4,
    "mai": 5, "julai": 7, "agast": 8, "sitambar": 9,
    "sitamber": 9, "aktubar": 10, "navambar": 11,
    "disambar": 12}
# P51B13-B: the dash form ("15-जनवरी-2026" / "15-janvari-2026",
# the bank/Excel shape) likewise charted as categories.
_HINDI_DATE_RE = re.compile(
    # P51B17-B: the slash form ("15/agast/2026",
    # "15/अगस्त/2026") likewise charted as categories.
    r"^(?:(\d{1,2})[\s\-/]+([^\s\-/]+),?[\s\-/]+(\d{4})"
    r"|([^\s\-/]+)[\s\-/]+(\d{1,2}),?[\s\-/]+(\d{4}))$")
# FIX24-BACKEND: ₹ was missing from the currency symbols, so
# rupee amounts — the common case for this user — never
# normalised while $/€/£/¥ amounts did.
# P51B9-B: Hindi-script money ("500 रुपये", "1 लाख", "रु. 500")
# typed text while the Hinglish twins were numeric, so a Hindi
# shop sheet found no stats. Same unambiguous forms, Hindi words.
_NUMBER_CLEAN_RE = re.compile(
    # P51B11-B: rupee word first ("रुपया 500", "रूपये 500")
    # and the रूपये/रूपए spelling typed text.
    # P51B12-B: roman "rupaye 500" / "500 rupaye" (the way
    # Hinglish is actually typed) typed text while "500
    # rupees" and "500 रुपये" counted.
    # P51B90-B: "rupees 500" typed text while "rupaye 500" /
    # "rupees five hundred" counted.
    r"^(rs\.?|inr|rupees?|रु\.?|रुपये|रुपए|रुपया|रूपये|रूपए|"
    r"rupaye|rupaya|rupaiya|rupya|rupay|[$€£¥₹])?\s*"
    # P51B79-B: ".5 lakh" typed text (documents read
    # "5 lakh"); a leading-dot amount is the amount.
    r"([-+]?(?:[0-9][0-9,]*(?:\.[0-9]*)?|\.[0-9]+)"
    r"(?:[eE][-+]?[0-9]+)?)"
    # P51B3-A: "500 rupees" / "12.5 lakh rupees" / "500 rs" typed
    # text, so a shop sheet's amount column found no stats. The
    # rupee word after a number (or lakh/crore) is unambiguous.
    # P51B10-B: a bank statement writes "500 Dr" / "1,000 Cr" —
    # the column typed text and found no stats. Dr/Cr is the
    # balance sign (debit negative, credit positive); it is
    # never read as a crore multiplier. parse_csv states the
    # signing in the dataset assumptions.
    # P51B14-B: "1.5 hazaar rupaye" typed text while "1.5
    # lakh" / "1.5 हजार" counted — the roman hazaar spelling
    # was missing from the digit-scale suffix.
    # P51B15-B: "Rs 2 thousand" / "₹2 thousand rupees" typed
    # text and documents truncated them to "Rs 2" / "₹2" — a
    # smaller amount than stated — while "2 thousand rupees"
    # and "Rs 2 lakh" counted. The currency prefix makes the
    # scale unambiguous.
    # P51B16-B: "500 INR" / "1.5 lakh INR" / "500/- rupaye"
    # typed text while documents read the INR form and
    # "500/-" / "500 rupees" counted; "₹10k" / "10k rupees"
    # typed text and documents truncated "₹10k" to "₹10" —
    # a smaller amount than stated. k counts only with a
    # currency prefix or rupee tail (bare "10k" stays
    # unguessed, the short-suffix rule below).
    r"\s*(%|/-(?:\s+(?:(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay)|rs\.?|inr|रुपये|रुपए|रुपया|रूपये|रूपए))?"
    # P51B76-B: arab/kharab/neel/padma/shankh (अरब/खरब/नील/
    # पद्म/शंख) typed text while lakh/crore counted — the Indian
    # scale does not stop at crore. Trailing "500 ₹" likewise.
    r"|(?:lakh|lac|crore|arab|kharab|neel|padma|shankh|million|billion|trillion|hazaar|hazar|thousand|hundred|लाख|करोड़|अरब|खरब|नील|पद्म|शंख|हजार|हज़ार)"
    r"(?:\s+(?:(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay)|rs\.?|inr|रुपये|रुपए|रुपया|रूपये|रूपए))?(?:\s*/-)?"
    r"|k(?:\s+(?:(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay)|rs\.?|inr|रुपये|रुपए|रुपया|रूपये|रूपए))?(?:\s*/-)?"
    # P51B12-B: "500 dollars" / "500 euros" typed text while
    # "$500" / "€500" counted.
    # P51B90-B: "500 rupees/-" / "500 rs/-" typed text while
    # "500/-" / "500/- rupees" counted; /- adds no value.
    r"|(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|dollars?|euros?|pounds?)"
    r"(?:\s*/-)?|(?:rs\.?|inr|रुपये|रुपए|रुपया|रूपये|रूपए|रु\.?|₹)"
    r"(?:\s*/-)?|dr\.?|cr\.?)?$",
    re.IGNORECASE)
# P51B10-B: Hindi fraction amounts typed as text ("डेढ़ लाख",
# "ढाई हजार रुपये", "पौने दो लाख", Hinglish "dedh lakh") typed
# text while "1.5 lakh" was numeric — the same amount, said the
# way a Hindi speaker says it. A scale or rupee word must
# follow, so plain words still never count.
_FRACTION_WORDS = {"dedh": 1.5, "डेढ़": 1.5, "dhai": 2.5,
                   "ढाई": 2.5, "aadha": 0.5, "आधा": 0.5,
                   # P51B78-B: pauna/पौना (0.75 before a scale)
                   # typed text / #VALUE! while paune counted.
                   "pauna": 0.75, "पौना": 0.75}
_FRACTION_OFFSETS = {"paune": -0.25, "पौने": -0.25,
                     # P51B14-B: "sade teen lakh" / "saadhe teen
                     # lakh" (how साढ़े is actually typed) typed
                     # text, and documents read the contained
                     # "teen lakh" — a smaller amount than stated.
                     "sadhe": 0.5, "sade": 0.5, "saadhe": 0.5,
                     "साढ़े": 0.5, "sava": 0.25, "सवा": 0.25}
_SMALL_WORD_NUMBERS = {
    "ek": 1, "एक": 1, "do": 2, "दो": 2, "teen": 3, "तीन": 3,
    "chaar": 4, "char": 4, "चार": 4, "paanch": 5, "panch": 5,
    "पाँच": 5, "पांच": 5, "chhah": 6, "chhe": 6, "छह": 6,
    "saat": 7, "सात": 7, "aath": 8, "आठ": 8, "nau": 9, "नौ": 9,
    "das": 10, "दस": 10}
_FRACTION_SCALES = {"lakh": 100_000, "lac": 100_000,
                    "crore": 10_000_000, "hazaar": 1_000,
                    "hazar": 1_000, "thousand": 1_000,
                    # P51B11-B: fraction + सौ/sau ("डेढ़ सौ",
                    # "dedh sau" = 150) typed text.
                    "sau": 100, "सौ": 100, "hundred": 100,
                    "लाख": 100_000, "करोड़": 10_000_000,
                    "arab": 10**9, "अरब": 10**9,
                    "kharab": 10**11, "खरब": 10**11,
                    "neel": 10**13, "नील": 10**13,
                    "padma": 10**15, "पद्म": 10**15,
                    "shankh": 10**17, "शंख": 10**17,
                    # P51B77-B: million/billion/trillion typed
                    # text / #VALUE! while lakh/arab counted.
                    "million": 10**6, "billion": 10**9,
                    "trillion": 10**12,
                    "हजार": 1_000, "हज़ार": 1_000}
_FRACTION_AMOUNT_RE = re.compile(
    r"^(dedh|dhai|aadha|pauna|डेढ़|ढाई|आधा|पौना|sava|सवा|paune|पौने|"
    r"sadhe|sade|saadhe|साढ़े)"
    r"(?:\s+(\S+))?"
    r"(?:\s+(lakh|lac|crore|arab|kharab|neel|padma|shankh|million|billion|trillion|hazaar|hazar|thousand|sau|hundred|"
    r"लाख|करोड़|अरब|खरब|नील|पद्म|शंख|हजार|हज़ार|सौ))?"
    r"(?:\s+(?:(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay)|rs\.?|रुपये|रुपए|रुपया|रूपये|रूपए))?$",
    re.IGNORECASE)


def _fraction_amount(text: str) -> float | None:
    match = _FRACTION_AMOUNT_RE.match(text.strip())
    if not match:
        return None
    head = match.group(1).lower()
    middle = (match.group(2) or "").lower()
    scale_word = (match.group(3) or "").lower()
    # P51B90-B: "aadha rupaya" / "dedh rupees" typed text /
    # #VALUE! — the rupee word sat in the middle slot, so the
    # fraction was rejected while documents/chat read it.
    if middle in ("rupees", "rupee", "rupaye", "rupaya",
                  "rupaiya", "rupya", "rupay", "rs", "rs.",
                  "रुपये", "रुपए", "रुपया", "रूपये", "रूपए") \
            and not scale_word:
        middle = ""
    if head in _FRACTION_WORDS:
        value = _FRACTION_WORDS[head]
        if middle:
            # "dedh lakh": the scale sits in the middle slot.
            if middle not in _FRACTION_SCALES or scale_word:
                return None
            scale_word = middle
    else:
        # sava/paune/sadhe: "sava lakh" is 1.25 lakh, "sava do
        # lakh" 2.25 lakh, "paune do lakh" 1.75 lakh.
        if not middle:
            return None
        if middle in _FRACTION_SCALES and not scale_word:
            # P51B15-B: "paune sau" (75) / "paune lakh" /
            # "पौने सौ रुपये" typed text / #VALUE! and
            # documents read the contained "सौ रुपये" (a
            # larger amount than stated), while the sava
            # twin ("sava sau" = 125) counted everywhere.
            # Paune before a bare scale is three-quarters
            # of it, as sava is one-and-a-quarter.
            if head in ("sava", "सवा"):
                value = 1 + _FRACTION_OFFSETS[head]
            elif head in ("paune", "पौने"):
                value = 0.75
            else:
                return None
            scale_word = middle
        elif middle in _SMALL_WORD_NUMBERS:
            value = (_SMALL_WORD_NUMBERS[middle]
                     + _FRACTION_OFFSETS[head])
        else:
            return None
    if not scale_word:
        # Bare "dedh rupees" still needs the rupee word, which
        # the regex consumed; a bare fraction word alone is
        # not an amount.
        if not re.search(r"(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|रुपये|रुपए|रुपया|रूपये|रूपए)$",
                         text.strip(), re.IGNORECASE):
            return None
        return value
    return value * _FRACTION_SCALES[scale_word]


# P51B11-B: word-number amounts ("पाँच लाख", "paanch lakh",
# "पाँच सौ", "bees hazaar") typed text / #VALUE! in the sheet
# while digit "5 lakh" counted and documents extract the Hindi
# form. A scale word must follow, so plain words never count.
_WORD_NUMBERS = {
    **_SMALL_WORD_NUMBERS,
    "gyarah": 11, "ग्यारह": 11, "barah": 12, "बारह": 12,
    "terah": 13, "तेरह": 13, "chaudah": 14, "चौदह": 14,
    "pandrah": 15, "पंद्रह": 15, "solah": 16, "सोलह": 16,
    "satrah": 17, "सत्रह": 17, "atharah": 18, "अठारह": 18,
    "unnis": 19, "उन्नीस": 19, "bees": 20, "बीस": 20,
    "tees": 30, "तीस": 30, "chalis": 40, "चालीस": 40,
    "pachas": 50, "pachaas": 50, "पचास": 50,
    "sath": 60, "saath": 60, "साठ": 60,
    "sattar": 70, "सत्तर": 70, "assi": 80, "अस्सी": 80,
    "nabbe": 90, "नब्बे": 90,
    # P51B12-B: English word amounts ("five lakh", "ten
    # thousand", "one hundred") typed text / #VALUE! while
    # the Hinglish twins counted.
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
    # P51B13-B: the non-round Hindi numbers were missing, so
    # "पच्चीस लाख" / "pachchis lakh" (25 lakh, an ordinary
    # amount) typed text / #VALUE! while "बीस लाख" counted.
    "इक्कीस": 21, "बाईस": 22, "तेईस": 23, "चौबीस": 24,
    "पच्चीस": 25, "छब्बीस": 26, "सत्ताईस": 27, "अट्ठाईस": 28,
    "उनतीस": 29, "इकतीस": 31, "बत्तीस": 32, "तैंतीस": 33,
    "चौंतीस": 34, "पैंतीस": 35, "छत्तीस": 36, "सैंतीस": 37,
    "अड़तीस": 38, "उनतालीस": 39, "इकतालीस": 41, "बयालीस": 42,
    "तैंतालीस": 43, "चवालीस": 44, "पैंतालीस": 45, "छियालीस": 46,
    "सैंतालीस": 47, "अड़तालीस": 48, "उनचास": 49, "इक्यावन": 51,
    "बावन": 52, "तिरेपन": 53, "चौवन": 54, "पचपन": 55,
    "छप्पन": 56, "सत्तावन": 57, "अट्ठावन": 58, "उनसठ": 59,
    "इकसठ": 61, "बासठ": 62, "तिरेसठ": 63, "चौंसठ": 64,
    "पैंसठ": 65, "छियासठ": 66, "सड़सठ": 67, "अड़सठ": 68,
    "उनहत्तर": 69, "इकहत्तर": 71, "बहत्तर": 72, "तिहत्तर": 73,
    "चौहत्तर": 74, "पचहत्तर": 75, "छिहत्तर": 76, "सतहत्तर": 77,
    "अठहत्तर": 78, "उनासी": 79, "इक्यासी": 81, "बयासी": 82,
    "तिरासी": 83, "चौरासी": 84, "पचासी": 85, "छियासी": 86,
    "सत्तासी": 87, "अट्ठासी": 88, "नवासी": 89, "इक्यानवे": 91,
    "बानवे": 92, "तिरानवे": 93, "चौरानवे": 94, "पचानवे": 95,
    "छियानवे": 96, "सत्तानवे": 97, "अट्ठानवे": 98, "निन्यानवे": 99,
    "ikkis": 21, "baais": 22, "teis": 23, "chaubis": 24,
    "pachchis": 25, "chhabbis": 26, "sattais": 27,
    "atthais": 28, "untis": 29, "iktis": 31, "battis": 32,
    "taintis": 33, "chauntis": 34, "paintis": 35,
    "chhattis": 36, "saintis": 37, "adtis": 38, "untalis": 39,
    "iktalis": 41, "bayalis": 42, "taintalis": 43,
    "chavalis": 44, "paintalis": 45, "chhiyalis": 46,
    "saintalis": 47, "adtalis": 48, "unchas": 49,
    "ikyavan": 51, "bavan": 52, "tirepan": 53, "chauvan": 54,
    "pachpan": 55, "chhappan": 56, "sattavan": 57,
    "atthavan": 58, "unsath": 59, "iksath": 61, "basath": 62,
    "tiresath": 63, "chaunsath": 64, "painsath": 65,
    "chhiyasath": 66, "sadsath": 67, "adsath": 68,
    "unhattar": 69, "ikhattar": 71, "bahattar": 72,
    "tihattar": 73, "chauhattar": 74, "pachhattar": 75,
    "chhihattar": 76, "sathattar": 77, "athhattar": 78,
    "unasi": 79, "ikyasi": 81, "bayasi": 82, "tirasi": 83,
    "chaurasi": 84, "pachasi": 85, "chhiyasi": 86,
    "sattasi": 87, "atthasi": 88, "navasi": 89,
    "ikyanve": 91, "banve": 92, "tiranve": 93,
    "chauranve": 94, "pachanve": 95, "chhiyanve": 96,
    "sattanve": 97, "atthanve": 98, "ninyanve": 99}
_WORD_AMOUNT_RE = re.compile(
    r"^(.+?)\s+(lakh|lac|crore|arab|kharab|neel|padma|shankh|million|billion|trillion|hazaar|hazar|thousand|sau|"
    r"hundred|लाख|करोड़|अरब|खरब|नील|पद्म|शंख|हजार|हज़ार|सौ)"
    r"(?:\s+(?:(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay)|rs\.?|रुपये|रुपए|रुपया|रूपये|रूपए))?$",
    re.IGNORECASE)
# P51B13-B: a word amount with only the rupee word ("five
# rupees", "paanch rupaye", "पाँच रुपये") typed text while
# "500 rupees" counted; the rupee word is unambiguous.
_WORD_RUPEE_RE = re.compile(
    r"^(.+?)\s+(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|रुपये|"
    r"रुपए|रुपया|रूपये|रूपए)$", re.IGNORECASE)
_TENS_WORDS = {"twenty": 20, "thirty": 30, "forty": 40,
               "fifty": 50, "sixty": 60, "seventy": 70,
               "eighty": 80, "ninety": 90}


def _word_number(head: str) -> float | None:
    """One word number, or an English tens-ones compound.

    P51B13-B: "twenty five lakh" typed text here and
    extracted as the contained "five lakh" (a smaller amount
    than stated) in documents, while "twenty lakh" counted.
    """
    parts = head.strip().lower().replace("-", " ").split()
    if len(parts) == 1:
        value = _WORD_NUMBERS.get(parts[0])
        return None if value is None else float(value)
    if len(parts) == 2 and parts[0] in _TENS_WORDS:
        ones = _WORD_NUMBERS.get(parts[1])
        if ones is not None and 1 <= ones <= 9:
            return float(_TENS_WORDS[parts[0]] + ones)
    return None


def _compound_amount(text: str) -> float | None:
    """Descending scale sums: "do lakh pachaas hazaar" (250000),
    "1 lakh 50 thousand rupees", "ek crore pachaas lakh",
    "दो लाख पचास हजार रुपये" — P51B14-B: these typed text /
    #VALUE! and documents split them into two smaller amounts,
    while each single-scale part counted. Strict: at least two
    parts, scales strictly descending, a rupee tail or a
    lakh/crore/hazaar head, so plain quantities never count."""
    tokens = text.strip().lower().replace("-", " ").split()
    rupee_tail = bool(tokens) and tokens[-1] in (
        "rupees", "rupee", "rupaye", "rupaya", "rupaiya", "rupya", "rupay", "rs",
        "rs.", "रुपये", "रुपए", "रुपया", "रूपये", "रूपए")
    if rupee_tail:
        tokens = tokens[:-1]
    parts: list[tuple[float, float]] = []
    i = 0
    while i < len(tokens):
        # P51B15-B: the Indian-English invoice form joins the
        # parts with "and" ("five hundred and fifty rupees",
        # "one lakh and fifty thousand rupees") and Hindi
        # with aur/और ("paanch sau aur pachaas rupaye",
        # "पाँच सौ और पचास रुपये") — typed text / #VALUE!,
        # and documents kept only the smaller second part,
        # while the same sum without the joining word
        # counted. The connector only joins two scale parts;
        # the descending-scale and rupee-tail rules below
        # still decide, so plain quantities never count.
        if tokens[i] in ("and", "aur", "और"):
            if not parts or i == len(tokens) - 1:
                return None
            i += 1
            continue
        head = tokens[i]
        value: float | None = None
        used = 1
        if head in _FRACTION_WORDS:
            value = _FRACTION_WORDS[head]
        elif head in _FRACTION_OFFSETS:
            small = (_SMALL_WORD_NUMBERS.get(tokens[i + 1])
                     if i + 1 < len(tokens) else None)
            if small is None:
                if head in ("sava", "सवा"):
                    value = 1 + _FRACTION_OFFSETS[head]
                elif head in ("paune", "पौने") and i + 1 < len(tokens) \
                        and tokens[i + 1] in _FRACTION_SCALES:
                    value = 0.75
                else:
                    return None
            else:
                value = small + _FRACTION_OFFSETS[head]
                used = 2
        else:
            try:
                value = float(head.replace(",", ""))
            except ValueError:
                if head in _TENS_WORDS and i + 1 < len(tokens):
                    value = _word_number(
                        " ".join(tokens[i:i + 2]))
                    if value is not None:
                        used = 2
                if value is None:
                    value = _word_number(head)
            if value is None:
                return None
        i += used
        if i < len(tokens) and tokens[i] in _FRACTION_SCALES:
            parts.append((value, _FRACTION_SCALES[tokens[i]]))
            i += 1
        else:
            # A trailing bare number ("... paanch sau pachaas
            # rupaye") only with the rupee word stated.
            if not rupee_tail or i != len(tokens):
                return None
            parts.append((value, 1))
    if len(parts) < 2:
        return None
    scales = [scale for _, scale in parts]
    if any(a <= b for a, b in zip(scales, scales[1:])):
        return None
    if not rupee_tail and scales[0] < 1_000:
        return None
    return sum(value * scale for value, scale in parts)


def _word_amount(text: str) -> float | None:
    stripped = text.strip()
    # P51B81-B (b80 remaining): a bare scale word is 1x the
    # scale — "hundred" / "sau" / "hundred rupees" / "a lakh
    # rupees" typed text / #VALUE! while "one hundred" /
    # "ek sau" counted and instant now answers "fifty out of
    # hundred marks". A rupee tail adds no value.
    _bare = re.sub(
        r"\s+(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|रुपये|रुपए|"
        r"रुपया|रूपये|रूपए)$", "", stripped, flags=re.IGNORECASE)
    _bare_tokens = _bare.lower().split()
    if _bare_tokens[:1] in (["a"], ["an"]):
        _bare_tokens = _bare_tokens[1:]
    if len(_bare_tokens) == 1 \
            and _bare_tokens[0] in _FRACTION_SCALES:
        return float(_FRACTION_SCALES[_bare_tokens[0]])
    compound = _compound_amount(stripped)
    if compound is not None:
        return compound
    match = _WORD_AMOUNT_RE.match(stripped)
    if match:
        value = _word_number(match.group(1))
        if value is None:
            return None
        return value * _FRACTION_SCALES[match.group(2).lower()]
    match = _WORD_RUPEE_RE.match(stripped)
    if match:
        return _word_number(match.group(1))
    return None


# P51B13-B: percent said in words ("10 percent", "das
# percent", "10 pratishat", "ten percent") was #VALUE! in
# the sheet while "10%" read as 0.1 (Excel's reading). The
# sheet uses this; Analyze percent columns stay text by the
# recorded design, so _parse_number does not call it.
_PERCENT_WORD_RE = re.compile(
    r"^([0-9][0-9,]*(?:\.[0-9]*)?|.+?)\s+"
    r"(?:percent|pratishat|प्रतिशत)$", re.IGNORECASE)


def _percent_amount(text: str) -> float | None:
    match = _PERCENT_WORD_RE.match(text.strip())
    if not match:
        return None
    head = match.group(1).strip()
    try:
        value = float(head.replace(",", ""))
    except ValueError:
        value = _word_number(head)
        if value is None:
            # P51B15-B: a fraction percent ("sade teen
            # percent" = 3.5%, "dedh percent", "aadha
            # percent", "paune do percent", "साढ़े तीन
            # प्रतिशत") was #VALUE! in the sheet and
            # documents read the contained "teen percent"
            # (a smaller rate than stated), while "500 ka
            # sade teen percent" already answered instantly
            # and "das percent" counted.
            value = _fraction_value(head)
            if value is None:
                # P51B81-B: "hundred percent" / "one hundred
                # percent" / "sau percent" was #VALUE! while
                # "fifty percent" counted.
                value = _word_amount(head)
            if value is None:
                return None
    return value / 100


def _fraction_value(head: str) -> float | None:
    """A bare Hindi fraction value: dedh=1.5, sade teen=3.5,
    paune do=1.75, sava=1.25, aadha=0.5 (roman or Devanagari)."""
    tokens = head.strip().lower().split()
    if tokens[-1:] in (["hissa"], ["हिस्सा"], ["guna"], ["गुना"]):
        tokens = tokens[:-1]
    if len(tokens) == 1:
        if tokens[0] in _FRACTION_WORDS:
            return _FRACTION_WORDS[tokens[0]]
        if tokens[0] in ("sava", "सवा"):
            return 1.25
        # P51B80-B: chauthai (a quarter) was missing while
        # pauna (three-quarters) counted.
        if tokens[0] in ("chauthai", "चौथाई", "quarter"):
            return 0.25
        if tokens[0] == "half":
            return 0.5
        return None
    if tokens in (["ek", "chauthai"], ["एक", "चौथाई"],
                  ["one", "quarter"], ["one", "fourth"]):
        return 0.25
    if tokens in (["teen", "chauthai"], ["तीन", "चौथाई"],
                  ["three", "quarters"], ["three", "fourths"]):
        return 0.75
    if len(tokens) == 2 and tokens[0] in _FRACTION_OFFSETS:
        small = _SMALL_WORD_NUMBERS.get(tokens[1])
        if small is not None:
            return small + _FRACTION_OFFSETS[tokens[0]]
    return None


def _ka_fraction_amount(text: str) -> float | None:
    """P51B80-B (b79 remaining): "1 lakh ka pauna/sava",
    "aadha of 100", "aadha hissa 100 ka" typed text /
    #VALUE! while "pauna lakh" counted and instant now
    answers the ask. The base must itself parse as an
    amount, so plain words never count."""
    stripped = re.sub(
        r"\s+(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|रुपये|रुपए|"
        r"रुपया|रूपये|रूपए)$", "", text.strip(),
        flags=re.IGNORECASE)
    match = re.fullmatch(r"(.+?)\s+(?:ka|का)\s+(.+)",
                         stripped, re.IGNORECASE)
    if match:
        frac = _fraction_value(match.group(2))
        base = (_parse_number(match.group(1))
                if frac is not None else None)
        if frac is not None and base is not None:
            return base * frac
        return None
    match = re.fullmatch(r"(.+?)\s+of\s+(.+)", stripped,
                         re.IGNORECASE)
    if match:
        frac = _fraction_value(match.group(1))
        base = (_parse_number(match.group(2))
                if frac is not None else None)
        if frac is not None and base is not None:
            return base * frac
        return None
    tokens = stripped.split()
    if tokens[-1:] in (["ka"], ["का"]) and len(tokens) >= 3:
        for split in (3, 2, 1):
            if split >= len(tokens) - 1:
                continue
            frac = _fraction_value(" ".join(tokens[:split]))
            base = (_parse_number(
                " ".join(tokens[split:-1]))
                if frac is not None else None)
            if frac is not None and base is not None:
                return base * frac
    return None


# P51B12-B: paise amounts ("500 paise", "50 पैसे", "pachaas
# paise", "500 rupees 50 paise") typed text / #VALUE! in the
# sheet while rupee amounts counted. Paise are hundredths of
# a rupee, so the value is in rupees (500 paise = 5), stated
# in parse_csv's assumptions like the Dr/Cr signing.
_PAISE_WORD = r"(?:paise|paisa|पैसे|पैसा)"
_RUPEE_WORD = (r"(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|रुपये|"
               r"रुपए|रुपया|रूपये|रूपए)")
# P51B15-B: the same sum said in words — "paanch rupaye
# pachaas paise", "पाँच रुपये पचास पैसे", "five rupees fifty
# paise", "500 rupaye pachaas paise", "500 rupees and 50
# paise" — typed text / #VALUE! and documents split it into
# two amounts, while the digit form counted. Either side may
# be digits or a word number; "and"/aur/और may join them.
_PAISE_RE = re.compile(
    r"^(?:(.+?)\s+" + _RUPEE_WORD
    + r"\s+(?:(?:and|aur|और)\s+)?(.+?)\s+" + _PAISE_WORD
    + r"|([0-9][0-9,]*(?:\.[0-9]*)?)\s+" + _PAISE_WORD
    + r"|(\S+)\s+" + _PAISE_WORD + r")$",
    re.IGNORECASE)


def _digit_or_word(text: str) -> float | None:
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return _word_number(text)


def _paise_amount(text: str) -> float | None:
    match = _PAISE_RE.match(text.strip())
    if not match:
        return None
    if match.group(1) is not None:
        rupees = _digit_or_word(match.group(1).strip())
        if rupees is None:
            # "five hundred rupees fifty paise": the rupee
            # side may itself be a scale amount.
            rupees = _word_amount(match.group(1).strip())
        paise = _digit_or_word(match.group(2).strip())
        if rupees is None or paise is None:
            return None
        return rupees + paise / 100
    if match.group(3) is not None:
        return float(match.group(3).replace(",", "")) / 100
    value = _WORD_NUMBERS.get(match.group(4).lower())
    return None if value is None else value / 100
# P51B2-A: amounts a shop/sales sheet really writes — "1.5 lakh",
# "2 crore", "Rs. 500", "500/-", "₹-500", "-₹200", "(₹300)".
# Multipliers are unambiguous; % still stays explicit (above).
# Only full words: "1m" is a metre and "500 cr" can mean credit,
# so short suffixes are never guessed into money.
_NUMBER_MULTIPLIERS = {"lakh": 100_000, "lac": 100_000,
                       "crore": 10_000_000, "लाख": 100_000,
                       "करोड़": 10_000_000, "arab": 10**9,
                       "अरब": 10**9, "kharab": 10**11,
                       "खरब": 10**11, "neel": 10**13,
                       "नील": 10**13, "padma": 10**15,
                       "पद्म": 10**15, "shankh": 10**17,
                       "शंख": 10**17, "million": 10**6,
                       "billion": 10**9, "trillion": 10**12,
                       "हजार": 1_000,
                       "हज़ार": 1_000, "hazaar": 1_000,
                       "hazar": 1_000, "thousand": 1_000,
                       "hundred": 100}


class DataAnalysisError(ValueError):
    """Raised for invalid datasets, specs, or expressions (maps to 422)."""


# ---------------------------------------------------------------------------
# Dataset
# ---------------------------------------------------------------------------

@dataclass
class ColumnInfo:
    name: str
    kind: str  # "numeric" | "text"

    def to_dict(self) -> dict:
        return {"name": self.name, "kind": self.kind}


@dataclass
class Dataset:
    columns: list[ColumnInfo] = field(default_factory=list)
    rows: list[dict[str, float | str | None]] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]

    def column_kind(self, name: str) -> str | None:
        for column in self.columns:
            if column.name == name:
                return column.kind
        return None

    def numeric_values(self, name: str) -> list[float]:
        return [row[name] for row in self.rows
                if isinstance(row.get(name), (int, float)) and not isinstance(row.get(name), bool)]


def _parse_number(raw: str) -> float | None:
    # FIX24-BACKEND: float() accepts Python-literal underscores
    # ("1_000" -> 1000); a CSV cell is not Python source.
    if isinstance(raw, str) and "_" in raw:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = None
    if value is not None:
        return value if math.isfinite(value) else None
    # P51-B Analyze: a shop/sales CSV writes ₹1,200 / $5 / (500)
    # (accounting negative) / 1,200 — those columns typed text, so
    # statistics and charts found nothing numeric and Analyze
    # looked broken. Currency/thousands/accounting forms are
    # unambiguous numbers; '%' stays for the explicit
    # normalize_numbers op (its /100 choice must not be silent).
    if not isinstance(raw, str):
        return None
    # P51B3-A: Devanagari digits with Indian grouping ("१,०००")
    # failed while plain "१००" parsed (float() knows the digits,
    # the clean regex does not). Same digits, written in Hindi.
    text = raw.strip().translate(
        {0x0966 + i: str(i) for i in range(10)})
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1].strip()
    # Sign may sit before the currency ("-₹200") as well as after.
    sign = 1.0
    # P51B85-F: "" in "+-" is True — empty/"()" crashed here too.
    if text[:1] and text[:1] in "+-":
        sign = -1.0 if text[0] == "-" else 1.0
        text = text[1:].strip()
    # P51B13-B: the Indian invoice form — "500 rupees only",
    # "Rupees Five Hundred Only", "पाँच सौ रुपये मात्र" —
    # typed text while the same amount without only/मात्र
    # counted. Only/मात्र adds no value; it is the amount.
    text = re.sub(r"\s+(?:only|matra|मात्र)$", "", text,
                  flags=re.IGNORECASE)
    fraction = _fraction_amount(text)
    if fraction is None:
        fraction = _ka_fraction_amount(text)
    if fraction is None:
        fraction = _word_amount(text)
    if fraction is None:
        rupees_first = re.match(
            r"^(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए|रूपये)\s+(.+)$",
            text, re.IGNORECASE)
        if rupees_first:
            fraction = _word_amount(rupees_first.group(1))
    if fraction is None:
        fraction = _paise_amount(text)
    if fraction is not None:
        value = fraction * sign
        if negative:
            value = -abs(value)
        return value if math.isfinite(value) else None
    match = _NUMBER_CLEAN_RE.match(text)
    if match is None or match.group(3) == "%":
        return None
    try:
        value = float(match.group(2).replace(",", "")) * sign
    except ValueError:
        return None
    suffix = (match.group(3) or "").lower()
    if suffix == "k" or suffix.startswith("k "):  # not kharab
        # P51B16-B: "₹10k" / "10k rupees" is 10000; a bare
        # "10k" has no currency context and stays unguessed.
        if not match.group(1) and suffix == "k":
            return None
        value *= 1_000
    for word, mult in _NUMBER_MULTIPLIERS.items():
        if suffix.startswith(word):
            value *= mult
            break
    # P51B10-B: bank Dr/Cr signing (see _NUMBER_CLEAN_RE).
    if suffix in ("dr", "dr."):
        value = -abs(value)
    elif suffix in ("cr", "cr."):
        value = abs(value)
    if negative:
        value = -abs(value)
    return value if math.isfinite(value) else None


_ID_LIKE_RE = re.compile(r"^[+-]?0\d+$|^[+-]?\d{16,}$")


def _looks_like_id(raw: str) -> bool:
    """Leading-zero codes and long digit strings are identifiers,
    not quantities: typing them numeric turned "007" into 7.0
    and collapsed distinct 20-digit IDs to one float (the XLSX
    lesson, FIX23) in stats and in the exported CSV."""
    return bool(_ID_LIKE_RE.match(raw.strip()))


def parse_csv(csv_text: str) -> Dataset:
    """Parse CSV text into a typed Dataset.

    The first row is the header. A column is typed numeric when every
    non-empty value parses as a number, otherwise text. Empty cells
    become None. Ragged rows are rejected; blank lines are skipped.
    """
    if not isinstance(csv_text, str) or not csv_text.strip():
        raise DataAnalysisError("CSV text is empty.")
    if len(csv_text.encode("utf-8")) > MAX_CSV_BYTES:
        raise DataAnalysisError(f"CSV exceeds the {MAX_CSV_BYTES // 1_000_000} MB limit.")
    # FIX24-BACKEND: Excel's UTF-8 BOM became part of the first
    # column name, so every later reference to it missed.
    csv_text = csv_text.lstrip("\ufeff")
    # FIX44-B: a spreadsheet paste is tab-separated and many
    # Excel locales export semicolon CSV — both read as one
    # text column, so Analyze found nothing numeric. Sniff
    # the header line only: a tab/semicolon header with no
    # comma is that delimiter; comma CSV is unchanged.
    _header_line = next(
        (line for line in csv_text.splitlines() if line.strip()), "")
    _delimiter = ","
    if "," not in _header_line:
        if "\t" in _header_line:
            _delimiter = "\t"
        elif ";" in _header_line:
            _delimiter = ";"
        elif "|" in _header_line:
            # P51B9-B: pipe-delimited bank/log exports read as
            # one text column, same defect as tab/semicolon.
            _delimiter = "|"
    try:
        raw_rows = list(csv.reader(
            io.StringIO(csv_text), strict=True,
            delimiter=_delimiter))
    except csv.Error as exc:
        raise DataAnalysisError(f"CSV could not be parsed: {exc}") from exc
    # Blank lines are skipped, but a row of empty cells with the
    # header's width (",,") is a real all-missing record —
    # FIX24-BACKEND: it used to vanish from the row count.
    raw_rows = [row for row in raw_rows if row]
    while raw_rows and not any(cell.strip() for cell in raw_rows[0]):
        raw_rows.pop(0)
    if not raw_rows:
        raise DataAnalysisError("CSV text is empty.")
    header = [cell.strip() for cell in raw_rows[0]]
    raw_rows = [raw_rows[0]] + [
        row for row in raw_rows[1:]
        if any(cell.strip() for cell in row)
        or len(row) == len(header)]
    if not header or any(not name for name in header):
        raise DataAnalysisError("The first row must be a header with a name for every column.")
    if len(set(header)) != len(header):
        raise DataAnalysisError("Column names must be unique.")
    if len(header) > MAX_COLUMNS:
        raise DataAnalysisError(f"CSV has more than {MAX_COLUMNS} columns.")
    data_rows = raw_rows[1:]
    if len(data_rows) > MAX_ROWS:
        raise DataAnalysisError(f"CSV has more than {MAX_ROWS} rows.")
    for index, row in enumerate(data_rows, start=2):
        if len(row) != len(header):
            raise DataAnalysisError(
                f"Row {index} has {len(row)} "
                f"{'cell' if len(row) == 1 else 'cells'} but the header "
                f"has {len(header)} "
                f"{'column' if len(header) == 1 else 'columns'}. "
                "Fix that row so it has one value for every column, "
                "then load again.")
    parsed: list[dict[str, float | str | None]] = []
    for row in data_rows:
        record: dict[str, float | str | None] = {}
        for name, cell in zip(header, row):
            # Whitespace-only cells become None; other cells keep their
            # raw text (trim is a cleaning op — parsing must not do it).
            record[name] = None if cell.strip() == "" else cell
        parsed.append(record)
    columns: list[ColumnInfo] = []
    assumptions = ["First row treated as the header."]
    # P51B10-B: state the bank signing where the user reads the
    # assumptions, so a negative debit total is never a surprise.
    if any(isinstance(v, str) and re.search(
            r"\d\s*(?:dr|cr)\.?$", v.strip(), re.IGNORECASE)
            for row in parsed for v in row.values()):
        assumptions.append(
            "Bank Dr/Cr amounts read with their balance sign: "
            "Dr (debit) negative, Cr (credit) positive.")
    # P51B12-B: state the paise conversion the same way, so
    # "500 paise" reading as 5 is never a surprise.
    if any(isinstance(v, str) and re.search(
            r"(?:paise|paisa|पैसे|पैसा)\s*$", v.strip(),
            re.IGNORECASE)
            for row in parsed for v in row.values()):
        assumptions.append(
            "Paise amounts read in rupees: 100 paise = 1 rupee "
            "(500 paise = 5).")
    # SWARM-E: an Excel/school export writes NA / N/A / #N/A /
    # null / "-" where a mark or amount is missing; one such
    # cell typed the whole numeric column text, so Analyze
    # found no statistics for the column at all. A marker is
    # read as missing ONLY when every other non-empty value
    # in the column is a number — a text column that really
    # contains "NA" (a country code, an answer) is untouched,
    # and the assumption is stated below.
    _missing_markers = {"na", "n/a", "#n/a", "null", "none",
                        "-", "--", "—", "–"}
    for name in header:
        values = [row[name] for row in parsed if row[name] is not None]
        numeric = all(isinstance(v, str) and _parse_number(v) is not None
                      and not _looks_like_id(v) for v in values)
        marked_missing = 0
        if not numeric and values:
            rest = [v for v in values
                    if not (isinstance(v, str)
                            and v.strip().lower()
                            in _missing_markers)]
            if rest and len(rest) < len(values) and all(
                    isinstance(v, str)
                    and _parse_number(v) is not None
                    and not _looks_like_id(v) for v in rest):
                numeric = True
                marked_missing = len(values) - len(rest)
        if numeric and values:
            for row in parsed:
                if row[name] is not None:
                    if isinstance(row[name], str) and \
                            row[name].strip().lower() \
                            in _missing_markers:
                        row[name] = None
                    else:
                        row[name] = _parse_number(str(row[name]))
            if marked_missing:
                assumptions.append(
                    f"Column {name!r}: {marked_missing} "
                    "missing-value marker(s) (NA/N/A/null/-) "
                    "read as missing, so the numbers around "
                    "them still count.")
            columns.append(ColumnInfo(name=name, kind="numeric"))
            assumptions.append(
                f"Column {name!r} typed numeric: every "
                + ("value except the missing markers above "
                   if marked_missing else "non-empty value ")
                + "parses as a number.")
        else:
            columns.append(ColumnInfo(name=name, kind="text"))
            if values:
                assumptions.append(
                    f"Column {name!r} typed text: at least one non-empty value is not a number.")
    return Dataset(columns=columns, rows=parsed, assumptions=assumptions)


def dataset_sha256(csv_text: str) -> str:
    return hashlib.sha256(csv_text.encode("utf-8")).hexdigest()


def preview(dataset: Dataset) -> dict:
    """Sample rows / row count / column types / estimated cost (SG-0706)."""
    estimated_cells = dataset.row_count * max(len(dataset.columns), 1)
    warnings: list[str] = []
    if dataset.row_count > CONFIRM_ROW_THRESHOLD or estimated_cells > CONFIRM_CELL_THRESHOLD:
        warnings.append(
            f"Large dataset ({dataset.row_count} rows, {estimated_cells} estimated cells): "
            "confirm before running.")
    if dataset.row_count == 0:
        warnings.append("Dataset has no data rows.")
    return {
        "row_count": dataset.row_count,
        "columns": [column.to_dict() for column in dataset.columns],
        "sample_rows": [dict(row) for row in dataset.rows[:PREVIEW_ROWS]],
        "estimated_cells": estimated_cells,
        "confirm_required": bool(warnings) and (
            dataset.row_count > CONFIRM_ROW_THRESHOLD
            or estimated_cells > CONFIRM_CELL_THRESHOLD),
        "warnings": warnings,
    }


def needs_confirmation(dataset: Dataset) -> bool:
    return (dataset.row_count > CONFIRM_ROW_THRESHOLD
            or dataset.row_count * max(len(dataset.columns), 1) > CONFIRM_CELL_THRESHOLD)


def to_csv(dataset: Dataset) -> str:
    from .csv_safety import csv_safe_cell  # noqa: PLC0415

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([csv_safe_cell(name)
                     for name in dataset.column_names])
    for row in dataset.rows:
        writer.writerow(["" if row.get(name) is None
                         else csv_safe_cell(row.get(name))
                         for name in dataset.column_names])
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Sandboxed expression evaluator (SG-0701)
# ---------------------------------------------------------------------------

_ALLOWED_CALLS = {"abs": abs, "min": min, "max": max, "round": round}
_ALLOWED_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare,
    ast.IfExp, ast.Name, ast.Load, ast.Constant, ast.Add, ast.Sub,
    ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.UAdd,
    ast.USub, ast.Not, ast.And, ast.Or, ast.Eq, ast.NotEq, ast.Lt,
    ast.LtE, ast.Gt, ast.GtE, ast.Call,
)


def _check_expression_tree(tree: ast.AST, columns: set[str]) -> None:
    count = 0
    # Names in call-function position (abs/min/max/round) are not columns.
    func_nodes = {id(node.func) for node in ast.walk(tree)
                  if isinstance(node, ast.Call)}
    for node in ast.walk(tree):
        count += 1
        if count > MAX_EXPR_NODES:
            raise DataAnalysisError(
                f"Expression exceeds the {MAX_EXPR_NODES} node limit.")
        if not isinstance(node, _ALLOWED_NODES):
            raise DataAnalysisError(
                f"Expression uses a forbidden construct: {type(node).__name__}.")
        if isinstance(node, ast.Name):
            if node.id.startswith("_") or (
                    node.id not in columns and id(node) not in func_nodes):
                raise DataAnalysisError(
                    f"Unknown or forbidden name in expression: {node.id!r}.")
        if isinstance(node, ast.Constant):
            if not isinstance(node.value, (int, float)) or isinstance(node.value, bool):
                raise DataAnalysisError("Only numeric literals are allowed in expressions.")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_CALLS:
                raise DataAnalysisError(
                    "Only abs, min, max and round may be called in expressions.")
            if node.keywords or not 1 <= len(node.args) <= 2:
                raise DataAnalysisError("Expression calls take one or two positional arguments.")
            # FIX24-BACKEND: min(a)/abs(a, 2) passed the shape
            # check then raised a bare TypeError at evaluation.
            if node.func.id in ("abs", "round") \
                    and len(node.args) != 1:
                raise DataAnalysisError(
                    f"{node.func.id}() takes one argument in expressions.")
            if node.func.id in ("min", "max") \
                    and len(node.args) != 2:
                raise DataAnalysisError(
                    f"{node.func.id}() takes two arguments in expressions.")


def _eval_node(node: ast.AST, env: dict[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, env)
    if isinstance(node, ast.Constant):
        # FIX23-BACKEND: a bare 1e999 literal evaluated to inf and
        # was stored as a derived value (only BinOp results were
        # finite-checked).
        try:
            value = float(node.value)
        except OverflowError as exc:
            # FIX24-BACKEND: a several-hundred-digit integer
            # literal overflowed float() as a bare OverflowError.
            raise DataAnalysisError(
                "Expression result is not a finite number in range.") from exc
        if not math.isfinite(value):
            raise DataAnalysisError(
                "Expression result is not a finite number in range.")
        return value
    if isinstance(node, ast.Name):
        value = env.get(node.id)
        if value is None:
            raise DataAnalysisError(f"Column {node.id!r} is empty in this row.")
        return float(value)
    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left, env)
        right = _eval_node(node.right, env)
        if isinstance(node.op, ast.Add):
            result = left + right
        elif isinstance(node.op, ast.Sub):
            result = left - right
        elif isinstance(node.op, ast.Mult):
            result = left * right
        elif isinstance(node.op, ast.Div):
            if right == 0:
                raise DataAnalysisError("Division by zero in expression.")
            result = left / right
        elif isinstance(node.op, ast.FloorDiv):
            if right == 0:
                raise DataAnalysisError("Division by zero in expression.")
            result = left // right
        elif isinstance(node.op, ast.Mod):
            if right == 0:
                raise DataAnalysisError("Division by zero in expression.")
            result = left % right
        elif isinstance(node.op, ast.Pow):
            if abs(right) > 10:
                raise DataAnalysisError("Exponent magnitude above 10 is not allowed.")
            try:
                result = left ** right
            except (OverflowError, ZeroDivisionError) as exc:
                # FIX23-BACKEND: 1e308 ** 10 OverflowError and
                # 0 ** -1 ZeroDivisionError escaped as 500s.
                raise DataAnalysisError(
                    "Expression result is not a finite number "
                    "in range.") from exc
            if isinstance(result, complex):
                # (-1) ** 0.5 — no real answer, plain refusal.
                raise DataAnalysisError(
                    "That power has no real-number answer.")
        else:  # pragma: no cover — node types are allowlisted above
            raise DataAnalysisError("Unsupported operator in expression.")
        if not math.isfinite(result) or abs(result) > MAX_CHART_VALUE:
            raise DataAnalysisError("Expression result is not a finite number in range.")
        return result
    if isinstance(node, ast.UnaryOp):
        value = _eval_node(node.operand, env)
        if isinstance(node.op, ast.USub):
            return -value
        if isinstance(node.op, ast.UAdd):
            return value
        if isinstance(node.op, ast.Not):
            return 0.0 if value else 1.0
        raise DataAnalysisError("Unsupported operator in expression.")  # pragma: no cover
    if isinstance(node, ast.BoolOp):
        # FIX24-BACKEND: short-circuit like the language the
        # expression is written in — "a and 1/0" with a=0 and
        # "1 or 1/0" used to evaluate the dead side and fail.
        for child in node.values:
            value = _eval_node(child, env)
            if isinstance(node.op, ast.And) and not value:
                return 0.0
            if isinstance(node.op, ast.Or) and value:
                return 1.0
        return 1.0 if isinstance(node.op, ast.And) else 0.0
    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, env)
        for op, comparator in zip(node.ops, node.comparators):
            right = _eval_node(comparator, env)
            if isinstance(op, ast.Eq):
                ok = left == right
            elif isinstance(op, ast.NotEq):
                ok = left != right
            elif isinstance(op, ast.Lt):
                ok = left < right
            elif isinstance(op, ast.LtE):
                ok = left <= right
            elif isinstance(op, ast.Gt):
                ok = left > right
            else:
                ok = left >= right
            if not ok:
                return 0.0
            left = right
        return 1.0
    if isinstance(node, ast.IfExp):
        return _eval_node(node.body if _eval_node(node.test, env) else node.orelse, env)
    if isinstance(node, ast.Call):
        func = _ALLOWED_CALLS[node.func.id]  # type: ignore[attr-defined]
        args = [_eval_node(arg, env) for arg in node.args]
        result = float(func(*args))
        if not math.isfinite(result):
            raise DataAnalysisError("Expression result is not a finite number.")
        return result
    raise DataAnalysisError(f"Unsupported expression node: {type(node).__name__}.")  # pragma: no cover


def validate_expression(expression: str, columns: set[str]) -> ast.Expression:
    """Structure-only check: parse + whitelist, without evaluating.

    Returns the parsed tree. Evaluating with a dummy row would falsely
    reject expressions that divide by a column (0 / 0 in the dummy
    row); real division-by-zero surfaces per row when the run executes.
    """
    if not isinstance(expression, str) or not expression.strip():
        raise DataAnalysisError("Expression is empty.")
    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, ValueError, RecursionError) as exc:
        # FIX24-BACKEND: a 5,000-digit literal hits Python's
        # int-conversion limit (ValueError), not SyntaxError.
        raise DataAnalysisError(f"Expression could not be parsed: {exc}") from exc
    _check_expression_tree(tree, columns)
    return tree


def evaluate_expression(expression: str, row: dict[str, float | str | None],
                        columns: set[str]) -> float:
    """Evaluate a whitelisted expression against one row.

    Column values must be numeric (or None, which is an error naming
    the column); text values in arithmetic are rejected.
    """
    tree = validate_expression(expression, columns)
    env: dict[str, float] = {}
    for name, value in row.items():
        if name not in columns:
            continue
        if value is None:
            env[name] = None  # type: ignore[assignment]
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            env[name] = float(value)
        else:
            raise DataAnalysisError(
                f"Column {name!r} holds text, so it cannot be used in an expression.")
    result = _eval_node(tree, env)
    # FIX24-BACKEND: the range cap lived only on BinOp, so a
    # bare column copy / unary / abs() stored 1e308 derived
    # values the next stats step then refused as too large.
    if not math.isfinite(result) or abs(result) > MAX_CHART_VALUE:
        raise DataAnalysisError(
            "Expression result is not a finite number in range.")
    return result


# ---------------------------------------------------------------------------
# Cleaning / transform ops (SG-0702)
# ---------------------------------------------------------------------------

def _canonical(value: float | str | None) -> str:
    if value is None:
        return "\x00"
    return f"{value!r}"


def _apply_trim(dataset: Dataset) -> tuple[Dataset, dict]:
    changed = 0
    rows = []
    for row in dataset.rows:
        new_row = dict(row)
        for name, value in row.items():
            if isinstance(value, str):
                stripped = value.strip()
                if stripped != value:
                    changed += 1
                    new_row[name] = stripped
        rows.append(new_row)
    return Dataset(columns=list(dataset.columns), rows=rows,
                   assumptions=list(dataset.assumptions)), {
        "op": "trim", "cells_changed": changed}


def _apply_dedup(dataset: Dataset) -> tuple[Dataset, dict]:
    seen: set[str] = set()
    rows = []
    removed = 0
    for row in dataset.rows:
        key = "|".join(_canonical(row.get(name)) for name in dataset.column_names)
        if key in seen:
            removed += 1
            continue
        seen.add(key)
        rows.append(dict(row))
    return Dataset(columns=list(dataset.columns), rows=rows,
                   assumptions=list(dataset.assumptions)), {
        "op": "dedup", "rows_removed": removed}


def _apply_drop_empty(dataset: Dataset) -> tuple[Dataset, dict]:
    rows = [dict(row) for row in dataset.rows
            if any(value is not None and value != "" for value in row.values())]
    return Dataset(columns=list(dataset.columns), rows=rows,
                   assumptions=list(dataset.assumptions)), {
        "op": "drop_empty", "rows_removed": dataset.row_count - len(rows)}


def _fill_value(dataset: Dataset, column: str, method: str,
                constant: float | str | None) -> float | str:
    values = [row[column] for row in dataset.rows if row.get(column) is not None]
    if method == "constant":
        if constant is None:
            raise DataAnalysisError("fill_missing with method 'constant' needs a value.")
        # FIX24-BACKEND: True / ["x"] / {"x": 1} constants were
        # stored verbatim (CSV wrote "['x']", "True"), and a
        # NaN/Infinity constant crashed statistics with a bare
        # AttributeError. A constant is a number or text.
        if isinstance(constant, bool) \
                or not isinstance(constant, (int, float, str)):
            raise DataAnalysisError(
                "fill_missing constant must be a number or text.")
        if isinstance(constant, float) \
                and not math.isfinite(constant):
            raise DataAnalysisError(
                "fill_missing constant must be a finite number.")
        return constant
    if not values:
        raise DataAnalysisError(
            f"Cannot fill column {column!r} with {method}: every value is missing.")
    if method in ("mean", "median"):
        numeric = [float(v) for v in values if isinstance(v, (int, float))]
        if len(numeric) != len(values):
            raise DataAnalysisError(
                f"Cannot fill column {column!r} with {method}: it holds text.")
        return statistics.mean(numeric) if method == "mean" else statistics.median(numeric)
    if method == "mode":
        counts: dict[str, int] = {}
        for value in values:
            counts[_canonical(value)] += 1
        mode_key = max(counts, key=lambda key: counts[key])
        for value in values:
            if _canonical(value) == mode_key:
                return value
    raise DataAnalysisError(f"Unknown fill method: {method!r}.")


def _apply_fill_missing(dataset: Dataset, params: dict) -> tuple[Dataset, dict]:
    column = params.get("column")
    method = params.get("method")
    if not isinstance(column, str) or column not in dataset.column_names:
        raise DataAnalysisError(f"fill_missing needs a known column, got {column!r}.")
    if method not in ("mean", "median", "mode", "constant"):
        raise DataAnalysisError(f"fill_missing needs a known method, got {method!r}.")
    fill = _fill_value(dataset, column, method, params.get("value"))
    if method == "constant":
        # FIX24-BACKEND: a text constant in a numeric column was
        # silently excluded from every statistic (the column
        # still claimed numeric), and a numeric constant in a
        # text column mixed types in preview/export. Match the
        # column kind, or refuse plainly.
        kind = dataset.column_kind(column)
        if kind == "numeric" and isinstance(fill, str):
            parsed = _parse_number(fill.strip())
            if parsed is None:
                raise DataAnalysisError(
                    f"Column {column!r} is numeric, so the fill "
                    "value must be a number.")
            fill = parsed
        elif kind == "text" and isinstance(fill, (int, float)):
            fill = str(int(fill)) if float(fill).is_integer() \
                else repr(fill)
    filled = 0
    rows = []
    for row in dataset.rows:
        new_row = dict(row)
        if new_row.get(column) is None:
            new_row[column] = fill
            filled += 1
        rows.append(new_row)
    new_dataset = Dataset(columns=list(dataset.columns), rows=rows,
                          assumptions=list(dataset.assumptions))
    new_dataset.assumptions.append(
        f"Missing values in column {column!r} filled with {method}"
        + (f" ({fill!r})" if method == "constant" else f" ({fill})") + ".")
    return new_dataset, {"op": "fill_missing", "column": column, "method": method,
                         "value": fill, "cells_filled": filled}


def _apply_normalize_numbers(dataset: Dataset) -> tuple[Dataset, dict]:
    changed = 0
    unparseable = 0
    rows = []
    for row in dataset.rows:
        new_row = dict(row)
        for name, value in row.items():
            if not isinstance(value, str):
                continue
            # P51B2-A: go through _parse_number itself — reading
            # only the digits turned "1.5 lakh" into 1.5 and left
            # "(500)" / "-₹200" unnormalised in a mixed column.
            text = value.strip()
            if text.endswith("%"):
                base = _parse_number(text[:-1].strip())
                number = None if base is None else base / 100.0
            else:
                number = _parse_number(text)
            if number is None:
                continue
            new_row[name] = number
            changed += 1
        rows.append(new_row)
    # FIX24-BACKEND: copy the ColumnInfo objects — re-typing a
    # column below mutated the caller's dataset too (shared
    # objects), so the original claimed numeric while its rows
    # still held "$5" text and its stats emptied.
    from dataclasses import replace as _replace  # noqa: PLC0415
    new_dataset = Dataset(
        columns=[_replace(column) for column in dataset.columns],
        rows=rows, assumptions=list(dataset.assumptions))
    if changed:
        new_dataset.assumptions.append(
            "normalize_numbers: currency symbols, thousands separators and '%' "
            "(divided by 100) were parsed into numbers.")
        # A text column whose values are all numbers now is numeric, so
        # later steps (derive, statistics) can use it.
        for column in new_dataset.columns:
            if column.kind != "text":
                continue
            values = [row[column.name] for row in new_dataset.rows
                      if row[column.name] is not None]
            if values and all(isinstance(v, (int, float)) for v in values):
                column.kind = "numeric"
                new_dataset.assumptions.append(
                    f"Column {column.name!r} re-typed numeric after normalisation.")
    return new_dataset, {"op": "normalize_numbers", "cells_changed": changed,
                         "cells_unparseable": unparseable}


def _apply_derive(dataset: Dataset, params: dict) -> tuple[Dataset, dict]:
    column = params.get("column")
    expression = params.get("expression")
    if not isinstance(column, str) or not column.strip():
        raise DataAnalysisError("derive needs a new column name.")
    if column in dataset.column_names:
        raise DataAnalysisError(f"derive column {column!r} already exists.")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_ ]*", column):
        raise DataAnalysisError(f"derive column name {column!r} is not allowed.")
    if not isinstance(expression, str):
        raise DataAnalysisError("derive needs an expression string.")
    numeric_columns = {c.name for c in dataset.columns if c.kind == "numeric"}
    # Structure-only fast fail: a bad expression is rejected before any
    # row is computed (evaluation happens per row below).
    validate_expression(expression, numeric_columns)
    rows = []
    for index, row in enumerate(dataset.rows, start=2):
        try:
            value = evaluate_expression(expression, row, numeric_columns)
        except DataAnalysisError as exc:
            raise DataAnalysisError(f"Row {index}: {exc}") from exc
        new_row = dict(row)
        new_row[column] = value
        rows.append(new_row)
    columns = list(dataset.columns) + [ColumnInfo(name=column, kind="numeric")]
    new_dataset = Dataset(columns=columns, rows=rows, assumptions=list(dataset.assumptions))
    new_dataset.assumptions.append(
        f"Derived column {column!r} computed as {expression!r} (sandboxed expression).")
    return new_dataset, {"op": "derive", "column": column, "expression": expression,
                         "rows_computed": len(rows)}


def apply_ops(dataset: Dataset, ops: list[dict]) -> tuple[Dataset, list[dict]]:
    """Apply cleaning/transform ops in order; returns (dataset, op reports)."""
    if not isinstance(ops, list):
        raise DataAnalysisError("ops must be a list.")
    current = dataset
    reports: list[dict] = []
    for op in ops:
        if not isinstance(op, dict) or not isinstance(op.get("op"), str):
            raise DataAnalysisError("Each op needs an 'op' name.")
        name = op["op"]
        if name == "trim":
            current, report = _apply_trim(current)
        elif name == "dedup":
            current, report = _apply_dedup(current)
        elif name == "drop_empty":
            current, report = _apply_drop_empty(current)
        elif name == "fill_missing":
            current, report = _apply_fill_missing(current, op)
        elif name == "normalize_numbers":
            current, report = _apply_normalize_numbers(current)
        elif name == "derive":
            current, report = _apply_derive(current, op)
        else:
            raise DataAnalysisError(f"Unknown op: {name!r}.")
        reports.append(report)
    return current, reports


# ---------------------------------------------------------------------------
# Statistics + calculation verification (SG-0703)
# ---------------------------------------------------------------------------

def compute_stats(dataset: Dataset) -> dict:
    columns: dict[str, dict] = {}
    for column in dataset.columns:
        if column.kind != "numeric":
            continue
        values = dataset.numeric_values(column.name)
        if not values:
            columns[column.name] = {"count": 0, "mean": None, "median": None,
                                    "stdev": None, "min": None, "max": None, "sum": None}
            continue
        try:
            stats = {
                "count": len(values),
                "mean": statistics.mean(values),
                "median": statistics.median(values),
                "stdev": statistics.stdev(values)
                if len(values) >= 2 else 0.0,
                "min": min(values),
                "max": max(values),
                "sum": sum(values),
            }
        except (OverflowError, statistics.StatisticsError) as exc:
            # FIX23-BACKEND: 1e308-scale values overflowed stdev
            # (OverflowError) out of the plain-error contract.
            raise DataAnalysisError(
                f"Column {column.name!r} holds numbers too large "
                "to summarise — check the values.") from exc
        if not all(math.isfinite(v) for v in stats.values()
                   if isinstance(v, float)):
            raise DataAnalysisError(
                f"Column {column.name!r} holds numbers too large "
                "to summarise — check the values.")
        columns[column.name] = stats
    numeric_names = [name for name, stats in columns.items() if stats["count"] >= 2]
    correlations: list[dict] = []
    for i, first in enumerate(numeric_names):
        for second in numeric_names[i + 1:]:
            pairs = [(row[first], row[second]) for row in dataset.rows
                     if isinstance(row.get(first), (int, float))
                     and isinstance(row.get(second), (int, float))]
            if len(pairs) < 2:
                continue
            xs = [pair[0] for pair in pairs]
            ys = [pair[1] for pair in pairs]
            mean_x = statistics.mean(xs)
            mean_y = statistics.mean(ys)
            try:
                denom = math.sqrt(sum((x - mean_x) ** 2 for x in xs)
                                  * sum((y - mean_y) ** 2 for y in ys))
                value = None
                if denom and math.isfinite(denom):
                    value = sum((x - mean_x) * (y - mean_y)
                                for x, y in pairs) / denom
                    if not math.isfinite(value):
                        value = None
            except OverflowError:
                # FIX23-BACKEND: squared 1e308-scale deviations
                # overflow; correlation is honestly unknown (None,
                # the existing no-correlation shape), not a 500/NaN.
                value = None
            correlations.append({"x": first, "y": second, "value": value})
            if len(correlations) >= 5:
                break
        if len(correlations) >= 5:
            break
    return {"columns": columns, "correlations": correlations}


def verify_claim(dataset: Dataset, claim: dict) -> dict:
    """Recompute a claimed aggregate and report match/mismatch (SG-0703)."""
    column = claim.get("column")
    operation = claim.get("operation")
    claimed = claim.get("value")
    tolerance = claim.get("tolerance", 1e-6)
    if column not in dataset.column_names:
        raise DataAnalysisError(f"verify_claim needs a known column, got {column!r}.")
    if operation not in STAT_OPS:
        raise DataAnalysisError(f"verify_claim needs a known operation, got {operation!r}.")
    if not isinstance(claimed, (int, float)) or isinstance(claimed, bool) \
            or not math.isfinite(claimed):
        raise DataAnalysisError("verify_claim needs a numeric claimed value.")
    # FIX23-BACKEND: tolerance=inf made every claim "match", and
    # NaN claimed/tolerance echoed non-JSON values in the answer.
    if not isinstance(tolerance, (int, float)) \
            or isinstance(tolerance, bool) \
            or not math.isfinite(tolerance) or tolerance < 0:
        raise DataAnalysisError("verify_claim tolerance must be a non-negative number.")
    values = dataset.numeric_values(column)
    if operation == "count":
        # Count counts rows with a value, of any type — not just numbers.
        recomputed: float = float(
            sum(1 for row in dataset.rows if row.get(column) is not None))
    elif not values:
        raise DataAnalysisError(f"Column {column!r} has no numeric values to verify.")
    elif operation == "mean":
        recomputed = statistics.mean(values)
    elif operation == "median":
        recomputed = statistics.median(values)
    elif operation == "min":
        recomputed = min(values)
    elif operation == "max":
        recomputed = max(values)
    else:
        recomputed = sum(values)
    if not math.isfinite(recomputed):
        raise DataAnalysisError(
            f"Column {column!r} holds numbers too large to verify "
            "— check the values.")
    return {"column": column, "operation": operation, "claimed": claimed,
            "recomputed": recomputed, "tolerance": tolerance,
            "match": abs(recomputed - claimed) <= tolerance}


# ---------------------------------------------------------------------------
# Automatic chart selection (SG-0704)
# ---------------------------------------------------------------------------

def _parse_date(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    text = value.strip().translate(
        {0x0966 + i: str(i) for i in range(10)})
    # P51B11-B: ordinal/comma forms ("15th Aug 2026",
    # "Aug 15th, 2026", "15 August, 2026") charted as
    # categories in file order, not as a date line.
    text = re.sub(r"(\d{1,2})(?:st|nd|rd|th)\b", r"\1", text,
                  flags=re.IGNORECASE)
    text = re.sub(r"([A-Za-z]{3,9}),\s+(\d{4})$", r"\1 \2", text)
    # P51B17-B: "15 sept 2026" charted as categories while
    # "15 sep 2026" made a date line and documents/sheet
    # read both — strptime's %b does not know "sept".
    text = re.sub(r"\bsept\b", "sep", text, flags=re.IGNORECASE)
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    hindi = _HINDI_DATE_RE.match(text)
    if hindi:
        if hindi.group(1):
            day, month_word, year = (hindi.group(1), hindi.group(2),
                                     hindi.group(3))
        else:
            month_word, day, year = (hindi.group(4), hindi.group(5),
                                     hindi.group(6))
        month = _HINDI_MONTH_NUMBERS.get(month_word.lower())
        if month:
            try:
                return datetime(int(year), month, int(day))
            except ValueError:
                return None
    # P51B16-B: the day said in words ("pandrah agast 2026",
    # "पंद्रह अगस्त 2026", "fifteen August 2026") charted as
    # categories in file order while the digit twins made a
    # date line. Impossible word-days still refuse.
    # Both shapes are tried: "August fifteen 2026" also
    # matches the day-first shape with the month as the
    # would-be day word, which then fails to read.
    word_day = None
    for shape in (r"(.+?)[\s\-]+(\S+?),?[\s\-]+(\d{4})",
                  r"(\S+)\s+(.+?),?\s+(\d{4})"):
        candidate = re.fullmatch(shape, text)
        if candidate:
            if shape.startswith("(.+?)"):
                parts = (candidate.group(1), candidate.group(2),
                         candidate.group(3))
            else:
                parts = (candidate.group(2), candidate.group(1),
                         candidate.group(3))
            if _word_number(parts[0].strip()) is not None:
                word_day = parts
                break
    if word_day:
        day_text, month_word, year = word_day
        month = _HINDI_MONTH_NUMBERS.get(month_word.lower())
        if month is None:
            month = {
                "jan": 1, "january": 1, "feb": 2, "february": 2,
                "mar": 3, "march": 3, "apr": 4, "april": 4,
                "may": 5, "jun": 6, "june": 6, "jul": 7,
                "july": 7, "aug": 8, "august": 8, "sep": 9,
                "sept": 9, "september": 9, "oct": 10,
                "october": 10, "nov": 11, "november": 11,
                "dec": 12, "december": 12}.get(
                    month_word.lower().rstrip("."))
        day_value = _word_number(day_text.strip())
        if month and day_value is not None \
                and 1 <= day_value <= 31:
            try:
                return datetime(int(year), month, int(day_value))
            except ValueError:
                return None
    return None


def _is_date_like(values: list) -> bool:
    text = [v for v in values if v is not None]
    return bool(text) and all(_parse_date(v) is not None for v in text)


def recommend_chart(dataset: Dataset) -> dict:
    """Deterministic bar/line recommendation from the data shape.

    The existing renderer supports bar and line only, so scatter is
    never recommended. Returns {kind, reason, chart} where chart is a
    payload for the existing renderDataChart (or None when no numeric
    column exists).
    """
    numeric = [c.name for c in dataset.columns if c.kind == "numeric"]
    text = [c.name for c in dataset.columns if c.kind == "text"]
    if not numeric:
        return {"kind": None, "reason": "No numeric column to chart.",
                "chart": None}
    first_numeric = numeric[0]
    # P51B6-B: title used columns[0] even when that was the
    # numeric column itself ("a by a") or a third column; the
    # title must name the label/date column actually plotted.
    title = f"{first_numeric} by {text[0] if text else 'row'}"
    if text and _is_date_like([row[text[0]] for row in dataset.rows]):
        # P51B2-A: a line chart in sheet order zig-zags when rows
        # are newest-first (the common export); plot in date order.
        dated = sorted(
            (row for row in dataset.rows
             if row.get(first_numeric) is not None),
            key=lambda row: _parse_date(row[text[0]]) or datetime.min)
        rows = [{"label": str(row[text[0]]), "value": row[first_numeric]}
                for row in dated[:MAX_CHART_ROWS]]
        return {"kind": "line",
                "reason": f"Column {text[0]!r} holds dates and {first_numeric!r} "
                          "is numeric, so values are plotted in order as a line.",
                "chart": {"title": title, "kind": "line", "rows": rows}}
    if len(numeric) >= 2:
        xs = dataset.numeric_values(numeric[0])
        if len(xs) >= 2 and all(xs[i] < xs[i + 1] for i in range(len(xs) - 1)):
            y_col = numeric[1]
            rows = [{"label": str(row[numeric[0]]), "value": row[y_col]}
                    for row in dataset.rows[:MAX_CHART_ROWS]
                    if row.get(y_col) is not None]
            return {"kind": "line",
                    "reason": f"Column {numeric[0]!r} increases monotonically, "
                              f"so {y_col!r} is plotted against it as a line.",
                    "chart": {"title": f"{y_col} by {numeric[0]}",
                              "kind": "line", "rows": rows}}
    if text:
        label_col = text[0]
        rows = [{"label": str(row[label_col]), "value": row[first_numeric]}
                for row in dataset.rows[:MAX_CHART_ROWS]
                if row.get(first_numeric) is not None and row.get(label_col) is not None]
        return {"kind": "bar",
                "reason": f"Column {label_col!r} holds categories and {first_numeric!r} "
                          "is numeric, so values are compared as a bar chart.",
                "chart": {"title": title, "kind": "bar", "rows": rows}}
    rows = [{"label": f"Row {index + 1}", "value": row[first_numeric]}
            for index, row in enumerate(dataset.rows[:MAX_CHART_ROWS])
            if row.get(first_numeric) is not None]
    return {"kind": "bar",
            "reason": f"No category column exists, so the first {MAX_CHART_ROWS} values of "
                      f"{first_numeric!r} are compared as a bar chart.",
            "chart": {"title": title, "kind": "bar", "rows": rows}}


# ---------------------------------------------------------------------------
# Stepwise execution + report (SG-0706–SG-0710)
# ---------------------------------------------------------------------------

STEP_NAMES = ("preview", "cleaning", "statistics", "chart", "report")


def validate_spec(spec: dict) -> dict:
    """Validate a run spec; returns a normalised copy."""
    if not isinstance(spec, dict):
        raise DataAnalysisError("Run spec must be an object.")
    ops = spec.get("ops", [])
    if not isinstance(ops, list):
        raise DataAnalysisError("ops must be a list.")
    for op in ops:
        if not isinstance(op, dict) or op.get("op") not in (
                *CLEAN_OPS, "derive"):
            raise DataAnalysisError(f"Unknown op in spec: {op!r}.")
    claim = spec.get("claim")
    if claim is not None and not isinstance(claim, dict):
        raise DataAnalysisError("claim must be an object.")
    return {"ops": ops, "claim": claim}


def result_hash(result: dict) -> str:
    canonical = json.dumps(result, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_report(dataset_name: str, dataset: Dataset, before_rows: int,
                 op_reports: list[dict], stats: dict, claim_result: dict | None,
                 chart: dict, method: list[str], assumptions: list[str]) -> str:
    lines = [f"# Data analysis — {dataset_name}", "",
             f"Rows before cleaning: {before_rows}; rows after cleaning: {dataset.row_count}.",
             "", "## Method"]
    if method:
        lines.extend(f"- {step}" for step in method)
    else:
        lines.append("- No operations.")
    lines += ["", "## Assumptions"]
    lines.extend(f"- {assumption}" for assumption in assumptions)
    lines += ["", "## Statistics"]
    if not stats["columns"]:
        lines.append("No numeric columns.")
    for name, values in stats["columns"].items():
        if values["count"] == 0:
            lines.append(f"- {name}: no numeric values.")
            continue
        lines.append(
            f"- {name}: count {values['count']}, mean {values['mean']:.4f}, "
            f"median {values['median']:.4f}, stdev {values['stdev']:.4f}, "
            f"min {values['min']}, max {values['max']}, sum {values['sum']:.4f}.")
    for corr in stats["correlations"]:
        value = "undefined (constant column)" if corr["value"] is None else f"{corr['value']:.4f}"
        lines.append(f"- Correlation {corr['x']} / {corr['y']}: {value}.")
    if claim_result is not None:
        verdict = "MATCH" if claim_result["match"] else "MISMATCH"
        lines += ["", "## Calculation verification",
                  f"- Claimed {claim_result['operation']} of {claim_result['column']!r} "
                  f"is {claim_result['claimed']}; recomputed {claim_result['recomputed']} "
                  f"(tolerance {claim_result['tolerance']}): **{verdict}**."]
    lines += ["", "## Chart",
              f"- Recommended chart: {chart['kind'] or 'none'} — {chart['reason']}"]
    if op_reports:
        lines += ["", "## Cleaning"]
        lines.extend(f"- {report['op']}: " + ", ".join(
            f"{key} {value}" for key, value in report.items() if key != "op")
            for report in op_reports)
    return "\n".join(lines) + "\n"


def run_steps(dataset: Dataset, spec: dict, dataset_name: str = "dataset",
              source_sha256: str = ""):
    """Yield stepwise run events in order (SG-0710 live updates).

    Each event is {"step": name, "status": "running" | "done", ...}.
    A "running" event opens each step and a "done" event closes it
    with its partial result, so a poll can observe a run mid-flight.
    The final "report" done event's result holds the full run result.
    """
    spec = validate_spec(spec)
    method = [f"{op['op']}" + "".join(
        f" {key}={value}" for key, value in op.items() if key != "op")
        for op in spec["ops"]]
    if spec.get("claim") is not None:
        method.append(f"verify_claim {spec['claim'].get('operation')} "
                      f"of {spec['claim'].get('column')!r}")
    yield {"step": "preview", "status": "running"}
    yield {"step": "preview", "status": "done", "result": preview(dataset)}
    yield {"step": "cleaning", "status": "running"}
    before_rows = dataset.row_count
    transformed, op_reports = apply_ops(dataset, spec["ops"])
    yield {"step": "cleaning", "status": "done",
           "result": {"before_rows": before_rows, "after_rows": transformed.row_count,
                      "op_reports": op_reports,
                      "sample_rows": [dict(row) for row in transformed.rows[:PREVIEW_ROWS]]}}
    yield {"step": "statistics", "status": "running"}
    stats = compute_stats(transformed)
    claim_result = (verify_claim(transformed, spec["claim"])
                    if spec.get("claim") is not None else None)
    yield {"step": "statistics", "status": "done",
           "result": {"stats": stats, "claim": claim_result}}
    yield {"step": "chart", "status": "running"}
    chart = recommend_chart(transformed)
    yield {"step": "chart", "status": "done", "result": {"chart": chart}}
    yield {"step": "report", "status": "running"}
    assumptions = list(transformed.assumptions)
    report = build_report(dataset_name, transformed, before_rows, op_reports,
                          stats, claim_result, chart, method, assumptions)
    result = {
        "dataset_sha256": source_sha256,
        "method": method,
        "assumptions": assumptions,
        "before_rows": before_rows,
        "after_rows": transformed.row_count,
        "op_reports": op_reports,
        "stats": stats,
        "claim": claim_result,
        "chart": chart,
        "report": report,
        "transformed_csv": to_csv(transformed),
        "transformed_rows": [dict(row) for row in transformed.rows],
    }
    result["result_sha256"] = result_hash(
        {key: result[key] for key in
         ("transformed_rows", "stats", "chart", "claim", "op_reports")})
    yield {"step": "report", "status": "done", "result": result}


def execute(dataset: Dataset, spec: dict, dataset_name: str = "dataset",
            source_sha256: str = "") -> tuple[dict, dict]:
    """Run all steps to completion; returns (partials, final result)."""
    partials: dict[str, dict] = {}
    result: dict = {}
    for event in run_steps(dataset, spec, dataset_name, source_sha256):
        if event["status"] != "done":
            continue
        partials[event["step"]] = event["result"]
        if event["step"] == "report":
            result = event["result"]
    return partials, result
