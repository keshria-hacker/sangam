"""document_capability.py — deterministic document capability (SG-0316–SG-0328).

Provider-free by design (decision D-DOC-1): summarization is extractive
(TF-scored sentences), structured extraction is schema + regex, comparison
is difflib, and reports are assembled from those pieces. Nothing here calls
an LLM, so no live-provider acceptance is needed; summary *quality* is
fixture-verified only. Large documents are processed in bounded chunks
(decision D-DOC-4); provenance is section headings + PDF page numbers
(decision D-DOC-2).
"""
from __future__ import annotations

import os
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

MAX_DOCUMENT_CHARS = 2_000_000
PROCESS_CHUNK_CHARS = 200_000
MAX_SUMMARY_SENTENCES = 8
MAX_COMPARE_ITEMS = 50
MAX_FIELDS = 50
# P18-PERF: char-level SequenceMatcher.ratio() is super-quadratic on
# real text (measured 20 KB docs 0.88 s CPU, 100 KB docs >60 s), yet
# the size cap allows 2M chars — comparing two ordinary long documents
# hung the request. Small pairs keep the exact char ratio; larger
# pairs use word-3-gram Dice (linear, order-aware: an edited sentence
# loses only its own shingles). SANGAM_DOC_COMPARE_EXACT=1 forces the
# old exact path at any size (kill switch / A-B measurement).
_EXACT_SIMILARITY_MAX_CHARS = 16_000
# P19-PERF: a "sentence" with no sentence breaks (log dump, minified
# text, heading lines) could be the whole 2M-char document. That made
# summarize() recurse without shrinking (each chunk summarised to
# itself — a hang), returned 190k-char "summaries", and produced
# 637k-char synthesis answers. Sentence pieces are capped at a word
# boundary (hard split for a single giant token); pieces stay verbatim
# substrings modulo the whitespace normalisation _sentences already did.
MAX_SENTENCE_CHARS = 2_000
# Section-overlap exact scoring costs sum_w dfA(w)*dfB(w) increments;
# above this budget the bounded candidate method is used and stated
# (section_overlap_method), mirroring similarity_method. Measured:
# 4,000 sections sharing common words = 7.67 s CPU exact.
_OVERLAP_EXACT_WORK_BUDGET = 4_000_000
_OVERLAP_RARE_DF = 32
MAX_SECTION_OVERLAP_ROWS = 1_000
MAX_KEY_FACTS_PER_KIND = 100

_STOPWORDS = frozenset("""
a an the and or but if then else for of to in on at by with from as is are was were be been
being it its this that these those there here what when where which who whom how why not no
yes do does did done have has had can could will would shall should may might must i you he
she we they them his her their our your my me him us
""".split()) | frozenset("""
# P51B7-C: Hindi function/question words were content words, so a
# Hindi synthesis question matched any sentence containing है and
# cited irrelevant sentences; Hindi summaries scored them too.
क्या है हैं था थी थे होगा होगी कैसे कब कहाँ कहां क्यों कौन किस किसे किसका किसकी किसके
का की के में पर से को और या भी ही नहीं न यह वह ये वे इस उस इन उन एक कोई कुछ
करता करती करते किया कीजिए बताओ बताइए मुझे मेरा मेरी मेरे हम तुम आप वहाँ यहाँ
होता होती होते रहा रही रहे गया गई गए
""".split())

_SUMMARY_LENGTHS = {"short": 3, "medium": 5, "long": 8}

# Lookbehind anchors the match at the local-part run start (P17-PERF
# redaction fix; this copy was missed): without it a long run with no
# "@" backtracks quadratically (50k chars = 2.9 s). Same matches.
_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_HINDI_MONTHS = (
    r"जनवरी|फ़रवरी|फरवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|"
    r"सितंबर|सितम्बर|अक्टूबर|अक्तूबर|नवंबर|नवम्बर|दिसंबर|दिसम्बर")
_EN_MONTHS = (
    r"(?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December|Jan|Feb|Mar|Apr|Jun|"
    r"Jul|Aug|Sept|Sep|Oct|Nov|Dec)\.?")
# P51B13-B: Hinglish month spellings ("15 janvari 2026",
# "15 sitambar 2026"), lowercase English months ("15 january
# 2026" — how people type) and the dash form ("15-जनवरी-2026")
# extracted as nothing while Analyze and the sheet read the
# lowercase/dash forms and the capitalised twins worked here.
_HINGLISH_MONTHS = (
    r"janvari|farvari|maarch|aprail|mai|julai|agast|"
    r"sitambar|sitamber|aktubar|navambar|disambar")
# P51B16-B: the day said in words — "pandrah agast 2026",
# "पंद्रह अगस्त 2026", "fifteen August 2026", "iktis
# disambar 2026" — extracted as nothing in documents,
# charted as categories in Analyze and #VALUE! in the
# sheet, while the digit twins worked everywhere. A Hindi
# form/speech states the date this way. Day words only
# (1-31); the year stays digits, as in the digit forms.
_DAY_WORD_VALUES = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20,
    "thirty": 30,
    "ek": 1, "do": 2, "teen": 3, "chaar": 4, "char": 4,
    "paanch": 5, "panch": 5, "chhah": 6, "chhe": 6,
    "saat": 7, "aath": 8, "nau": 9, "das": 10, "gyarah": 11,
    "barah": 12, "terah": 13, "chaudah": 14, "pandrah": 15,
    "solah": 16, "satrah": 17, "atharah": 18, "unnis": 19,
    "bees": 20, "ikkis": 21, "baais": 22, "teis": 23,
    "chaubis": 24, "pachchis": 25, "chhabbis": 26,
    "sattais": 27, "atthais": 28, "untis": 29, "tees": 30,
    "iktis": 31,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पाँच": 5,
    "पांच": 5, "छह": 6, "सात": 7, "आठ": 8, "नौ": 9,
    "दस": 10, "ग्यारह": 11, "बारह": 12, "तेरह": 13,
    "चौदह": 14, "पंद्रह": 15, "सोलह": 16, "सत्रह": 17,
    "अठारह": 18, "उन्नीस": 19, "बीस": 20, "इक्कीस": 21,
    "बाईस": 22, "तेईस": 23, "चौबीस": 24, "पच्चीस": 25,
    "छब्बीस": 26, "सत्ताईस": 27, "अट्ठाईस": 28,
    "उनतीस": 29, "तीस": 30, "इकतीस": 31}
_DAY_WORD = (
    r"(?:(?:twenty|thirty)[\s\-](?:one|two|three|four|five|"
    r"six|seven|eight|nine)|"
    + "|".join(sorted(_DAY_WORD_VALUES, key=len, reverse=True))
    + r")")
_DATE_RE = re.compile(
    # P51B16-B: "2026/08/15" (ISO order, slash form)
    # extracted as nothing / charted as categories while
    # the sheet read it and "2026-08-15" worked.
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{4}[/.]\d{1,2}[/.]\d{1,2}"
    r"|\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}|"
    # P51B11-B: abbreviated/ordinal month dates ("15 Aug 2026",
    # "15th August 2026", "Aug 15th, 2026") and the Indian
    # dash/dot forms ("15-08-2026") extracted as nothing while
    # Analyze and the sheet already read them; a comma after
    # the Hindi month ("15 अगस्त, 2026") likewise.
    # P51B17-B: "15/Aug/2026" (the slash form of the bank
    # date) extracted as nothing in documents, charted as
    # categories in Analyze and #VALUE! in the sheet, while
    # "15-Aug-2026" worked everywhere.
    # P51B18-B: month-first dash ("Aug-15-2026") and ISO
    # dot ("2026.08.15") extracted as nothing while the
    # day-first/space twins worked everywhere.
    + _EN_MONTHS + r"[\s/\-]+\d{1,2}(?:st|nd|rd|th)?,?[\s/\-]+\d{4}"
    r"|\d{1,2}(?:st|nd|rd|th)?[\s\-/]" + _EN_MONTHS
    + r",?[\s\-/]\d{4}"
    # P51B5-B: a Hindi date ("15 अगस्त 2026") extracted as
    # nothing while its English twin worked.
    # P51B15-B: the ordinal on a Hindi/Hinglish month date
    # ("15th agast 2026", "15th अगस्त 2026", "agast 15th
    # 2026") extracted as nothing while Analyze and the
    # sheet already read it and "15th August 2026" worked.
    r"|\d{1,2}(?:st|nd|rd|th)?[\s\-/]+(?:" + _HINDI_MONTHS
    + r"|" + _HINGLISH_MONTHS + r"),?[\s\-/]+\d{4}"
    r"|(?:" + _HINDI_MONTHS + r"|" + _HINGLISH_MONTHS
    + r")[\s/\-]+\d{1,2}(?:st|nd|rd|th)?,?[\s/\-]+\d{4}"
    # P51B16-B: day in words (see _DAY_WORD_VALUES).
    r"|" + _DAY_WORD + r"[\s\-]+(?:" + _EN_MONTHS
    + r"|" + _HINDI_MONTHS + r"|" + _HINGLISH_MONTHS
    + r"),?[\s\-]+\d{4}"
    r"|(?:" + _EN_MONTHS + r"|" + _HINDI_MONTHS
    + r"|" + _HINGLISH_MONTHS + r")\s+" + _DAY_WORD
    + r",?\s+\d{4})\b",
    re.IGNORECASE
)
# P51B7-C: the shape alone extracted impossible calendar dates
# ("31/02/2026", "2026-13-45", "31 फरवरी 2026") as real dates, and a
# structured date field returned them. A date must exist.
_MONTH_NUMBERS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5,
    "june": 6, "july": 7, "august": 8, "september": 9, "october": 10,
    "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7,
    "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11,
    "dec": 12,
    "जनवरी": 1, "फ़रवरी": 2, "फरवरी": 2, "मार्च": 3, "अप्रैल": 4,
    "मई": 5, "जून": 6, "जुलाई": 7, "अगस्त": 8, "सितंबर": 9,
    "सितम्बर": 9, "अक्टूबर": 10, "अक्तूबर": 10, "नवंबर": 11,
    "नवम्बर": 11, "दिसंबर": 12, "दिसम्बर": 12,
    "janvari": 1, "farvari": 2, "maarch": 3, "aprail": 4,
    "mai": 5, "julai": 7, "agast": 8, "sitambar": 9,
    "sitamber": 9, "aktubar": 10, "navambar": 11,
    "disambar": 12,
}
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def _is_real_date(value: str) -> bool:
    text = value.translate(_DEVANAGARI_DIGITS)
    numbers = [int(n) for n in re.findall(r"\d+", text)]
    month_word = next((m for word, m in _MONTH_NUMBERS.items()
                       if word in text.lower()), None)
    if month_word is not None:
        if len(numbers) == 2:
            day, year = numbers
        elif len(numbers) == 1:
            # P51B16-B: day in words ("pandrah agast 2026");
            # only the year is digits. Impossible word-days
            # ("iktis farvari 2026") still refuse below.
            year = numbers[0]
            lowered = text.lower()
            compound = re.search(
                r"\b(twenty|thirty)[\s\-](one|two|three|four|"
                r"five|six|seven|eight|nine)\b", lowered)
            if compound:
                day = (_DAY_WORD_VALUES[compound.group(1)]
                       + _DAY_WORD_VALUES[compound.group(2)])
            else:
                day = next(
                    (value for word, value in
                     sorted(_DAY_WORD_VALUES.items(),
                            key=lambda item: -len(item[0]))
                     if re.search(
                         r"(?<![A-Za-z])" + re.escape(word)
                         + r"(?![A-Za-z])", lowered)), None)
            if day is None:
                return False
        else:
            return False
        month = month_word
    elif re.fullmatch(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}", text):
        year, month, day = numbers
    elif len(numbers) == 3:  # d/m/Y, the Indian order
        day, month, year = numbers
    else:
        return False
    try:
        from datetime import date as _date

        _date(year, month, day)
    except ValueError:
        return False
    return True


def _valid_dates(text: str) -> list[str]:
    """Date-shaped matches that are real calendar dates, in order."""
    return [m.group(0) for m in _DATE_RE.finditer(text or "")
            if _is_real_date(m.group(0))]
# P51B4-B: money was $/£/€ only — ₹1,00,000, Rs 2,500 and
# 1.5 lakh extracted as nothing, and "10% है" missed because \b
# after % needs a word character next. Indian money is first-class.
# P51B5-B: "rs 500" / "RS500" (how people actually type it) missed,
# and "Rs.500," / "$5," kept the sentence comma as part of the
# amount. Case-insensitive currency words; an amount ends in a
# digit, never a comma.
# P51B79-B: ".5 lakh" extracted as "5 lakh" (ten times the
# amount stated) and ".5 rupees" as "5 rupees".
_AMOUNT = r"(?:\d(?:[\d,]*\d)?(?:\.\d{1,2})?|\.\d{1,2})"
# P51B9-B: Hindi-script money ("500 रुपये", "1 लाख रुपये",
# "10 हजार", "रु. 500") extracted as nothing while the English/
# Hinglish twins worked — digit forms were never named here
# (only Hindi word numbers were, below). रुपए is the other
# common spelling of रुपये.
# P51B77-B: arab..shankh and million/billion/trillion were
# missing here, so "₹1 arab" / "₹1 million" truncated to
# "₹1" (a smaller amount than stated) and "1 million
# rupees" / "एक अरब रुपये" extracted as nothing, while
# Analyze/the sheet/instant counted them.
_HINDI_SCALE = r"(?:लाख|करोड़|अरब|खरब|नील|पद्म|शंख|हजार|हज़ार)"
# P51B11-B: रूपये/रूपए (the other common spelling) missed.
_HINDI_RUPEE = r"(?:रुपये|रुपए|रुपया|रूपये|रूपए)"
# P51B12-B: roman "500 rupaye" / "rupaye 500" extracted as
# nothing while "500 rupees" / "500 रुपये" worked, and paise
# amounts ("500 paise", "50 पैसे", "500 rupees 50 paise" —
# which kept only the rupee part) were invisible/truncated.
_ROMAN_RUPEE = r"(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay)"
_PAISE = r"(?:paise|paisa|पैसे|पैसा)"
_MONEY_RE = re.compile(
    r"(?<![0-9A-Za-z.])" + _AMOUNT + r"\s?(?:" + _ROMAN_RUPEE + r"|"
    + _HINDI_RUPEE + r")\s+" + _AMOUNT + r"\s?" + _PAISE +
    r"|(?<![0-9A-Za-z.])" + _AMOUNT + r"\s?" + _PAISE +
    # P51B15-B: "₹1.5 hazaar" / "Rs 2 thousand" / "₹2
    # thousand rupees" truncated to "₹1.5" / "Rs 2" / "₹2" —
    # a smaller amount than stated — while Analyze read the
    # hazaar form and "Rs 2 lakh" counted whole.
    # P51B16-B: "₹10k" / "Rs 10k" truncated to "₹10" / "Rs
    # 10" and "10k rupees" / "500 Rs" extracted as nothing,
    # while Analyze/the sheet read "500 Rs" and a bare "10k"
    # stays unguessed (short-suffix rule). The letter guard
    # also stops "₹10kg" (a weight) reading as "₹10" money.
    r"|(?:\$|£|€|₹|\b(?:USD|INR|Rs)\.?\s?)\s?" + _AMOUNT +
    r"(?:\s?(?:lakh|lakhs|crore|crores|arab|kharab|neel|padma|shankh|millions?|billions?|trillions?|hazaar|hazar|thousand|hundred|k)"
    r"(?:\s?(?:" + _ROMAN_RUPEE + r"|INR))?"
    r"|\s?" + _HINDI_SCALE + r"(?:\s?" + _HINDI_RUPEE + r")?"
    r"|\s?" + _HINDI_RUPEE + r")?(?:\s*/-)?"
    r"(?:\s*(?:only|matra|मात्र))?(?![A-Za-z0-9])"
    r"|(?<![0-9A-Za-z.])" + _AMOUNT + r"\s?(?:USD|EUR|GBP|INR|Rs\.?|" + _ROMAN_RUPEE
    + r"|dollars?|euros?|pounds?)(?:\s*/-)?"
    r"(?:\s*(?:only|matra|मात्र))?(?![A-Za-z0-9])"
    r"|(?<![0-9A-Za-z.])" + _AMOUNT + r"\s?k\s+(?:" + _ROMAN_RUPEE
    + r"|INR|" + _HINDI_RUPEE + r")\b"
    # P51B14-B: "1.5 hazaar rupaye" extracted as nothing
    # while "1.5 lakh" / "1.5 हजार" counted.
    # P51B16-B: "1.5 lakh INR" kept only "1.5 lakh" here and
    # typed text / #VALUE! in Analyze/the sheet, while
    # "INR 1.5 lakh" counted whole everywhere.
    r"|(?<![0-9A-Za-z.])(?:\d+(?:\.\d+)?|\.\d+)\s?(?:lakh|lakhs|crore|crores|arab|kharab|neel|padma|shankh|hazaar|hazar)"
    r"(?:\s?(?:" + _ROMAN_RUPEE + r"|INR|dollars?|euros?|pounds?))?"
    r"(?:\s*/-)?(?![A-Za-z0-9])"
    # million/billion/trillion are plain quantities too
    # ("2 million people"), so those need a currency word.
    r"|(?<![0-9A-Za-z.])(?:\d+(?:\.\d+)?|\.\d+)\s?(?:millions?|billions?|trillions?)\s"
    r"(?:" + _ROMAN_RUPEE + r"|INR|dollars?|euros?|pounds?)"
    r"(?:\s*/-)?(?![A-Za-z0-9])"
    # thousand/hundred are plain quantities too ("5 hundred
    # people"), so those need the rupee word.
    r"|(?<![0-9A-Za-z.])(?:\d+(?:\.\d+)?|\.\d+)\s?(?:thousand|hundred)\s" + _ROMAN_RUPEE
    + r"(?:\s*/-)?(?![A-Za-z0-9])"
    r"|रु\.?\s?" + _AMOUNT +
    r"(?:\s?" + _HINDI_SCALE + r")?(?:\s?" + _HINDI_RUPEE + r")?"
    r"|" + _AMOUNT + r"\s?" + _HINDI_SCALE +
    r"(?:\s?" + _HINDI_RUPEE + r")?"
    r"|" + _AMOUNT + r"\s?(?:" + _HINDI_RUPEE
    + r"|रु\.)(?:\s+(?:मात्र|only))?"
    # P51B10-B: the invoice form "500/-" / "रुपये 500/-" /
    # "1,00,000/-" extracted as nothing, while Analyze and the
    # sheet already read it as the amount it plainly is.
    # P51B16-B: "500/- rupaye" kept only "500/-" here and
    # typed text / #VALUE! in Analyze/the sheet.
    # P51B90-B: "500 /- rupees" extracted as nothing and
    # "₹500/-" / "500 rupees/-" kept only part of the amount.
    r"|(?<![0-9A-Za-z.])" + _AMOUNT + r"\s?/-(?:\s?(?:" + _HINDI_RUPEE
    + r"|" + _ROMAN_RUPEE + r"))?(?:\s*(?:only|matra|मात्र))?"
    r"(?![A-Za-z0-9])"
    r"|" + _HINDI_RUPEE + r"\s?" + _AMOUNT + r"/-"
    # P51B11-B: "रुपया 500" / "रूपये 500" (rupee word first,
    # no invoice slash) extracted as nothing.
    r"|" + _HINDI_RUPEE + r"\s?" + _AMOUNT +
    r"(?:\s?" + _HINDI_SCALE + r")?"
    r"|\b" + _ROMAN_RUPEE + r"\s" + _AMOUNT
    + r"(?:\s*/-)?(?:\s*(?:only|matra|मात्र))?(?![A-Za-z0-9])"
    # P51B15-B: digit parts joined by and/aur ("1 lakh and
    # 50 thousand rupees") split into two amounts.
    r"|(?<![0-9A-Za-z.])" + _AMOUNT
    + r"\s?(?:lakh|lakhs|crore|crores|arab|kharab|neel|padma|shankh|millions?|billions?|trillions?|hazaar|hazar|thousand|hundred)"
    r"\s+(?:and|aur)\s+" + _AMOUNT
    + r"(?:\s?(?:thousand|hundred))?\s" + _ROMAN_RUPEE + r"\b",
    re.IGNORECASE)
# P51B5-B: "10 प्रतिशत" / "10 percent" extracted as nothing.
# P51B13-B: the non-round Hindi numbers (पच्चीस = 25) were
# missing, so "पच्चीस लाख रुपये" / "पच्चीस प्रतिशत" extracted
# as nothing while "बीस लाख" counted.
_HINDI_WORD_NUM = (
    r"(?:एक|दो|तीन|चार|पाँच|पांच|छह|छः|सात|आठ|नौ|दस|ग्यारह|बारह|"
    r"तेरह|चौदह|पंद्रह|सोलह|सत्रह|अठारह|उन्नीस|बीस|तीस|चालीस|"
    r"पचास|साठ|सत्तर|अस्सी|नब्बे|सौ|"
    r"इक्कीस|बाईस|तेईस|चौबीस|पच्चीस|छब्बीस|सत्ताईस|अट्ठाईस|उनतीस|"
    r"इकतीस|बत्तीस|तैंतीस|चौंतीस|पैंतीस|छत्तीस|सैंतीस|अड़तीस|"
    r"उनतालीस|इकतालीस|बयालीस|तैंतालीस|चवालीस|पैंतालीस|छियालीस|"
    r"सैंतालीस|अड़तालीस|उनचास|इक्यावन|बावन|तिरेपन|चौवन|पचपन|"
    r"छप्पन|सत्तावन|अट्ठावन|उनसठ|इकसठ|बासठ|तिरेसठ|चौंसठ|पैंसठ|"
    r"छियासठ|सड़सठ|अड़सठ|उनहत्तर|इकहत्तर|बहत्तर|तिहत्तर|चौहत्तर|"
    r"पचहत्तर|छिहत्तर|सतहत्तर|अठहत्तर|उनासी|इक्यासी|बयासी|तिरासी|"
    r"चौरासी|पचासी|छियासी|सत्तासी|अट्ठासी|नवासी|इक्यानवे|बानवे|"
    r"तिरानवे|चौरानवे|पचानवे|छियानवे|सत्तानवे|अट्ठानवे|निन्यानवे)")
# P51B6-B: "पाँच लाख रुपये" / "दस प्रतिशत" (how a Hindi form
# states an amount) extracted as nothing while digit forms worked.
# P51B12-B: Hinglish/English word money ("ek lakh rupaye",
# "paanch lakh", "five lakh rupees", "ten thousand rupees",
# "pachaas paise") extracted as nothing while the Devanagari
# twins worked and Analyze/sheet counted the Hinglish forms.
_ROMAN_WORD_NUM = (
    r"(?:ek|do|teen|chaar|char|paanch|panch|chhah|chhe|saat|"
    r"aath|nau|das|gyarah|barah|terah|chaudah|pandrah|solah|"
    r"satrah|atharah|unnis|bees|tees|chalis|pachas|pachaas|"
    r"sath|saath|sattar|assi|nabbe|one|two|three|four|five|"
    r"six|seven|eight|nine|ten|eleven|twelve|thirteen|"
    r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
    r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
    r"ikkis|baais|teis|chaubis|pachchis|chhabbis|sattais|"
    r"atthais|untis|iktis|battis|taintis|chauntis|paintis|"
    r"chhattis|saintis|adtis|untalis|iktalis|bayalis|"
    r"taintalis|chavalis|paintalis|chhiyalis|saintalis|"
    r"adtalis|unchas|ikyavan|bavan|tirepan|chauvan|pachpan|"
    r"chhappan|sattavan|atthavan|unsath|iksath|basath|"
    r"tiresath|chaunsath|painsath|chhiyasath|sadsath|adsath|"
    r"unhattar|ikhattar|bahattar|tihattar|chauhattar|"
    r"pachhattar|chhihattar|sathattar|athhattar|unasi|"
    r"ikyasi|bayasi|tirasi|chaurasi|pachasi|chhiyasi|"
    r"sattasi|atthasi|navasi|ikyanve|banve|tiranve|"
    r"chauranve|pachanve|chhiyanve|sattanve|atthanve|"
    r"ninyanve)")
# P51B13-B: English tens-ones compounds ("twenty five lakh",
# "twenty-five lakh") extracted as the contained "five lakh"
# — a smaller amount than the document states.
_ROMAN_TENS = r"(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
_ROMAN_WORD_AMOUNT = (
    r"(?:(?:" + _ROMAN_TENS + r"[\s\-])?" + _ROMAN_WORD_NUM + r")")
# sau/hundred/thousand are plain quantities too ("five
# hundred people"), so those need the rupee word, as सौ does.
_ROMAN_SCALE = (r"(?:(?:lakh|lakhs|lac|crore|crores|arab|kharab|neel|padma|shankh|hazaar|hazar)"
                r"(?:\s+" + _ROMAN_RUPEE + r")?"
                r"|(?:millions?|billions?|trillions?)\s+(?:"
                + _ROMAN_RUPEE + r"|dollars?|euros?|pounds?)"
                r"|(?:thousand|sau|hundred)\s+" + _ROMAN_RUPEE + r")")
_MONEY_WORD_RE = re.compile(
    # P51B15-B: parts joined by and/aur/और — the
    # Indian-English invoice form ("five hundred and fifty
    # rupees", "one lakh and fifty thousand rupees", "two
    # thousand and twenty six rupees") and its Hindi twin
    # ("paanch sau aur pachaas rupaye", "पाँच सौ और पचास
    # रुपये") — kept only the smaller second part, while
    # the same sum without the joining word counted whole.
    # The rupee word must close it, so a plain quantity
    # ("five hundred and fifty people") never counts.
    # These compound alternatives come first: finditer
    # takes the first alternative that matches at a
    # position, so a simple alt would consume the first
    # part and the wider span would never be found.
    r"\b" + _ROMAN_WORD_AMOUNT
    + r"\s+(?:lakh|lakhs|lac|crore|crores|arab|kharab|neel|padma|shankh|millions?|billions?|trillions?|hazaar|hazar|thousand|sau|hundred)"
    r"\s+(?:and|aur)\s+" + _ROMAN_WORD_AMOUNT
    + r"(?:\s+(?:thousand|sau|hundred))?\s+" + _ROMAN_RUPEE
    + r"(?:\s+(?:only|matra))?\b"
    r"|" + _HINDI_WORD_NUM
    + r"\s+(?:लाख|करोड़|अरब|खरब|नील|पद्म|शंख|हजार|हज़ार|सौ)\s+और\s+" + _HINDI_WORD_NUM
    + r"(?:\s+(?:हजार|हज़ार|सौ))?\s+" + _HINDI_RUPEE
    + r"(?:\s+(?:मात्र|only))?"
    # P51B15-B: rupee+paise said in words ("paanch rupaye
    # pachaas paise", "five rupees fifty paise", "500
    # rupaye pachaas paise", "500 rupees and 50 paise",
    # "पाँच रुपये पचास पैसे") split into two amounts while
    # the digit form counted as one.
    r"|\b(?:\d+(?:\.\d+)?|" + _ROMAN_WORD_AMOUNT
    + r"(?:\s+(?:sau|hundred|thousand|hazaar|hazar|lakh|lac|crore|arab|millions?|billions?))?)\s+"
    + _ROMAN_RUPEE + r"\s+(?:(?:and|aur)\s+)?"
    r"(?:\d+(?:\.\d+)?|" + _ROMAN_WORD_AMOUNT + r")\s+"
    + _PAISE + r"\b"
    r"|(?:\d+(?:\.\d+)?|" + _HINDI_WORD_NUM
    + r"(?:\s+(?:सौ|हजार|हज़ार|लाख|करोड़|अरब))?)\s+"
    + _HINDI_RUPEE + r"\s+(?:और\s+)?"
    r"(?:\d+(?:\.\d+)?|" + _HINDI_WORD_NUM + r")\s+"
    r"(?:पैसे|पैसा)"
    r"|" + _HINDI_WORD_NUM + r"(?:\s+" + _HINDI_WORD_NUM + r")*"
    # P51B11-B: "पाँच लाख" (word number + scale, no rupee
    # word) extracted as nothing while digit "1 लाख" counted.
    r"\s+(?:(?:लाख|करोड़|अरब|खरब|नील|पद्म|शंख|हजार|हज़ार)(?:\s+" + _HINDI_RUPEE + r")?"
    r"|" + _HINDI_RUPEE + r"|रु\.|" + _PAISE + r")"
    r"(?:\s+(?:मात्र|only))?"
    r"|\b" + _ROMAN_WORD_AMOUNT + r"\s+(?:"
    + _ROMAN_SCALE
    + r"|" + _ROMAN_RUPEE + r"|" + _PAISE + r")"
    # P51B13-B: the invoice form "Rupees Five Hundred Only"
    # (and "five hundred rupees only" / "पाँच सौ रुपये मात्र")
    # extracted as nothing / without its closing word.
    r"(?:\s+(?:only|matra|मात्र))?\b"
    # P51B81-B (b80 remaining): a bare scale closed by the
    # rupee word — "hundred rupees" / "sau rupaye" / "a lakh
    # rupees" / "rupees hundred" extracted as nothing while
    # "one hundred rupees" / "सौ रुपये" counted. The rupee
    # word must close it, so "hundred people" never counts.
    r"|\b(?:a\s+|an\s+)?(?:hundred|thousand|sau|hazaar|hazar|"
    r"lakh|lac|crore|arab|kharab|neel|padma|shankh|millions?|"
    r"billions?|trillions?)\s+" + _ROMAN_RUPEE
    + r"(?:\s+(?:only|matra))?\b"
    r"|\b" + _ROMAN_RUPEE
    + r"\s+(?:a\s+|an\s+)?(?:hundred|thousand|sau|hazaar|"
    r"hazar|lakh|lac|crore|arab|kharab|millions?|billions?|"
    r"trillions?)(?:\s+(?:only|matra))?\b"
    r"|\b" + _ROMAN_RUPEE + r"\s+" + _ROMAN_WORD_AMOUNT
    + r"\s+(?:hundred|thousand|lakh|lac|crore|arab|kharab|millions?|billions?|trillions?|hazaar|hazar|sau)"
    r"(?:\s+(?:only|matra))?\b"
    # P51B14-B: "paanch sau pachaas rupaye" / "five hundred
    # fifty rupees" extracted as the contained "pachaas
    # rupaye" — a smaller amount than stated; Analyze/the
    # sheet read the sum. The rupee word must close it.
    r"|\b" + _ROMAN_WORD_AMOUNT
    + r"\s+(?:sau|hundred)\s+" + _ROMAN_WORD_AMOUNT
    + r"\s+" + _ROMAN_RUPEE + r"(?:\s+(?:only|matra))?\b"
    r"|" + _HINDI_WORD_NUM + r"\s+सौ\s+" + _HINDI_WORD_NUM
    + r"\s+" + _HINDI_RUPEE + r"(?:\s+(?:मात्र|only))?",
    re.IGNORECASE)
# P51B10-B: Hindi fraction amounts — "डेढ़ लाख रुपये" (1.5 lakh),
# "ढाई हजार", "सवा लाख", "आधा लाख", "पौने दो लाख" (1.75 lakh),
# "साढ़े तीन हजार", "सवा दो लाख" (2.25 lakh) — extracted as
# nothing, and "पौने दो लाख रुपये" extracted as "दो लाख रुपये",
# a different (larger) amount than the document states. A scale
# or rupee word must follow, so "सवा लाख लोग" (a headcount, no
# rupee word, scale present — same reading as digit "1 लाख")
# matches the digit form's existing behaviour.
# P51B15-B: paune before a bare scale ("paune sau rupaye"
# = 75, "paune lakh", "पौने सौ रुपये") extracted as nothing
# or the contained "सौ रुपये" (larger than stated), while
# the sava twin counted; and a fraction amount closed by
# only/मात्र ("sade teen lakh rupaye only", "साढ़े तीन लाख
# रुपये मात्र") also reported the contained smaller reading
# beside it, because only the inner span carried the tail.
_MONEY_FRACTION_RE = re.compile(
    r"(?:(?:डेढ़|ढाई|आधा|पौना|सवा(?:\s+" + _HINDI_WORD_NUM + r")?"
    r"|पौने(?:\s+" + _HINDI_WORD_NUM + r")?)\s+"
    r"|साढ़े\s+" + _HINDI_WORD_NUM + r"\s+)"
    + _HINDI_SCALE + r"(?:\s+" + _HINDI_RUPEE + r")?"
    r"(?:\s+(?:मात्र|only))?"
    # P51B11-B: fraction + सौ ("डेढ़ सौ रुपये" = 150) extracted
    # as the contained "सौ रुपये" — a smaller amount than
    # stated; "पौने तीन सौ रुपये" as "तीन सौ रुपये" (larger).
    # सौ needs the rupee word (a bare hundred is a quantity).
    r"|(?:(?:डेढ़|ढाई|आधा|पौना|सवा(?:\s+" + _HINDI_WORD_NUM + r")?"
    r"|पौने(?:\s+" + _HINDI_WORD_NUM + r")?)\s+"
    r"|साढ़े\s+" + _HINDI_WORD_NUM + r"\s+)"
    r"सौ\s+" + _HINDI_RUPEE + r"(?:\s+(?:मात्र|only))?"
    r"|(?:डेढ़|ढाई|सवा|आधा|पौना)\s+" + _HINDI_RUPEE
    + r"(?:\s+(?:मात्र|only))?" +
    # P51B12-B: Hinglish fraction money ("dedh hazaar rupaye",
    # "sava do lakh", "paune chaar hazaar rupaye") extracted
    # as nothing / the contained word amount, while Analyze
    # and the sheet counted it. sau/hundred need the rupee
    # word, as with सौ.
    r"|\b(?:(?:dedh|dhai|aadha|pauna|sava(?:\s+" + _ROMAN_WORD_NUM
    + r")?|paune(?:\s+" + _ROMAN_WORD_NUM + r")?)\s+"
    r"|(?:sadhe|sade|saadhe)\s+" + _ROMAN_WORD_NUM + r"\s+)"
    r"(?:(?:lakh|lac|crore|arab|kharab|neel|padma|shankh|hazaar|hazar)"
    r"(?:\s+" + _ROMAN_RUPEE + r")?"
    r"|(?:millions?|billions?|trillions?|thousand)\s+"
    + _ROMAN_RUPEE + r")"
    r"(?:\s+(?:only|matra|मात्र))?\b"
    r"|\b(?:(?:dedh|dhai|aadha|pauna|sava(?:\s+" + _ROMAN_WORD_NUM
    + r")?|paune(?:\s+" + _ROMAN_WORD_NUM + r")?)\s+"
    r"|(?:sadhe|sade|saadhe)\s+" + _ROMAN_WORD_NUM + r"\s+)"
    r"(?:sau|hundred)\s+" + _ROMAN_RUPEE
    + r"(?:\s+(?:only|matra|मात्र))?\b"
    r"|\b(?:dedh|dhai|sava|aadha|pauna)\s+" + _ROMAN_RUPEE
    + r"(?:\s+(?:only|matra|मात्र))?\b",
    re.IGNORECASE)
# P51B13-B: percent said in words — "ten percent", "das
# percent", "10 pratishat", "twenty five percent" — extracted
# as nothing while "10 percent" and "दस प्रतिशत" counted.
# P51B15-B: a fraction percent ("sade teen percent",
# "dedh percent", "aadha percent", "paune do percent",
# "साढ़े तीन प्रतिशत", "डेढ़ प्रतिशत") extracted as nothing
# or the contained "teen percent" — a smaller rate than
# stated — while "das percent" counted and the instant
# command already valued "500 ka sade teen percent".
_PERCENT_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s?(?:%|percent\b|pratishat\b|प्रतिशत)"
    r"|(?:डेढ़|ढाई|आधा|पौना|सवा(?:\s+" + _HINDI_WORD_NUM + r")?"
    r"|पौने(?:\s+" + _HINDI_WORD_NUM + r")?"
    r"|साढ़े\s+" + _HINDI_WORD_NUM + r")"
    r"\s+(?:प्रतिशत|percent\b|pratishat\b)"
    r"|" + _HINDI_WORD_NUM + r"\s+(?:प्रतिशत|percent\b|pratishat\b)"
    r"|\b(?:dedh|dhai|aadha|pauna|sava(?:\s+" + _ROMAN_WORD_NUM + r")?"
    r"|paune(?:\s+" + _ROMAN_WORD_NUM + r")?"
    r"|(?:sadhe|sade|saadhe)\s+" + _ROMAN_WORD_NUM + r")"
    r"\s+(?:percent|pratishat|प्रतिशत)\b"
    # P51B81-B: "hundred percent" / "one hundred percent" /
    # "sau percent" extracted as nothing while "fifty
    # percent" counted.
    r"|\b(?:" + _ROMAN_WORD_AMOUNT + r"\s+)?"
    r"(?:hundred|sau|thousand)\s+(?:percent|pratishat)\b"
    r"|\b" + _ROMAN_WORD_AMOUNT
    + r"\s+(?:percent|pratishat|प्रतिशत)\b", re.IGNORECASE)
_NUMBER_RE = re.compile(r"-?\b\d[\d,]*(?:\.\d+)?\b")
_HEADING_MD_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_HEADING_NUMBERED_RE = re.compile(r"^(\d+(?:\.\d+)*)\s+(\S.*)$")
_FIELD_TYPES = {"text", "number", "date", "email", "money", "percent"}


class DocumentCapabilityError(ValueError):
    """Raised for invalid input, over-limit documents, or bad schemas."""


def _sentences(text: str) -> list[str]:
    """Split text into sentences, paragraph by paragraph.

    Splitting per paragraph keeps each returned sentence a verbatim
    substring of its paragraph (headings stay attached to their own
    paragraph instead of merging into the next sentence).
    """
    out: list[str] = []
    for paragraph in re.split(r"\n\s*\n", (text or "").strip()):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        # P51B4-B: Hindi sentences end with the danda (।) and the
        # next sentence starts with Devanagari, not [A-Z] — a Hindi
        # document was one giant "sentence" and summarised to empty.
        # P51B5-B: "Dr. Sharma came. Mr. Verma left." split after
        # every abbreviation, so the summary held the fragment
        # "Dr." and dropped "Mr." — protect known abbreviations
        # (and e.g./i.e.) while splitting, restore them after.
        # P51B9-B: "The price is Rs. 500 only." split after
        # "Rs." (and No./Approx./etc./dept. likewise), so the
        # summary kept "The price is Rs." and dropped the
        # amount. Money/number/month abbreviations are not
        # sentence ends.
        protected = re.sub(
            r"\b(Dr|Mr|Mrs|Ms|Prof|Sr|Jr|St|vs|e\.g|i\.e|Rs|No|"
            r"Approx|approx|"
            r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.",
            lambda m: m.group(1) + "\x00", paragraph)
        # etc./dept./govt./fig./vol. can end a sentence, so
        # protect them only before a lowercase/digit
        # continuation ("etc. are fruits", "dept. head").
        protected = re.sub(
            r"\b(etc|dept|Dept|govt|Govt|fig|Fig|vol)\."
            r"(?=\s+[a-z0-9])",
            lambda m: m.group(1) + "\x00", protected)
        # P51B8-B: the lookahead named only A-Z + Devanagari, so a
        # Bengali/Tamil/Telugu document was one giant "sentence" and
        # synthesis cited the whole text. Any letter starts the
        # next sentence (abbreviations stay protected above).
        parts = [part.replace("\x00", ".") for part in re.split(
            r"(?<=[.!?।])\s+(?=[^\W_\d]|\d|[\"'])", protected)]
        for part in parts:
            part = " ".join(part.split())
            while len(part) > MAX_SENTENCE_CHARS:
                cut = part.rfind(" ", 0, MAX_SENTENCE_CHARS)
                if cut < MAX_SENTENCE_CHARS // 2:
                    cut = MAX_SENTENCE_CHARS
                out.append(part[:cut].strip())
                part = part[cut:].strip()
            if part:
                out.append(part)
    if not out and (text or "").strip():
        out = [" ".join(text.split())[:MAX_SENTENCE_CHARS]]
    return out


def _words(text: str) -> list[str]:
    # P51B4-B: ASCII-only words scored every Hindi sentence 0, so
    # the summary came back empty with a success status. Unicode
    # letters (with their combining marks) are words too.
    # P51B7-C: Devanagari vowel signs/virama are not \w, so
    # "बिल्ली" fragmented to ब/ल/ल and Hindi scoring matched stray
    # letters (an irrelevant sentence was cited). Keep the marks
    # with their letter; the danda (।) stays a separator.
    # P51B8-B: that fix named only Devanagari ranges, so Bengali,
    # Tamil, Telugu, Kannada, Malayalam, Punjabi, Gujarati and
    # Odia words still fragmented the same way. A word is a
    # letter followed by letters/digits/underscore/'/-/combining
    # marks (Unicode category M) in any script.
    words: list[str] = []
    current: list[str] = []
    for char in text.lower():
        if current:
            if (char.isalnum() or char in "_'-"
                    or unicodedata.category(char).startswith("M")):
                current.append(char)
                continue
            words.append("".join(current))
            current = []
        if char.isalpha():
            current = [char]
    if current:
        words.append("".join(current))
    return words


def split_sections(text: str) -> list[dict]:
    """Split text into sections by Markdown, numbered, or ALL-CAPS headings.

    Returns [{title, text}]; text before the first heading is the
    "Introduction" section. A line is an ALL-CAPS heading only when it is
    short, has no trailing period, and is mostly uppercase letters.
    """
    sections: list[dict] = []
    current_title = "Introduction"
    current_lines: list[str] = []

    def flush() -> None:
        body = "\n".join(current_lines).strip()
        if body:
            sections.append({"title": current_title, "text": body})

    for line in (text or "").splitlines():
        stripped = line.strip()
        title = None
        md = _HEADING_MD_RE.match(stripped)
        if md:
            title = md.group(2).strip()
        elif _HEADING_NUMBERED_RE.match(stripped) and len(stripped) <= 120:
            title = _HEADING_NUMBERED_RE.match(stripped).group(2).strip()
        elif (
            3 <= len(stripped) <= 80
            and not stripped.endswith(".")
            and sum(c.isupper() for c in stripped if c.isalpha()) >= 3
            and all((not c.isalpha()) or c.isupper() for c in stripped)
            and any(c.isalpha() for c in stripped)
        ):
            title = stripped.title()
        if title:
            flush()
            current_title = title
            current_lines = []
        else:
            current_lines.append(line)
    flush()
    return sections


def segment_document(path: Path, extension: str) -> list[dict]:
    """Segment a file into {page, section, text} pieces (D-DOC-2).

    PDF: one entry per (page, section) — page numbers come from the reader.
    DOCX: sections come from heading styles, page is None. Anything else:
    plain-text segmentation of the extracted text, page is None.
    """
    extension = extension.lower().lstrip(".")
    segments: list[dict] = []
    # P19-PERF: this path bypassed document.py's guards entirely — a
    # 10,000-page PDF or a zip-bomb DOCX was read whole, unbounded, on
    # the request path. Same caps as extraction (1,000 pages, 2M
    # chars, zip guard); over-cap is an honest refusal, not a hang/OOM.
    total_chars = 0

    def _add(page, title, body):
        nonlocal total_chars
        total_chars += len(body)
        if total_chars > MAX_DOCUMENT_CHARS:
            raise DocumentCapabilityError(
                f"This file has more than {MAX_DOCUMENT_CHARS:,} "
                "characters of text. Split it and try again.")  # P51B114-F
        segments.append({"page": page, "section": title, "text": body})

    if extension == "pdf":
        from pypdf import PdfReader

        from .document import MAX_PDF_PAGES

        reader = PdfReader(str(path))
        for page_no, page in enumerate(reader.pages[:MAX_PDF_PAGES], start=1):
            page_text = page.extract_text() or ""
            if not page_text.strip():
                continue
            for section in split_sections(page_text):
                _add(page_no, section["title"], section["text"])
        return segments
    if extension == "docx":
        from docx import Document as DocxDocument

        from .document import _zip_guard

        refusal = _zip_guard(path, extension)
        if refusal:
            raise DocumentCapabilityError(refusal)
        doc = DocxDocument(str(path))
        current_title = "Introduction"
        current_lines: list[str] = []
        for para in doc.paragraphs:
            style = (para.style.name or "") if para.style is not None else ""
            if style.startswith("Heading") and para.text.strip():
                body = "\n".join(current_lines).strip()
                if body:
                    _add(None, current_title, body)
                current_title = para.text.strip()
                current_lines = []
            elif para.text.strip():
                current_lines.append(para.text)
        body = "\n".join(current_lines).strip()
        if body:
            _add(None, current_title, body)
        for table in doc.tables:
            cells = [c.text for row in table.rows for c in row.cells if c.text]
            if cells:
                _add(None, "Tables", "\n".join(cells))
        return segments
    from .document import extract_text

    text = extract_text(path, extension)
    for section in split_sections(text):
        _add(None, section["title"], section["text"])
    return segments


def _check_size(text: str) -> None:
    if len(text) > MAX_DOCUMENT_CHARS:
        raise DocumentCapabilityError(
            f"Document is too large ({len(text):,} characters; limit is "
            f"{MAX_DOCUMENT_CHARS:,}). Split it or summarise it in parts."
        )


def summarize(text: str, style: str = "medium", format: str = "paragraph") -> dict:
    """Extractive summary: TF-scored sentences, original order preserved.

    Every returned sentence comes verbatim from the source text. Long
    documents are summarized per 200k-char chunk and the chunk summaries
    are summarized again, so the output stays bounded.
    """
    # P51B114-F: plain words accepted, refusals plain, no echo.
    style = {"short": "short", "brief": "short",
             "medium": "medium", "long": "long",
             "detailed": "long"}.get(
                 " ".join(str(style or "").strip().lower().split()),
                 "")
    if style not in _SUMMARY_LENGTHS:
        raise DocumentCapabilityError(
            "Choose how long the summary should be: short, "
            "medium or long.")
    format = {"paragraph": "paragraph", "bullets": "bullets",
              "bullet points": "bullets",
              "bullet list": "bullets"}.get(
                  " ".join(str(format or "").strip().lower()
                           .split()), "")
    if format not in ("paragraph", "bullets"):
        raise DocumentCapabilityError(
            "Choose how the summary should look: a paragraph "
            "or bullet points.")
    if not (text or "").strip():
        raise DocumentCapabilityError("This document is empty, so there is nothing to summarise.")  # P51B114-F
    _check_size(text)
    if len(text) > PROCESS_CHUNK_CHARS:
        # P51B4-B: cut chunks at a sentence end, not mid-word — a
        # fragment chunk summary ("...in the quarter" with no
        # period) merged with the next chunk's first sentence into
        # a sentence that exists nowhere in the source.
        chunks = []
        start = 0
        while start < len(text):
            end = min(start + PROCESS_CHUNK_CHARS, len(text))
            if end < len(text):
                cut = max(text.rfind(". ", start, end),
                          text.rfind("। ", start, end),
                          text.rfind("\n", start, end))
                if cut > start:
                    end = cut + 1
            chunks.append(text[start:end])
            start = end
        chunk_summaries = [
            summarize(chunk, "short", "paragraph")["summary"]
            for chunk in chunks
        ]
        # P51B4-B: identical chunk summaries (a repeated report)
        # combined into a text whose re-split sentences were
        # fragments not present in the source.
        combined = " ".join(dict.fromkeys(chunk_summaries))
        result = summarize(combined, style, format)
        result["chunked"] = True
        result["source_chars"] = len(text)
        return result
    sentences = _sentences(text)
    freq: dict[str, int] = {}
    for word in _words(text):
        if word not in _STOPWORDS:
            freq[word] = freq.get(word, 0) + 1
    scored = []
    seen_sentences: set[str] = set()
    for index, sentence in enumerate(sentences):
        # P51B4-B: the same sentence repeated in the source was
        # picked again and again ("Hello world." x5 as a summary).
        key = " ".join(sentence.lower().split())
        if key in seen_sentences:
            continue
        seen_sentences.add(key)
        words = [w for w in _words(sentence) if w not in _STOPWORDS]
        if not words:
            continue
        score = sum(freq.get(w, 0) for w in words) / (len(words) ** 0.5)
        scored.append((score, index, sentence))
    count = min(_SUMMARY_LENGTHS[style], len(scored))
    chosen = sorted(sorted(scored, key=lambda item: (-item[0], item[1]))[:count], key=lambda item: item[1])
    picked = [sentence for _, _, sentence in chosen]
    if not picked and sentences:
        # P51B5-B: a numbers/symbols-only document ("123 456. 789
        # 111.") scored no sentence and summarised to "" with a
        # success status — the Hindi empty-summary defect in
        # another shape. The opening sentences, verbatim and
        # de-duplicated, are the honest extractive fallback.
        seen_fallback: set[str] = set()
        for sentence in sentences:
            key = " ".join(sentence.lower().split())
            if key in seen_fallback:
                continue
            seen_fallback.add(key)
            picked.append(sentence)
            if len(picked) >= _SUMMARY_LENGTHS[style]:
                break
    summary = "\n".join(f"- {s}" for s in picked) if format == "bullets" else " ".join(picked)
    return {
        "summary": summary,
        "sentences": picked,
        "sentence_count": len(picked),
        "source_chars": len(text),
        "source_sentences": len(sentences),
        "sections": [s["title"] for s in split_sections(text)],
        "style": style,
        "format": format,
        "chunked": False,
    }


_SCALE_RANKS = (("crore", 10_000_000), ("करोड़", 10_000_000),
                ("lakh", 100_000), ("lac", 100_000),
                ("लाख", 100_000), ("hazaar", 1_000),
                ("hazar", 1_000), ("thousand", 1_000),
                ("हजार", 1_000), ("हज़ार", 1_000),
                ("sau", 100), ("hundred", 100), ("सौ", 100))


def _money_spans(text: str) -> list[tuple[int, int, str]]:
    """Money spans in document order, contained readings dropped
    and descending scale sums kept as the one amount stated."""
    found: list[tuple[int, int, str]] = [
        (m.start(), m.end(), m.group(0))
        for m in _MONEY_FRACTION_RE.finditer(text or "")]
    for pattern in (_MONEY_RE, _MONEY_WORD_RE):
        for match in pattern.finditer(text or ""):
            found.append((match.start(), match.end(),
                          match.group(0)))
    # A contained match is the same amount read smaller
    # ("five lakh" inside "twenty five lakh", "दो लाख रुपये"
    # inside "पौने दो लाख रुपये") — the wider span owns it.
    found = [
        item for item in found
        if not any(other is not item
                   and other[0] <= item[0] and item[1] <= other[1]
                   and (other[1] - other[0]) > (item[1] - item[0])
                   for other in found)]
    found.sort()
    # P51B14-B: a descending scale sum ("do lakh pachaas
    # hazaar rupaye", "1 lakh 50 thousand rupees", "दो लाख
    # पचास हजार रुपये") was reported as two smaller amounts
    # while Analyze/the sheet now read the one sum. Adjacent
    # spans separated only by spaces, scales strictly
    # descending, no rupee word closing the earlier part.
    def rank(span: str) -> int:
        low = span.lower()
        return max((value for word, value in _SCALE_RANKS
                    if word in low), default=0)

    merged: list[tuple[int, int, str]] = []
    for start, end, value in found:
        if merged:
            p_start, p_end, p_value = merged[-1]
            gap = (text or "")[p_end:start]
            # P51B15-B: digit parts joined by and/aur ("1 lakh
            # and 50 thousand rupees") split into two amounts
            # — the simple alternative consumed "1 lakh"
            # first. An and/aur gap only joins when the
            # second part closes with the rupee word (the
            # invoice form), so two amounts merely listed
            # with "and" stay separate.
            joined = bool(re.fullmatch(
                r"\s+(?:and|aur|और)\s+", gap, re.IGNORECASE)) \
                and bool(re.search(
                    r"(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए)$", value,
                    re.IGNORECASE))
            if ((gap and not gap.strip() or joined)
                    and rank(p_value) > rank(value) > 0
                    and not re.search(
                        r"(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए|only|मात्र)$",
                        p_value, re.IGNORECASE)):
                merged[-1] = (p_start, end,
                              (text or "")[p_start:end])
                continue
        merged.append((start, end, value))
    # P51B79-B: bare compound "1 lakh 50 thousand" (no rupee
    # word closing it) kept only "1 lakh" — a smaller amount
    # than stated — while the hazaar/rupee twins and Analyze
    # read the one sum. Extend a lakh-or-larger span over an
    # adjacent descending thousand part; a following rupee
    # word is part of the same amount.
    # P51B80-B (b79 remaining): "1 lakh ka pauna rupees"
    # split into "1 lakh" + "pauna rupees" and "aadha of
    # 1 lakh rupees" kept only "1 lakh rupees" — amounts
    # other than the one stated, while instant/Analyze/the
    # sheet now read the fraction of the whole. Extend the
    # span over the ka-fraction tail / fraction-of head.
    _frac_words = (
        r"(?:aadha|aadhaa|pauna|sava|dedh|dhai|chauthai|"
        r"half|quarter|आधा|पौना|सवा|डेढ़|ढाई|चौथाई|"
        r"(?:ek|teen|one|three)\s+"
        r"(?:chauthai|quarters?|fourths?|चौथाई)|"
        r"(?:paune|sava|sadhe|sade|saadhe|पौने|सवा|साढ़े)\s+"
        r"(?:ek|do|teen|chaar|paanch|एक|दो|तीन|चार|पाँच|\d+))")
    widened: list[tuple[int, int, str]] = []
    for start, end, value in merged:
        tail = re.match(
            r"\s+(?:ka|का)\s+" + _frac_words
            + r"(?:\s+(?:hissa|हिस्सा))?"
            r"(?:\s+(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए))?"
            # \b fails after a Devanagari vowel sign.
            r"(?![a-z\u0900-\u097f])",
            (text or "")[end:], re.IGNORECASE)
        if tail:
            end = end + tail.end()
        head = re.search(
            r"(?<![a-z\u0900-\u097f])" + _frac_words
            + r"(?:\s+(?:hissa|हिस्सा))?\s+of\s+$",
            (text or "")[:start], re.IGNORECASE)
        if head:
            start = head.start()
        widened.append((start, end, (text or "")[start:end]))
    merged = [
        item for item in widened
        if not any(other is not item
                   and other[0] <= item[0] and item[1] <= other[1]
                   and (other[1] - other[0]) > (item[1] - item[0])
                   for other in widened)]
    extended: list[tuple[int, int, str]] = []
    for start, end, value in merged:
        tail = re.match(
            r"\s+(?:\d[\d,]*(?:\.\d+)?|[a-z]+)\s+thousand"
            r"(?:\s+(?:rupees?|rupaye|rupaya|rupaiya))?\b",
            (text or "")[end:], re.IGNORECASE)
        if tail and rank(value) > 1_000 and not re.search(
                r"(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए|only|मात्र)$",
                value, re.IGNORECASE):
            end = end + tail.end()
            value = (text or "")[start:end]
        extended.append((start, end, value))
    return extended


# Suite Y1 perf fast path, corrected (bfix-dates): the trigger
# lists omitted Hinglish months ("15 sitambar 2026",
# "pandrah agast 2026", "15/agast/2026") and the Rs/thousand
# money forms ("Rs 2 thousand", "Rs 10k", "500 Rs"), so the
# scan was skipped and those entities extracted as nothing
# while Analyze/the sheet read them. A trigger must be a
# superset of its regex family: every date form carries a
# month name from _MONTH_NUMBERS or a numeric d/m/Y shape,
# and every money form carries a currency/scale/rupee word
# below. Roman tokens are letter-bounded so "email" does not
# trip the "mai" month and "first" does not trip "Rs".
_DATE_TRIGGER_RE = re.compile(
    r"(?<![a-z])(?:"
    + "|".join(re.escape(word) for word in
               sorted(_MONTH_NUMBERS, key=len, reverse=True)
               if word.isascii())
    + r")(?![a-z])|"
    + "|".join(re.escape(word) for word in
               sorted(_MONTH_NUMBERS, key=len, reverse=True)
               if not word.isascii()))
_MONEY_TRIGGER_RE = re.compile(
    r"[$£€₹]|/-|रु|रूप|पैसे|पैसा|लाख|करोड़|अरब|खरब|नील|पद्म|"
    r"शंख|हजार|हज़ार|(?<![a-z])(?:rs|usd|inr|eur|gbp|rupees?|"
    r"rupaye|rupaya|rupaiya|rupya|rupay|paise|paisa|lakhs?|"
    r"lac|crores?|arab|kharab|neel|padma|shankh|hazaar|hazar|"
    r"dollars?|euros?|pounds?)(?![a-z])")


def extract_entities(text: str) -> dict:
    """Deterministic entity scan: dates, emails, money, percentages."""
    def unique(pattern: re.Pattern[str]) -> list[str]:
        # First-seen order, set membership (P18-PERF: the list scan was
        # O(n^2) — 10k unique e-mails cost 0.73 s CPU).
        seen: list[str] = []
        known: set[str] = set()
        for match in pattern.findall(text or ""):
            value = match if isinstance(match, str) else match[0]
            if value not in known:
                known.add(value)
                seen.append(value)
        return seen

    body = text or ""
    lowered = body.lower()
    # Suite Y1 perf: the money/percent/date regex families are huge;
    # each needs a trigger word/symbol present, so skip the scan
    # when none is (30k e-mails paid seconds for zero money).
    money = list(dict.fromkeys(
        value for _, _, value in _money_spans(body))) \
        if _MONEY_TRIGGER_RE.search(lowered) else []
    has_date = _DATE_TRIGGER_RE.search(lowered) is not None or \
        re.search(r"\d\s*[-/.]\s*\d", body) is not None
    has_percent = "%" in body or "percent" in lowered or \
        "pratishat" in lowered or "प्रतिशत" in body
    return {
        "dates": list(dict.fromkeys(_valid_dates(body)))
        if has_date else [],
        "emails": unique(_EMAIL_RE),
        "money": money,
        "percentages": unique(_PERCENT_RE) if has_percent else [],
    }


def _field_value(field: dict, text: str, lines: list[str],
                 lowered: list[str],
                 whole_match_cache: dict) -> tuple[object, str | None]:
    """Extract one schema field; returns (value, evidence excerpt).

    ``lines``/``lowered`` are precomputed once per document by the
    caller (P19-PERF: splitting + lowercasing every line per field
    cost 2.6 s CPU for 50 fields on a 1.8M-char document)."""
    name = field["name"]
    ftype = field["type"]
    # P51B6-B: a schema label ("नाम") was dropped by
    # validate_schema, so Hindi-labelled fields never matched.
    label = (field.get("label") or name.replace("_", " ")).lower()
    # Prefer lines that mention the field name, then fall back to the whole text.
    anchored = "\n".join(line for line, low in zip(lines, lowered, strict=True)
                          if label in low)
    haystacks = [anchored, text] if anchored.strip() else [text]
    if ftype == "text":
        for line, low in zip(lines, lowered, strict=True):
            if label in low:
                for sep in (":", "=", "—", "-"):
                    if sep in line:
                        value = line.split(sep, 1)[1].strip()
                        if value:
                            return value, line.strip()
        return None, None
    if ftype == "date":
        # P51B7-C: first REAL date; an impossible one is skipped,
        # not returned as the field value.
        for haystack in haystacks:
            dates = _valid_dates(haystack)
            if dates:
                return dates[0], dates[0]
        return None, None
    if ftype == "money":
        # P51B10-B: same span rule as extract_entities — a
        # fraction amount ("पौने दो लाख रुपये") is the amount,
        # not the contained "दो लाख रुपये"; earliest in the
        # text wins between the two shapes.
        for haystack in haystacks:
            spans = _money_spans(haystack)
            if spans:
                return spans[0][2], spans[0][2]
        return None, None
    patterns = {
        "email": _EMAIL_RE,
        "percent": _PERCENT_RE, "number": _NUMBER_RE,
    }
    pattern = patterns[ftype]
    for haystack in haystacks:
        if haystack is text:
            # Whole-text first match per type is field-independent;
            # cache it instead of rescanning 2M chars per field
            # (50 same-type fields = 50 identical regex scans).
            if ftype not in whole_match_cache:
                whole_match_cache[ftype] = pattern.search(text)
            match = whole_match_cache[ftype]
        else:
            match = pattern.search(haystack)
        if match:
            raw = match.group(0)
            if ftype == "number":
                try:
                    value: object = float(raw.replace(",", ""))
                    if value == int(value):
                        value = int(value)
                except ValueError:
                    value = raw
                return value, raw
            if ftype == "percent":
                return raw, raw
            return raw, raw
    return None, None


def validate_schema(schema: dict) -> list[dict]:
    """Validate an extraction schema; returns the normalized field list."""
    if not isinstance(schema, dict) or not isinstance(schema.get("fields"), list):
        raise DocumentCapabilityError("Choose what to pull out of the document first.")  # P51B114-F
    fields = schema["fields"]
    if not fields or len(fields) > MAX_FIELDS:
        raise DocumentCapabilityError(f"Choose between 1 and {MAX_FIELDS} things to pull out of the document.")  # P51B114-F
    normalized = []
    seen = set()
    for field in fields:
        if not isinstance(field, dict) or not isinstance(field.get("name"), str):
            raise DocumentCapabilityError("Each thing to pull out needs a name.")  # P51B114-F
        name = field["name"].strip()
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_ ]{0,63}", name) or name in seen:
            raise DocumentCapabilityError("Those names cannot be used, or one is used twice. Give each thing a different simple name.")  # P51B114-F no echo
        ftype = field.get("type", "text")
        if ftype not in _FIELD_TYPES:
            raise DocumentCapabilityError("Choose what kind of value to look for: text, a number, a date, an email address, money or a percent.")  # P51B114-F no echo
        seen.add(name)
        label = field.get("label")
        if label is not None and (not isinstance(label, str)
                                  or not label.strip()
                                  or len(label.strip()) > 64):
            raise DocumentCapabilityError(
                "That label cannot be used. Use a short "
                "plain label.")  # P51B114-F no echo
        entry = {"name": name, "type": ftype}
        if label:
            entry["label"] = label.strip()
        normalized.append(entry)
    return normalized


def extract_structured(text: str, schema: dict) -> dict:
    """Schema-driven structured extraction; absent fields return null."""
    if not (text or "").strip():
        raise DocumentCapabilityError("This document is empty, so there is nothing to pull out of it.")  # P51B114-F
    _check_size(text)
    fields = validate_schema(schema)
    values: dict[str, object] = {}
    evidence: dict[str, str | None] = {}
    lines = text.splitlines()
    lowered = [line.lower() for line in lines]
    whole_match_cache: dict = {}
    for field in fields:
        value, excerpt = _field_value(field, text, lines, lowered,
                                      whole_match_cache)
        values[field["name"]] = value
        evidence[field["name"]] = excerpt
    return {
        "fields": values,
        "evidence": evidence,
        "found": sum(1 for value in values.values() if value is not None),
        "total": len(values),
    }


def _similarity(text_a: str, text_b: str) -> tuple[float, str]:
    """(similarity 0..1, method). Exact char ratio for small pairs;
    word-3-gram Dice for large ones (see _EXACT_SIMILARITY_MAX_CHARS).
    Identical large documents score 1.0 and disjoint ones ~0 either
    way; the method is reported so the number is never misread as the
    exact char ratio."""
    if (len(text_a) + len(text_b) <= _EXACT_SIMILARITY_MAX_CHARS
            or os.environ.get("SANGAM_DOC_COMPARE_EXACT") == "1"):
        return round(SequenceMatcher(None, text_a, text_b).ratio(), 3), "exact"
    def shingles(text: str) -> Counter:
        words = _words(text)
        if len(words) < 3:
            return Counter(words)
        return Counter(zip(words, words[1:], words[2:], strict=False))

    counts_a, counts_b = shingles(text_a), shingles(text_b)
    total = sum(counts_a.values()) + sum(counts_b.values())
    if not total:
        return 0.0, "word-shingles"
    shared = sum((counts_a & counts_b).values())
    return round(2 * shared / total, 3), "word-shingles"


def _section_overlap(sections_a: list[dict], sections_b: list[dict]) -> tuple[list[dict], str]:
    """Best Jaccard match in B for each A section; (rows, method).

    Exact scoring via the inverted index costs sum_w dfA(w)*dfB(w)
    increments — quadratic when thousands of sections share common
    words but each has a unique word (memo misses; measured 4,000
    sections / 258k chars = 7.67 s CPU, P19-PERF). Under the work
    budget the exact P18 algorithm runs unchanged (identical rows,
    first-max tie-breaking). Above it, candidates are B sections
    sharing a rare word (df <= _OVERLAP_RARE_DF), an exact word-set
    match, or a representative of each common-word group — scored
    exactly, so reported overlaps are true Jaccards for the section
    named; only the search is bounded, and the method says so.
    """
    words_a_sets = [set(_words(s["text"])) for s in sections_a]
    words_b_sets = [set(_words(s["text"])) for s in sections_b]
    df_b: Counter = Counter()
    for words in words_b_sets:
        df_b.update(words)
    df_a: Counter = Counter()
    for words in words_a_sets:
        df_a.update(words)
    work = sum(count * df_b.get(word, 0) for word, count in df_a.items())

    def row(section, best):
        return {"section": section["title"], "best_match": best["title"],
                "overlap": best["overlap"]}

    if work <= _OVERLAP_EXACT_WORK_BUDGET:
        index_b: dict[str, list[int]] = {}
        for idx, words_b in enumerate(words_b_sets):
            for word in words_b:
                index_b.setdefault(word, []).append(idx)
        rows = []
        best_by_word_set: dict[frozenset, dict] = {}
        for section, words_a in zip(sections_a, words_a_sets, strict=True):
            memo_key = frozenset(words_a)
            best = best_by_word_set.get(memo_key)
            if best is None:
                shared_counts: Counter = Counter()
                for word in words_a:
                    shared_counts.update(index_b.get(word, ()))
                best = {"title": None, "overlap": 0.0}
                for idx in sorted(shared_counts):
                    shared = shared_counts[idx]
                    union_size = len(words_a) + len(words_b_sets[idx]) - shared
                    jaccard = shared / union_size if union_size else 0.0
                    if jaccard > best["overlap"]:
                        best = {"title": sections_b[idx]["title"],
                                "overlap": round(jaccard, 3)}
                best_by_word_set[memo_key] = best
            rows.append(row(section, best))
        return rows, "exact"

    common_vocab = {w for w, df in df_b.items() if df > _OVERLAP_RARE_DF}
    rare_index: dict[str, list[int]] = {}
    exact_match: dict[frozenset, int] = {}
    group_of_b: list[int] = []
    group_reps: list[int] = []
    group_ids: dict[tuple, int] = {}
    words_b_common: list[frozenset] = []
    for idx, words_b in enumerate(words_b_sets):
        for word in words_b:
            if word not in common_vocab:
                rare_index.setdefault(word, []).append(idx)
        exact_match.setdefault(frozenset(words_b), idx)
        common_part = frozenset(words_b & common_vocab)
        words_b_common.append(common_part)
        key = (common_part, len(words_b))
        gid = group_ids.get(key)
        if gid is None:
            gid = len(group_reps)
            group_ids[key] = gid
            group_reps.append(idx)
        group_of_b.append(gid)
    reps = group_reps[:128]

    rows = []
    best_by_word_set = {}
    for section, words_a in zip(sections_a, words_a_sets, strict=True):
        memo_key = frozenset(words_a)
        best = best_by_word_set.get(memo_key)
        if best is None:
            best = {"title": None, "overlap": 0.0}
            words_a_common = words_a & common_vocab
            common_shared_by_group: dict[int, int] = {}

            def score(idx: int, shared_rare: int | None,
                      words_a=words_a, words_a_common=words_a_common,
                      cache=common_shared_by_group,
                      best_overlap=best["overlap"]) -> dict | None:
                gid = group_of_b[idx]
                common_shared = cache.get(gid)
                if common_shared is None:
                    common_shared = len(words_a_common & words_b_common[idx])
                    cache[gid] = common_shared
                if shared_rare is None:
                    shared = len(words_a & words_b_sets[idx])
                else:
                    shared = shared_rare + common_shared
                union_size = len(words_a) + len(words_b_sets[idx]) - shared
                jaccard = shared / union_size if union_size else 0.0
                if jaccard > best_overlap:
                    return {"title": sections_b[idx]["title"],
                            "overlap": round(jaccard, 3)}
                return None

            exact_idx = exact_match.get(memo_key)
            if exact_idx is not None and words_a:
                best = {"title": sections_b[exact_idx]["title"], "overlap": 1.0}
            else:
                for idx in reps:
                    best = score(idx, None, best_overlap=best["overlap"]) or best
                rare_counts: Counter = Counter()
                for word in words_a:
                    if word not in common_vocab:
                        rare_counts.update(rare_index.get(word, ()))
                for idx, shared_rare in rare_counts.most_common():
                    # Upper bound: even sharing every common word of the
                    # smaller side cannot beat the current best.
                    max_shared = shared_rare + min(
                        len(words_a_common), len(words_b_common[idx]))
                    max_union = len(words_a) + len(words_b_sets[idx]) - max_shared
                    if max_union and max_shared / max_union <= best["overlap"]:
                        continue
                    best = score(idx, shared_rare, best_overlap=best["overlap"]) or best
            best_by_word_set[memo_key] = best
        rows.append(row(section, best))
    return rows, "bounded"


def compare_documents(text_a: str, text_b: str, name_a: str = "A", name_b: str = "B") -> dict:
    """Diff two documents: similarity, common/unique sentences, section overlap."""
    if not (text_a or "").strip() or not (text_b or "").strip():
        raise DocumentCapabilityError("Both documents need text in them before Sangam can compare them.")  # P51B114-F
    _check_size(text_a)
    _check_size(text_b)
    sentences_a = _sentences(text_a)
    sentences_b = _sentences(text_b)
    set_a = {s.lower() for s in sentences_a}
    set_b = {s.lower() for s in sentences_b}
    by_lower_a = {s.lower(): s for s in sentences_a}
    by_lower_b = {s.lower(): s for s in sentences_b}
    common = [by_lower_a[s] for s in sorted(set_a & set_b)]
    only_a = [by_lower_a[s] for s in sorted(set_a - set_b)]
    only_b = [by_lower_b[s] for s in sorted(set_b - set_a)]
    sections_a = split_sections(text_a)
    sections_b = split_sections(text_b)
    overlap_rows, overlap_method = _section_overlap(sections_a, sections_b)
    similarity, similarity_method = _similarity(text_a, text_b)
    return {
        "similarity": similarity,
        "similarity_method": similarity_method,
        "common_sentences": common[:MAX_COMPARE_ITEMS],
        "only_in_a": only_a[:MAX_COMPARE_ITEMS],
        "only_in_b": only_b[:MAX_COMPARE_ITEMS],
        "common_count": len(common),
        "only_in_a_count": len(only_a),
        "only_in_b_count": len(only_b),
        "section_overlap": overlap_rows[:MAX_SECTION_OVERLAP_ROWS],
        "section_overlap_count": len(overlap_rows),
        "section_overlap_method": overlap_method,
        "names": {"a": name_a, "b": name_b},
    }


def build_report(title: str, documents: list[dict]) -> dict:
    """Assemble a structured report from document content (D-DOC-1).

    Each document contributes a sourced section (its summary + key facts);
    two or more documents also get a comparison table.
    """
    if not title or not title.strip():
        raise DocumentCapabilityError("A report needs a title.")
    if not documents or len(documents) > 20:
        raise DocumentCapabilityError("Choose between 1 and 20 documents for the report.")  # P51B114-F
    sections = []
    for doc in documents:
        text = doc.get("text", "")
        if not text.strip():
            raise DocumentCapabilityError("One of those documents is empty. Choose documents with text in them.")  # P51B114-F no echo
        _check_size(text)
        summary = summarize(text, "medium", "paragraph")
        entities = extract_entities(text)
        sections.append({
            "name": doc.get("name", "Document"),
            "summary": summary["summary"],
            # P19-PERF: key facts were unbounded (50k e-mails rode the
            # response whole). Cap per kind, keep the true counts.
            "key_facts": {kind: values[:MAX_KEY_FACTS_PER_KIND]
                          for kind, values in entities.items()},
            "key_fact_counts": {kind: len(values)
                                for kind, values in entities.items()},
            "source_sections": summary["sections"],
        })
    if len(documents) == 1:
        executive = sections[0]["summary"]
    else:
        combined = "\n\n".join(doc["text"] for doc in documents)
        if len(combined) <= MAX_DOCUMENT_CHARS:
            executive = summarize(combined, "short", "paragraph")["summary"]
        else:
            # P19-PERF: two valid 1.8M-char documents were refused here
            # because the raw concatenation exceeded the per-document
            # cap. Summarise the per-document summaries instead (also
            # avoids re-reading tens of MB on a weak laptop).
            executive = summarize(
                "\n\n".join(section["summary"] for section in sections),
                "short", "paragraph")["summary"]
    lines = [f"# {title.strip()}", "", "## Executive summary", "", executive, ""]
    comparison = None
    if len(documents) >= 2:
        comparison = compare_documents(documents[0]["text"], documents[1]["text"],
                                       documents[0].get("name", "A"), documents[1].get("name", "B"))
        lines += ["## Comparison", "",
                  f"- Similarity: {comparison['similarity']}",
                  f"- Shared sentences: {comparison['common_count']}",
                  f"- Only in {comparison['names']['a']}: {comparison['only_in_a_count']}",
                  f"- Only in {comparison['names']['b']}: {comparison['only_in_b_count']}", ""]
    for section in sections:
        lines += [f"## {section['name']}", "", section["summary"], ""]
        facts = section["key_facts"]
        if any(facts.values()):
            lines.append("### Key facts")
            lines.append("")
            for kind, values in facts.items():
                if values:
                    lines.append(f"- {kind}: {', '.join(values[:10])}")
            lines.append("")
        lines.append(f"Source sections: {', '.join(section['source_sections'])}")
        lines.append("")
    markdown = "\n".join(lines).strip() + "\n"
    return {"title": title.strip(), "markdown": markdown, "executive_summary": executive,
            "sections": sections, "comparison": comparison}


def _section_for_sentence(text: str, sentence: str,
                          sections: list[dict] | None = None) -> str | None:
    for section in (sections if sections is not None else split_sections(text)):
        if sentence in section["text"]:
            return section["title"]
    return None


def synthesize_across_files(files: list[dict], question: str) -> dict:
    """Multi-file synthesis (SG-0320): keyword retrieval per file + citations.

    Deterministic and fixture-verifiable: a question is answered from the
    sentences that share content words with it, citing each contributing
    file (and section) — no model call.
    """
    if not question or not question.strip():
        raise DocumentCapabilityError("Write the question you want answered from these documents.")  # P51B114-F
    if not files or len(files) > 10:
        raise DocumentCapabilityError("Choose between 1 and 10 documents to answer from.")  # P51B114-F
    query_words = {w for w in _words(question) if w not in _STOPWORDS}
    if not query_words:
        raise DocumentCapabilityError("That question is too vague to answer from these documents. Ask about something in them.")  # P51B114-F
    citations: list[dict] = []
    answer_parts: list[str] = []
    covered = 0
    for file in files:
        text = file.get("text", "")
        name = file.get("name", "Document")
        if not text.strip():
            continue
        # P19-PERF: synthesis had no size cap at all (a 5M-char file
        # was accepted; the route's file_id path skipped the cap too).
        _check_size(text)
        scored = []
        for sentence in _sentences(text):
            overlap = len(query_words & set(_words(sentence)))
            if overlap:
                scored.append((overlap, sentence))
        scored.sort(key=lambda item: (-item[0], item[1]))
        top = [sentence for _, sentence in scored[:3]]
        if top:
            covered += 1
            answer_parts.extend(top)
            # Split sections once per file, not once per citation.
            sections = split_sections(text)
            for sentence in top:
                citations.append({
                    "file": name,
                    "section": _section_for_sentence(text, sentence, sections),
                    "excerpt": sentence,
                })
    if not citations:
        # P51B7-C: a Hindi question got an English-only answer.
        hindi = any("\u0900" <= ch <= "\u097f" for ch in question)
        return {"answer": ("इस सवाल से जुड़ी कोई जानकारी दी गई फ़ाइलों में नहीं मिली।"
                           if hindi else
                           "No relevant content was found in the attached files for this question."),
                "citations": [], "files_covered": 0, "files_total": len(files)}
    return {"answer": " ".join(answer_parts), "citations": citations,
            "files_covered": covered, "files_total": len(files)}


def chunk_with_provenance(text: str, source_name: str, page: int | None = None) -> list[dict]:
    """Chunk text into ~2000-char pieces, each tagged with source/section/page."""
    chunks: list[dict] = []
    index = 0
    for section in split_sections(text):
        body = section["text"]
        for start in range(0, len(body), 2000):
            piece = body[start:start + 2000].strip()
            if piece:
                chunks.append({"text": piece, "source": source_name,
                               "section": section["title"], "page": page, "chunk_index": index})
                index += 1
    return chunks


def format_citation(source_name: str, page: int | None, section: str | None) -> str:
    """Render one provenance citation: `file · p.N · §Section` (D-DOC-2)."""
    parts = [source_name]
    if page is not None:
        parts.append(f"p.{page}")
    if section:
        parts.append(f"§{section}")
    return " · ".join(parts)
