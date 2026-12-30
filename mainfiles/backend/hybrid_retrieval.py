"""
hybrid_retrieval.py — Phase 2 (all-in-one plan): hybrid retrieval.

Problem it fixes
----------------
Document RAG was vector-only (``rag.retrieve_relevant_chunks``): a query
using an exact term that the embedding model paraphrases away could miss
the one chunk that literally contains it, and results carried no
provenance beyond a filename.

What this module does (pure functions, no Chroma dependency, so the
scoring is unit-testable without an embedding model):

1. BM25 keyword scoring over a candidate set (standard BM25, k1=1.5,
   b=0.75, corpus IDF from the candidates themselves).
2. Reciprocal Rank Fusion (RRF, k=60) of the vector ranking and the
   keyword ranking — a candidate found by both ranks above one found
   by either alone.
3. Deterministic reranking of the fused set: a normalised blend of
   vector similarity (1 / (1 + L2 distance)) and BM25, so the final
   order is explainable from the two signals, not a black box.

Honest limits
-------------
This is a *deterministic* reranker, not a neural cross-encoder: it
cannot judge semantic relevance beyond the embedding distance and
term overlap it is given. A cross-encoder reranker is a later Phase 2
item, gated on a local model being available; it must not be claimed
from this module.

Candidate shape (in and out)
-----------------------------
Input candidates are dicts with at least ``text`` and an ``id`` (or
``file_id`` + ``chunk_index``). ``vector_score`` is a Chroma L2
distance (lower = closer) or ``None`` for keyword-only candidates.
Output candidates carry ``score`` (fused, higher = better),
``vector_score``, ``keyword_score``, ``source`` (``vector`` /
``keyword`` / ``both``), and a ``citation`` dict with ``file_id``,
``filename``, ``chunk_index`` and a 200-char ``excerpt``.
"""

from __future__ import annotations

import math
import re
import unicodedata
from functools import lru_cache
from typing import Any

# Small English stopword set: dropping these keeps BM25 from rewarding
# "the / is / of" matches. Deliberately short — domain terms are never
# stopwords here.
_STOPWORDS = frozenset({
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "of", "to", "in", "on", "at", "for", "with", "by", "and", "or",
    "what", "how", "why", "when", "where", "which", "who", "do",
    "does", "did", "can", "could", "should", "would", "it", "its",
    "this", "that", "these", "those", "i", "you", "we", "they",
})

# P21-EXTRACT: Unicode word tokens (underscore still separates, so
# snake_case splits as before). ASCII-only tokenisation made every
# accented or non-Latin term invisible to BM25/coverage: "café"
# tokenised to "caf" and Devanagari/CJK text to nothing at all.
# Continuation marks (vowel signs, accents, ZWJ) belong to the token:
# a bare [^\W_] split Devanagari words at every vowel sign.
# P25-EXTRACT-RAG: Lao/Khmer/Myanmar/Tibetan marks join the list —
# without them those words fragmented at every vowel/tone sign and
# the signs themselves (Khmer subscript consonants included) were
# dropped, so distinct words collided into the same fragments.
# P26-EXTRACT-RAG: Javanese/Balinese (the recorded P25 leftover)
# join the same way — their vowel signs fragmented every word.
# P28-EXTRACT-RAG: enclosed/letterlike/square-unit characters
# (Ⓗ, ℎ, ㎏) are category So, so [^\W_] dropped them and a
# circled-letter word tokenised to nothing at all.
# P30-EXTRACT-RAG: the same for Kangxi/CJK radicals (⼀) and
# squared Latin letters (🄰), and the continuation-mark list
# gains the scripts it still fragmented — Sinhala (ශ්‍රී split
# at every vowel sign and dropped them), Syriac, Thaana, NKo,
# Samaritan, Mandaic, Philippine, Mongolian, Limbu, Buginese/
# Tai Tham, Sundanese, Batak, Lepcha, Syloti, Saurashtra,
# Devanagari Extended, Kayah Li, Rejang, Cham, Tai Viet and
# Meetei Mayek marks.
_TOKEN_RE = re.compile(
    r"(?:[^\W_]|[\u2100-\u214f\u2460-\u24ff\u2e80-\u2fdf"
    r"\u3300-\u33ff\U0001f100-\U0001f1ff])"
    r"(?:[^\W_]|[\u2100-\u214f\u2460-\u24ff\u2e80-\u2fdf"
    r"\u3300-\u33ff\U0001f100-\U0001f1ff]"
    r"|\u200c|\u200d|[\u0300-\u036f\u0591-\u05c7"
    r"\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0711"
    r"\u0730-\u074a\u07a6-\u07b0\u07eb-\u07f3\u07fd"
    r"\u0816-\u0819\u081b-\u0823\u0825-\u0827\u0829-\u082d"
    r"\u0859-\u085b\u0900-\u0d7f\u0d81-\u0d83\u0dca"
    r"\u0dcf-\u0dd4\u0dd6\u0dd8-\u0ddf\u0df2-\u0df3"
    r"\u0e31-\u0e3a\u0e47-\u0e4e\u0eb1\u0eb4-\u0eb9\u0ebb-\u0ebc"
    r"\u0ec8-\u0ecd\u0f18-\u0f19\u0f35\u0f37\u0f39\u0f71-\u0f84"
    r"\u0f86-\u0f87\u102b-\u103e\u105e-\u1060\u1071-\u1074\u1082"
    r"\u1085-\u1086\u108d\u109d\u135d-\u135f"
    r"\u1712-\u1715\u1732-\u1734\u1752-\u1753\u1772-\u1773"
    r"\u17b4-\u17d3\u17dd\u180b-\u180d\u180f\u1885-\u1886\u18a9"
    r"\u1920-\u192b\u1930-\u193b\u1a17-\u1a1b\u1a55-\u1a5e"
    r"\u1a60-\u1a7c\u1a7f\u1ab0-\u1aff\u1b00-\u1b7f"
    r"\u1b80-\u1b82\u1ba1-\u1bad\u1be6-\u1bf3\u1c24-\u1c37"
    r"\u1dc0-\u1dff\u20d0-\u20ff\ua802\ua806\ua80b"
    r"\ua823-\ua827\ua82c\ua880-\ua881\ua8b4-\ua8c5"
    r"\ua8e0-\ua8f1\ua8ff\ua926-\ua92d\ua947-\ua953"
    r"\ua980-\ua9df\ua9e5\uaa29-\uaa36\uaa43\uaa4c-\uaa4d"
    r"\uaa7b-\uaa7d\uaab0\uaab2-\uaab4\uaab7-\uaab8"
    r"\uaabe-\uaabf\uaac1\uabe3-\uabea\uabec-\uabed"
    r"\ufe20-\ufe2f])*",
    re.UNICODE)

BM25_K1 = 1.5
BM25_B = 0.75
RRF_K = 60
RERANK_VECTOR_WEIGHT = 0.6
RERANK_KEYWORD_WEIGHT = 0.4

# D-STAB4-3: keyword-pool prefilter bound. At most this many distinct
# non-stopword query terms are turned into `$contains` clauses (three
# case variants each, so at most 3 * this many clauses). Queries with
# more content terms are vanishingly rare in chat; the first N terms
# still prefilter, and the vector side covers the rest.
KEYWORD_PREFILTER_MAX_TERMS = 32


def _case_variants(term: str) -> list[str]:
    """Case variants of one lowercased query term for `$contains`.

    ChromaDB 1.5.9 sets ``PRAGMA case_sensitive_like = ON``, so
    ``where_document $contains`` is a case-SENSITIVE substring match
    while BM25 tokenizes case-insensitively. The three variants cover
    the casings real text uses — lowercase, sentence-initial
    Capitalised, UPPER/acronym — but a mixed-case token (``iPhone``,
    ``GitHub``) matches none of them: see ``keyword_where_document``.
    """
    return sorted({term, term.capitalize(), term.upper()})


# P22-RAG-EXTRACT: one-accent variants for the keyword prefilter.
# BM25 folds Latin diacritics ("cafe" scores "café"), but the
# $contains prefilter is an exact substring match, so a chunk whose
# only occurrence is accented was never prefetched when some other
# chunk matched the folded form literally (the empty-pool fallback
# only rescues the all-accented case). Variants with one accented
# letter cover café/naïve/façade-style words.
#
# P23-RAG-EXTRACT: two-accent words (résumé for "resume") and
# mixed-case words (GitHub/iPhone for a lowercase query) are covered
# by a fragment clause instead of enumerating accent combinations:
# a window of the term holding at most one accentable letter, with
# that letter's accented forms enumerated. However many accents the
# document's occurrence carries outside the window, and whatever
# casing its first letter uses (the window avoids position 0 when
# it can), one enumerated window form is a substring of it. The
# fragment is at least 3 chars so it stays distinctive in the
# bounded pool; a term with no such window (naive: every 3-window
# holds two accentable letters) relies on the one-accent variants,
# which cover its realistic single-accent form (naïve).
# P24-EXTRACT-RAG: å/æ/ø/œ/ł/đ/ð/ħ/ŋ/ŧ/ı join the variants —
# _fold_token maps them to plain letters, so the prefilter must be
# able to spell the document form ("soren" -> "søren") or the
# chunk is never prefetched for BM25 to score.
# P26-EXTRACT-RAG: Vietnamese stacked-tone letters, Greek tonos,
# Cyrillic ё and Turkish İ join the enumeration, matching the wider
# _fold_token below — a fold the prefilter cannot spell is a chunk
# BM25 never gets to score (the P22 lesson, one script further).
_ACCENT_VARIANTS = {
    # P27-EXTRACT-RAG: plain ă/â/ơ/ư join — được folds to "duoc"
    # but no variant could spell it without the horn letters.
    "a": "áàâäåæăắằẳẵặấầẩẫậảãạ",
    "e": "éèêëẻẽẹếềểễệ",
    "i": "íìîïıỉịİ",
    "o": "óòôöøœỏọốồổỗộớờởỡợõơ",
    "u": "úùûüủụứừửữựư",
    "y": "ýÿỳỵỷỹ", "n": "ñŋ", "c": "ç",
    "l": "ł", "d": "đð", "h": "ħ", "t": "ŧ",
    "α": "ά", "ε": "έ", "η": "ή", "ι": "ίϊΐ", "ο": "ό",
    "υ": "ύϋΰ", "ω": "ώ", "σ": "ς", "е": "ё",
}
_FRAGMENT_ACCENTABLE = frozenset("aeiouyncαεηιουω")
_PREFILTER_MAX_CLAUSES = 320
_PREFILTER_ACCENT_TERMS = 8


def _accent_variants(term: str) -> list[str]:
    out: list[str] = []
    for i, ch in enumerate(term):
        for accented in _ACCENT_VARIANTS.get(ch, ""):
            out.append(term[:i] + accented + term[i + 1:])
    return out


def _fragment_variants(term: str) -> list[str]:
    """Substring clauses covering multi-accent / mixed-case forms.

    Only for Latin terms with at least two accentable letters (the
    ones whose document form can differ from every case variant in
    more than one place). Returns the plain window plus its
    one-accent forms, lower and UPPER (plus Capitalised when the
    window starts the term, where sentence case changes it).
    """
    # P24: fragment windows count only the classic accentable
    # letters; the P24 fold letters (ł/đ/ħ/ŧ/ŋ/ı) are single-letter
    # substitutions that do not stack with accents, and counting
    # them left "github" (i+t+h+u) with no fragment window at all,
    # losing the P23 camelCase cover. Their forms are still
    # enumerated below via _ACCENT_VARIANTS.
    if sum(ch in _FRAGMENT_ACCENTABLE for ch in term) < 2:
        return []
    # P26: Greek terms fragment too (Αθήνα for "αθηνα"); other
    # scripts' document forms differ by inserted marks, which no
    # substring window can spell — P27 gives those a $regex clause
    # instead (see _spelling_regex).
    if not all(ord(ch) < 0x250 or 0x370 <= ord(ch) <= 0x3FF
               for ch in term):
        return []
    # Prefer a window past the first letter (capitalisation cannot
    # break it), then the longest, then the fewest accentable
    # letters, then the latest start.
    windows = [
        ((start > 0, length,
          -sum(ch in _FRAGMENT_ACCENTABLE
               for ch in term[start:start + length]),
          start), start, term[start:start + length])
        for length in range(3, len(term) + 1)
        for start in range(len(term) - length + 1)
        if sum(ch in _FRAGMENT_ACCENTABLE
               for ch in term[start:start + length]) <= 1
    ]
    if not windows:
        return []
    _, start, window = max(windows)
    forms = [window]
    for i, ch in enumerate(window):
        for accented in _ACCENT_VARIANTS.get(ch, ""):
            forms.append(window[:i] + accented + window[i + 1:])
    out: list[str] = []
    for form in forms:
        out.append(form)
        out.append(form.upper())
        if start == 0:
            out.append(form.capitalize())
    # P23: one interior capital in the plain window covers
    # camelCase occurrences (GitHub contains "tHub", iPhone
    # contains "Pho") that no lower/upper form matches. Accented
    # forms skip this — a window that is both accented and
    # camel-cased is not a realistic spelling.
    for i, ch in enumerate(window):
        if ch.isalpha():
            out.append(window[:i] + ch.upper() + window[i + 1:])
    return out


# P27-EXTRACT-RAG: the Phase 26 leftover — no $contains substring
# can spell a document form that inserts marks between letters
# (Arabic harakat كِتَابٌ, Hebrew niqqud שָׁלוֹם, tatweel كتــاب,
# Indic nukta/ZWJ क़ानून/क्‍ष) or substitutes two folded letters in
# one short word (được for "duoc", náïvé for "naive"). Chroma's
# where_document also accepts $regex (already used by memory
# store search), so those terms get one regex clause: each letter
# as its fold-equivalence class, with the dropped marks allowed
# optionally between letters. That spells every vocalisation of
# the word and the unmarked form too (marks are optional), so
# marked query / unmarked document and the reverse both prefetch.
# P28-EXTRACT-RAG: the Phase 27 leftovers close the same way, and
# the regex now covers the first few terms of every spaced script,
# not only marked ones — a soft hyphen can be inserted into any
# Latin word ("hel\u00adlo"), a ligature can replace any letter
# run ("oﬃce", "ﷲ" for "الله"), and multi-letter folds (ß->ss,
# æ->ae) and compatibility letters (𝐡, Ⓗ) are document forms no
# substring clause spells either. Bounded to the same first
# _PREFILTER_ACCENT_TERMS terms as accent enumeration (a regex
# clause scans); later terms keep substring clauses, and every
# caller already falls back to the unfiltered pool if a clause
# fails, so a store without $regex degrades instead of breaking.
_REGEX_MARKS = (
    "[\u0300-\u036f\u0591-\u05c7\u0610-\u061a\u0640"
    "\u064b-\u065f\u0670\u06d6-\u06ed"
    "\u093c\u09bc\u0a3c\u0abc\u0b3c\u0cbc"
    "\u00ad\u200b\u2060"
    # P30-EXTRACT-RAG: bidi/format controls and variation
    # selectors inside a word are extraction decoration, like
    # the soft hyphen — tokenize joins across them, so the
    # prefilter must spell across them too.
    "\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff"
    "\ufe00-\ufe0f"
    "\u1ab0-\u1aff\u1dc0-\u1dff\u200c\u200d"
    "\u20d0-\u20ff\ufe20-\ufe2f]*"
)
# P29-EXTRACT-RAG: a compound separator between letters is the
# same word spelled joined or split (well-known/wellknown,
# Node.js/nodejs, e-mail/email, snake_case, TCP/IP) — the
# recorded P28 leftover. tokenize emits the joined compound, so
# the prefilter must spell the split form or the chunk BM25
# would score is never fetched. A space is NOT a separator
# here: "hell o" is two words, not "hello".
_REGEX_BETWEEN = (
    f"(?:{_REGEX_MARKS}|[-\u2010\u2011][ \t]*\n[ \t]*"
    f"|[-._/'\u2019\u02bc\u2010\u2011\u2012"
    f"\u2013\u2014\u2015\u00b7\u2024\u2212\u2044\uff0f\uff3f]"
    f"+{_REGEX_MARKS})"
)  # P31: a line-break hyphen (exam-\nple) joins like a soft hyphen
# Fold-equivalence classes beyond _ACCENT_VARIANTS: the Arabic and
# Hebrew spellings _fold_token maps together.
_REGEX_EQUIV = {
    "ا": "اأإآٱ", "ه": "هةہھ", "ي": "يىئیےۓ", "و": "وؤ", "ك": "كک",
    "כ": "כך", "מ": "מם", "נ": "נן", "פ": "פף", "צ": "צץ",
}
# P30-EXTRACT-RAG: variant-letter families _fold_token maps
# together, spelled here so the prefilter can fetch them —
# Ethiopic homophone series (ሠ/ሰ, ሐ/ኀ/ሀ, ዐ/አ, ጸ/ፀ), the three
# Georgian scripts (Mkhedruli/Asomtavruli/Nuskhuri/Mtavruli),
# and multi-character spellings of a folded run: Malayalam
# chillu letters (ൻ for ന്) and Indic anusvara spellings
# (हिंदी for हिन्दी, candrabindu हँसी for हंसी).
_ETHIOPIC_FOLD: dict[str, str] = {}
for _variant, _base in ((0x1220, 0x1230), (0x1210, 0x1200),
                        (0x1280, 0x1200), (0x12D0, 0x12A0),
                        (0x1338, 0x1340)):
    for _offset in range(8):
        _ETHIOPIC_FOLD[chr(_variant + _offset)] = \
            chr(_base + _offset)
        _REGEX_EQUIV[chr(_base + _offset)] = \
            _REGEX_EQUIV.get(chr(_base + _offset),
                             chr(_base + _offset)) \
            + chr(_variant + _offset)
_GEORGIAN_FOLD: dict[str, str] = {}
for _code in range(0x10D0, 0x1100):
    _forms = ""
    if _code <= 0x10F5:
        _forms += chr(_code - 0x30)      # Asomtavruli
    if _code <= 0x10FA:
        _forms += chr(_code + 0x1C30)    # Nuskhuri
    _forms += chr(_code + 0xBC0)         # Mtavruli
    _REGEX_EQUIV[chr(_code)] = chr(_code) + _forms
    for _form in _forms:
        _GEORGIAN_FOLD[_form] = chr(_code)
_CHILLU = {"ൺ": "ണ്", "ൻ": "ന്", "ർ": "ര്",
           "ൽ": "ല്", "ൾ": "ള്", "ൿ": "ക്"}
_SPELLING_ALTERNATIVES: dict[str, list[str]] = {
    folded: [chillu] for chillu, folded in _CHILLU.items()}
_INDIC_BASES = (0x0900, 0x0980, 0x0A00, 0x0A80, 0x0B00,
                0x0C00, 0x0C80, 0x0D00)
# Nasal of each varga, by the consonant that follows it.
_VARGA_NASAL = {}
for _nasal, _members in ((0x19, (0x15, 0x16, 0x17, 0x18)),
                         (0x1E, (0x1A, 0x1B, 0x1C, 0x1D)),
                         (0x23, (0x1F, 0x20, 0x21, 0x22)),
                         (0x28, (0x24, 0x25, 0x26, 0x27)),
                         (0x2E, (0x2A, 0x2B, 0x2C, 0x2D))):
    for _member in _members:
        _VARGA_NASAL[_member] = _nasal
for _base in _INDIC_BASES:
    _anusvara = chr(_base + 0x02)
    _SPELLING_ALTERNATIVES.setdefault(_anusvara, []).append(
        chr(_base + 0x01))  # candrabindu spelling
    for _member, _nasal in _VARGA_NASAL.items():
        _SPELLING_ALTERNATIVES.setdefault(
            _anusvara + chr(_base + _member), []).append(
            chr(_base + _nasal) + chr(_base + 0x4D)
            + chr(_base + _member))
# Arabic presentation forms (ﻛﺘﺎﺏ in old PDFs) fold to their base
# letters, so the regex class for a letter includes its
# presentation spellings.
_PRESENTATION_FORMS: dict[str, str] = {}
for _lo, _hi in ((0xFB50, 0xFDFF), (0xFE70, 0xFEFF)):
    for _code in range(_lo, _hi + 1):
        _base = unicodedata.normalize("NFKC", chr(_code))
        if len(_base) == 1 and _base != chr(_code):
            _PRESENTATION_FORMS[_base] = \
                _PRESENTATION_FORMS.get(_base, "") + chr(_code)

# P28-EXTRACT-RAG: compatibility spellings of one folded letter
# (𝐡/Ⓗ/ℎ/ʰ/ｈ for "h", ⓶/⑹ for "6") and ligature spellings of a
# folded letter run (ﬃ for "ffi", ﷲ for "الله", ß for "ss").
_COMPAT_FORMS: dict[str, str] = {}
_LIGATURE_FORMS: dict[str, str] = {
    "ss": "ßẞ", "ae": "æÆäÄ", "oe": "œŒöÖøØ", "th": "þÞ",
    # P30-EXTRACT-RAG: Germanic digraph spellings (Mueller for
    # Müller, Soeren for Søren, Schaefer for Schäfer) — tokenize
    # emits the digraph variant, the prefilter spells the
    # umlaut form.
    "ue": "üÜ", "aa": "åÅ",
}
_EQUIV_REVERSE = {form: base for base, forms in _REGEX_EQUIV.items()
                  for form in forms}
for _lo, _hi in ((0x00C0, 0x024F), (0x02B0, 0x02FF),
                 (0x0370, 0x04FF), (0x1E00, 0x1EFF),
                 (0x2070, 0x209F),
                 (0x2100, 0x214F), (0x2460, 0x24FF),
                 (0x2E80, 0x2FDF),
                 (0x3300, 0x33FF), (0xFB00, 0xFB4F),
                 (0xFB50, 0xFDFF), (0xFE70, 0xFEFF),
                 (0xFF01, 0xFF5E), (0x1D400, 0x1D7FF),
                 (0x1F100, 0x1F1FF)):
    for _code in range(_lo, _hi + 1):
        _char = chr(_code)
        _base = unicodedata.normalize("NFKC", _char)
        _decomposed = unicodedata.normalize("NFKD", _char)
        if len(_decomposed) > 1 and _decomposed[0].isalnum() \
                and all(unicodedata.combining(c)
                        for c in _decomposed[1:]):
            # Accented letter (ř, š, ğ, ѐ) folding to its base:
            # the regex class for the base must spell it, or a
            # two-accent word (dvořák) is never prefetched.
            _key = _EQUIV_REVERSE.get(
                _decomposed[0], _decomposed[0].casefold())
            if _char not in _COMPAT_FORMS.get(_key, ""):
                _COMPAT_FORMS[_key] = \
                    _COMPAT_FORMS.get(_key, "") + _char
            continue
        _digit = unicodedata.digit(_char, None)
        if _digit is not None and _base == _char:
            # Circled digits ⓵-⓾ have a numeric value but no
            # decomposition; they still fold to the digit.
            _key = str(_digit)
            if _char not in _COMPAT_FORMS.get(_key, ""):
                _COMPAT_FORMS[_key] = \
                    _COMPAT_FORMS.get(_key, "") + _char
            continue
        _stripped = "".join(
            ch for ch in _base.strip("().")
            if not unicodedata.combining(ch))
        if len(_stripped) == 1 and _stripped.isalnum() \
                and _base != _char:
            _key = _EQUIV_REVERSE.get(_stripped, _stripped.casefold())
            if _char not in _COMPAT_FORMS.get(_key, ""):
                _COMPAT_FORMS[_key] = \
                    _COMPAT_FORMS.get(_key, "") + _char
        elif len(_base) > 1 and all(
                ch.isalnum() or unicodedata.combining(ch)
                for ch in _base):
            _key = "".join(
                _EQUIV_REVERSE.get(ch, ch)
                for ch in _base.casefold()
                if not unicodedata.combining(ch))
            if len(_key) > 1 and _char not in \
                    _LIGATURE_FORMS.get(_key, ""):
                _LIGATURE_FORMS[_key] = \
                    _LIGATURE_FORMS.get(_key, "") + _char


# P30-EXTRACT-RAG: degree units fold to the plain letter
# (30℃ -> 30c) and fraction characters expand to their digits
# (½ -> 1/2); spell both document forms in the prefilter.
_COMPAT_FORMS["c"] = _COMPAT_FORMS.get("c", "") + "℃"
_COMPAT_FORMS["f"] = _COMPAT_FORMS.get("f", "") + "℉"
_FRACTIONS = {"½": "1/2", "¼": "1/4", "¾": "3/4", "⅓": "1/3",
              "⅔": "2/3", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8",
              "⅞": "7/8", "⅕": "1/5", "⅖": "2/5", "⅗": "3/5",
              "⅘": "4/5", "⅙": "1/6", "⅚": "5/6", "⅐": "1/7",
              "⅑": "1/9", "⅒": "1/10", "↉": "0/3"}
for _fraction, _digits in _FRACTIONS.items():
    _COMPAT_FORMS[_digits[0]] = \
        _COMPAT_FORMS.get(_digits[0], "") + _fraction


def _char_class_pattern(ch: str) -> str:
    equiv = _REGEX_EQUIV.get(ch) or _ACCENT_VARIANTS.get(ch, "")
    forms = {ch, *equiv, *_COMPAT_FORMS.get(ch, "")}
    for form in list(forms):
        forms.update(_PRESENTATION_FORMS.get(form, ""))
        upper = form.upper()
        if len(upper) == 1:
            forms.add(upper)
    if len(forms) == 1:
        return re.escape(ch)
    return "[" + "".join(
        re.escape(form) for form in sorted(forms)) + "]"


def _spelling_regex(term: str) -> str | None:
    """A $regex pattern spelling every folded document form of
    *term*: marks/invisibles optionally between letters, each
    letter as its fold-equivalence class, and ligature/multi-
    letter-fold characters in place of the run they fold from.
    None for terms the substring clauses already spell (one
    character, spaceless-script n-grams, very long terms)."""
    if not 2 <= len(term) <= 40:
        return None
    if not all(ord(ch) < 0x250 or 0x370 <= ord(ch) <= 0x52F
               or 0x590 <= ord(ch) <= 0xDFF
               or 0x10A0 <= ord(ch) <= 0x10FF
               or 0x1200 <= ord(ch) <= 0x137F
               or 0x1E00 <= ord(ch) <= 0x1FFF for ch in term):
        return None
    # Ligature alternatives branch the pattern; real words carry
    # at most a couple. Past that, keep the mark/class spelling.
    multi_at = [pos for pos in range(len(term))
                for size in range(1, min(9, len(term) - pos + 1))
                if term[pos:pos + size] in _LIGATURE_FORMS
                or term[pos:pos + size] in _SPELLING_ALTERNATIVES]
    use_multi = len(multi_at) <= 4
    memo: dict[int, str] = {}

    def build(pos: int) -> str:
        if pos == len(term):
            return ""
        if pos in memo:
            return memo[pos]
        alternatives = []
        if use_multi:
            for size in range(1, min(9, len(term) - pos + 1)):
                ligatures = _LIGATURE_FORMS.get(term[pos:pos + size])
                if ligatures:
                    rest = build(pos + size)
                    marks = _REGEX_BETWEEN if rest else ""
                    alternatives.append(
                        "[" + "".join(re.escape(c) for c in ligatures)
                        + "]" + marks + rest)
                # P30-EXTRACT-RAG: multi-character spellings of
                # a folded run (chillu, anusvara conjuncts).
                for spelling in _SPELLING_ALTERNATIVES.get(
                        term[pos:pos + size], []):
                    rest = build(pos + size)
                    marks = _REGEX_BETWEEN if rest else ""
                    alternatives.append(
                        re.escape(spelling) + marks + rest)
        rest = build(pos + 1)
        marks = _REGEX_BETWEEN if rest else ""
        alternatives.append(
            _char_class_pattern(term[pos]) + marks + rest)
        pattern = alternatives[0] if len(alternatives) == 1 else \
            "(?:" + "|".join(alternatives) + ")"
        memo[pos] = pattern
        return pattern

    return build(0)


# P29-EXTRACT-RAG: hiragana/katakana are two spellings of one
# word (とうきょう/トウキョウ); _fold_token folds katakana to
# hiragana, so the prefilter needs the katakana (and halfwidth
# katakana) substring forms of a kana term or the chunk is
# never fetched for BM25 to score.
_HALFWIDTH_KANA = {}
for _code in range(0xFF66, 0xFFA0):
    _full = unicodedata.normalize("NFKC", chr(_code))
    if len(_full) == 1 and _full not in _HALFWIDTH_KANA:
        _HALFWIDTH_KANA[_full] = chr(_code)


def _kana_variants(term: str) -> list[str]:
    if not any("\u3041" <= ch <= "\u3096" for ch in term):
        return []
    katakana = "".join(
        chr(ord(ch) + 0x60) if "\u3041" <= ch <= "\u3096" else ch
        for ch in term)
    variants = [katakana]
    if all(ch in _HALFWIDTH_KANA or not ("\u30a1" <= ch <= "\u30ff")
           for ch in katakana):
        variants.append("".join(
            _HALFWIDTH_KANA.get(ch, ch) for ch in katakana))
    # P30-EXTRACT-RAG: _fold_token folds homophone kana
    # (づ->ず, ぢ->じ, を->お) and small kana to large
    # (ゃ->や); spell the unfolded document forms too.
    homophone = term.translate(str.maketrans(
        {"ず": "づ", "じ": "ぢ", "お": "を"}))
    if homophone != term:
        variants.append(homophone)
    small = term.translate(str.maketrans(
        {"あ": "ぁ", "い": "ぃ", "う": "ぅ", "え": "ぇ", "お": "ぉ",
         "つ": "っ", "や": "ゃ", "ゆ": "ゅ", "よ": "ょ", "わ": "ゎ"}))
    if small != term:
        variants.append(small)
    return variants


def keyword_where_document(  # noqa: PLR0912, PLR0915 — one branch per spelling family
        query: str) -> dict[str, object] | None:
    """A ``where_document`` clause matching docs BM25 could score > 0.

    Returns ``None`` when the query has no non-stopword terms (BM25
    would score every candidate 0, so the keyword side contributes
    nothing and the caller should skip the pool fetch entirely).
    Otherwise an ``$or`` of ``$contains`` over the case variants of
    each term (see ``_case_variants``), the raw query tokens as
    typed, fragment clauses and one-accent variants of the first
    few terms (P22/P23-RAG-EXTRACT; clause count capped), plus a
    ``$regex`` spelling clause for the first few terms
    (P27-EXTRACT-RAG marked forms; P28-EXTRACT-RAG soft-hyphen
    insertion, ligature-only spellings, multi-letter and
    compatibility-letter folds in every spaced script).

    The clause is a SUPERSET filter for the BM25>0 set modulo the
    documented gaps: terms past the first few, one-character
    terms and spaceless-script n-grams rely on substring clauses,
    so an exotic spelling of those can still be missed by the
    keyword side. The vector side is
    case/accent-insensitive (embedding), so such a document is
    still found semantically unless it is also outside the vector
    pool; and callers fall back to the unfiltered pool when the
    prefilter matches nothing at all.
    """
    terms = list(dict.fromkeys(tokenize(query)))[:KEYWORD_PREFILTER_MAX_TERMS]
    if not terms:
        return None
    variants: list[str] = []
    regex_variants: list[str] = []
    seen: set[str] = set()

    def add(variant: str) -> None:
        if variant not in seen and len(variants) + len(regex_variants) \
                < _PREFILTER_MAX_CLAUSES:
            seen.add(variant)
            variants.append(variant)

    def add_regex(pattern: str) -> None:
        if pattern not in seen and len(variants) + len(regex_variants) \
                < _PREFILTER_MAX_CLAUSES:
            seen.add(pattern)
            regex_variants.append(pattern)

    for term in terms:
        for variant in _case_variants(term):
            add(variant)
    for term in terms:
        for variant in _kana_variants(term):
            add(variant)
    # P28-EXTRACT-RAG: spelling regex clauses early, so the cap
    # cannot starve them — they are the only clauses that can
    # spell a vocalised, soft-hyphen-split or ligature document.
    for term in terms[:_PREFILTER_ACCENT_TERMS]:
        pattern = _spelling_regex(term)
        if pattern:
            add_regex(pattern)
        elif len(term) == 1:
            # One-character terms get no regex (it would match
            # everywhere); their compatibility spellings (⓶ for
            # "6") are cheap substring clauses instead.
            for form in _COMPAT_FORMS.get(term, ""):
                add(form)
    # Raw query tokens keep their accents ("résumé" typed with
    # accents prefetches the accented chunk BM25 will score) and
    # their exact casing (P23: "GitHub"/"iPhone" as typed — the
    # case variants of the folded form match neither).
    term_set = set(terms)
    for raw in _TOKEN_RE.findall(query):
        if _fold_token(raw) in term_set:
            add(raw)
            for variant in _case_variants(raw.casefold()):
                add(variant)
    # P26-EXTRACT-RAG: document spellings of the folded term that
    # case/accent variants cannot spell — fullwidth Latin, Indic /
    # Arabic-Indic digits, comma-grouped numbers (western and
    # Indian lakh grouping) and contraction apostrophes ("dont"
    # prefetches "don't"). Bounded to the first few terms like the
    # accent enumeration below.
    for term in terms[:_PREFILTER_ACCENT_TERMS]:
        if term.isascii() and term.isalpha():
            for variant in _case_variants(term):
                add("".join(chr(ord(ch) + 0xFEE0) for ch in variant))
            cut = None
            if term.endswith("nt") and len(term) > 3:
                cut = len(term) - 1
            elif term.endswith(("ll", "re", "ve")) and len(term) > 3:
                cut = len(term) - 2
            elif term.endswith(("s", "d", "m")) and len(term) > 2:
                cut = len(term) - 1
            if cut:
                for mark in ("'", "\u2019", "\u02bc"):
                    add(term[:cut] + mark + term[cut:])
                    add((term[:cut] + mark + term[cut:]).capitalize())
        # P30-EXTRACT-RAG: tech spellings tokenize folds
        # (C++ -> cpp, .NET -> dotnet); spell the document form.
        for variant in {"cpp": ("C++", "c++"),
                        "csharp": ("C#", "c#"),
                        "fsharp": ("F#", "f#"),
                        "dotnet": (".NET", ".net")}.get(term, ()):
            add(variant)
        # P31-EXTRACT-RAG: inflected document forms a substring
        # clause cannot spell from the base term (city -> cities,
        # child -> children, make -> making); BM25 scores them via
        # the stem variant tokenize emits for the document form.
        for variant in _inflected_forms(term):
            for cased in _case_variants(variant):
                add(cased)
        # Symbol spellings of spelled-out query terms (percent
        # -> %, ohms -> Ω, rupees -> ₹); _prepare folds the
        # symbol side to the word for BM25.
        for variant in _SYMBOL_FORMS.get(term, ()):
            add(variant)
        # P32-EXTRACT-RAG: document spellings no variant term
        # substring-spells (half -> 1/2, not -> don't,
        # website -> web site, 21 -> twenty one).
        for variant in _PREFILTER_FORMS.get(term, ()):
            add(variant)
        # P33-EXTRACT-RAG: phrase spellings of digit and
        # clock-time canonicals (500000 -> five lakh,
        # time1500 -> 3 pm / 15:00).
        for variant in _digit_phrase_forms(term):
            add(variant)
            add(variant.capitalize())
        for variant in _time_prefilter_forms(term):
            add(variant)
        # P38-EXTRACT-RAG: date spellings, and glued
        # watt/volt document forms (60w for "60 watt").
        for variant in _date_prefilter_forms(term):
            add(variant)
        if term == "watt":
            add_regex(r"\d\s*w\b")
        elif term == "volt":
            add_regex(r"\d\s*v\b")
        # P34-EXTRACT-RAG: period-phrase spellings of a
        # period canonical (period14d -> fortnight/14 days).
        for variant in _PERIOD_PREFILTER_FORMS.get(term, ()):
            add(variant)
        # P35-EXTRACT-RAG: frequency-phrase spellings.
        for variant in _FREQUENCY_PREFILTER_FORMS.get(term, ()):
            add(variant)
        # P36-EXTRACT-RAG: duration-phrase spellings.
        for variant in _DURATION_PREFILTER_FORMS.get(term, ()):
            add(variant)
        dur_match = re.fullmatch(r"dur(\d+)m", term)
        if dur_match:
            add(f"{dur_match.group(1)} minutes")
            add(f"{dur_match.group(1)} mins")
            total = int(dur_match.group(1))
            if total % 60 == 0:
                add(f"{total // 60} hours")
            elif total % 30 == 0:
                # P37-EXTRACT-RAG: 1.5 hours is 90 minutes
                # spelled decimal; spell it back.
                add(f"{total / 60:g} hours")
                add(f"{total / 60:g} hrs")
        if term.isdigit() and len(term) >= 4 and not term.startswith("0"):
            add(f"{int(term):,}")
            head, tail = term[:-3], term[-3:]
            groups = []
            while len(head) > 2:
                groups.insert(0, head[-2:])
                head = head[:-2]
            if head:
                groups.insert(0, head)
            add(",".join([*groups, tail]))
            # P30-EXTRACT-RAG: NBSP-grouped numbers (1 000 with
            # a narrow/no-break space) fold to the digits too.
            western = f"{int(term):,}"
            for space in ("\u00a0", "\u202f", "\u2009"):
                add(western.replace(",", space))
        if term.isdigit():
            for zero in ("\u0966", "\u0660"):  # Devanagari, Arabic-Indic
                add("".join(chr(ord(zero) + int(ch)) for ch in term))
        if term.isalnum() and any(ch.isdigit() for ch in term) \
                and any(ch.isalpha() for ch in term):
            # P27-EXTRACT-RAG: subscript/superscript/circled digit
            # spellings (CO₂ for "co2") fold in BM25; spell them.
            for digits in ("₀₁₂₃₄₅₆₇₈₉", "⁰¹²³⁴⁵⁶⁷⁸⁹",
                           "⓪①②③④⑤⑥⑦⑧⑨"):
                variant = "".join(
                    digits[int(ch)] if ch.isdigit() else ch
                    for ch in term)
                for cased in _case_variants(variant):
                    add(cased)
    # P37-EXTRACT-RAG: canonical spellings for every canonical
    # term, not only the first few — "1.5 hours" tokenises to
    # 1/one/5/five variants that pushed dur90m past the accent
    # cap, so the 90-minutes document was never prefetched.
    for term in terms:
        if not re.fullmatch(
                r"(?:period|freq|dur|time|date|datemd)[0-9a-z]+",
                term):
            continue
        for variant in _date_prefilter_forms(term):
            add(variant)
        for variant in _PERIOD_PREFILTER_FORMS.get(term, ()):
            add(variant)
        for variant in _FREQUENCY_PREFILTER_FORMS.get(term, ()):
            add(variant)
        for variant in _DURATION_PREFILTER_FORMS.get(term, ()):
            add(variant)
        for variant in _time_prefilter_forms(term):
            add(variant)
        dur_match = re.fullmatch(r"dur(\d+)m", term)
        if dur_match:
            total = int(dur_match.group(1))
            add(f"{total} minutes")
            add(f"{total} mins")
            if total % 60 == 0:
                add(f"{total // 60} hours")
            elif total % 30 == 0:
                add(f"{total / 60:g} hours")
                add(f"{total / 60:g} hrs")
    # Fragment clauses before one-accent enumeration, so the cap
    # cannot starve a later term's multi-accent cover.
    for term in terms[:_PREFILTER_ACCENT_TERMS]:
        for variant in _fragment_variants(term):
            add(variant)
    for term in terms[:_PREFILTER_ACCENT_TERMS]:
        for variant in _accent_variants(term):
            for cased in _case_variants(variant):
                add(cased)
    ors = [{"$contains": variant} for variant in variants]
    ors += [{"$regex": pattern} for pattern in regex_variants]
    if len(ors) == 1:
        return ors[0]
    return {"$or": ors}


_FOLD_TRANSLATE = str.maketrans({
    "ø": "o", "æ": "ae", "œ": "oe", "ł": "l", "đ": "d", "ð": "d",
    "þ": "th", "ħ": "h", "ŋ": "n", "ı": "i", "ŧ": "t", "ƒ": "f",
    # P26-EXTRACT-RAG: Greek final sigma is the same letter as σ;
    # Arabic alef/ya/ta-marbuta spelling variants are the same word
    # to a searcher (أحمد/احمد, مدرسة/مدرسه); tatweel is decoration.
    "ς": "σ",
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي",
    "ة": "ه", "ؤ": "و", "ئ": "ي", "ـ": "",
    # P27-EXTRACT-RAG: Hebrew final forms are the same letters as
    # their regular forms (שלום/שלומ, like final sigma); Persian
    # ک/ی/ہ and Arabic ك/ي/ه are the same letters typed on
    # different keyboards (کتاب/كتاب). A soft hyphen is extraction
    # decoration inside a word, never a letter.
    "ך": "כ", "ם": "מ", "ן": "נ", "ף": "פ", "ץ": "צ",
    "ک": "ك", "ی": "ي", "ہ": "ه", "\u00ad": "",
    # P30-EXTRACT-RAG: Urdu do-chashmi he and bari ye are the
    # same letters as ہ/ی typed on another keyboard.
    "ھ": "ه", "ے": "ي", "ۓ": "ي",
})

# P26-EXTRACT-RAG: marks that are vocalisation/decoration in their
# script, dropped by the fold: Hebrew niqqud, Arabic harakat, and
# the combining-diacritical blocks (a decomposed Latin/Greek accent
# whose base letter folded separately, e.g. Turkish İ casefolds to
# i + combining dot above). Indic vowel signs are NOT here — they
# are meaning (कि != का) and stay.
_FOLD_DROP_RANGES = (
    (0x0300, 0x036F), (0x0591, 0x05BD), (0x05BF, 0x05BF),
    (0x05C1, 0x05C2), (0x05C4, 0x05C7),
    (0x0610, 0x061A), (0x064B, 0x065F), (0x0670, 0x0670),
    (0x06D6, 0x06ED), (0x1AB0, 0x1AFF), (0x1DC0, 0x1DFF),
    (0x20D0, 0x20FF), (0xFE20, 0xFE2F),
)
# Indic nukta signs (क़/क): the dot distinguishes loanword sounds
# many typists omit, so search folds it like an accent.
_NUKTA = frozenset("\u093c\u09bc\u0a3c\u0abc\u0b3c\u0cbc")


# P30-EXTRACT-RAG: Indic anusvara spellings — हिंदी and हिन्दी,
# संगम and सङ्गम are one word spelled two ways, and candrabindu
# (हँसी) is typed as anusvara (हंसी) on most keyboards. The
# nasal+virama conjunct canonicalises to anusvara in the fold;
# the prefilter spells the conjunct back (see
# _SPELLING_ALTERNATIVES).
_ANUSVARA_RES = tuple(
    (re.compile(
        "[" + "".join(chr(base + nasal)
                      for nasal in (0x19, 0x1E, 0x23, 0x28, 0x2E))
        + "]" + chr(base + 0x4D)
        + "(?=[" + chr(base + 0x15) + "-" + chr(base + 0x39) + "])"),
     chr(base + 0x02), chr(base + 0x01))
    for base in _INDIC_BASES)
_KANA_FOLD = str.maketrans({
    "ぁ": "あ", "ぃ": "い", "ぅ": "う", "ぇ": "え", "ぉ": "お",
    "っ": "つ", "ゃ": "や", "ゅ": "ゆ", "ょ": "よ", "ゎ": "わ",
    "づ": "ず", "ぢ": "じ", "を": "お", "ゐ": "い", "ゑ": "え",
    "ゕ": "か", "ゖ": "け",
})


@lru_cache(maxsize=8192)
def _fold_token(token: str) -> str:  # noqa: PLR0912, PLR0915 — one branch per script family
    """Case-fold one token for search: strip the diacritics a
    searcher omits so "cafe" finds "café", "tieng" finds "Tiếng",
    "αθηνα" finds "Αθήνα", "елка" finds "Ёлка", "كتاب" finds
    "كِتَابٌ", "שלום" finds "שָׁלוֹם", "hello" finds "Ｈｅｌｌｏ",
    "2026" finds "२०२६" and "कानून" finds "क़ानून" (P26; Latin
    accents since P21, non-decomposing letters since P24).

    Deliberately conservative where a mark is a letter: Cyrillic
    й stays distinct from и, Indic vowel signs stay, Thai/Lao/
    Khmer/Myanmar tone and vowel marks stay — only the
    vocalisation/decoration marks above are dropped."""
    # P23-RAG-EXTRACT: NFC first, so a decomposed accent
    # (e + combining acute, as some filesystems/editors store it)
    # composes to the letter the fold below understands instead of
    # failing the range check and staying unfolded. NFC also
    # recomposes decomposed Hangul jamo.
    folded = unicodedata.normalize("NFC", token.casefold())
    # P30-EXTRACT-RAG: a micro unit (µg, µl) is typed "ug" on
    # an ASCII keyboard; only the unit shape folds, Greek words
    # containing μ are untouched.
    if len(folded) >= 2 and folded[0] in ("µ", "μ") \
            and folded[1:].isascii() and folded[1:].isalpha() \
            and len(folded) <= 4:
        return "u" + folded[1:]
    if all(ord(ch) < 0x250 for ch in folded):
        folded = "".join(
            ch for ch in unicodedata.normalize("NFKD", folded)
            if not unicodedata.combining(ch))
        return folded.translate(_FOLD_TRANSLATE)
    indic = any(0x900 <= ord(ch) <= 0xDFF for ch in folded)
    if indic:
        for pattern, anusvara, candrabindu in _ANUSVARA_RES:
            folded = pattern.sub(anusvara, folded).replace(
                candrabindu, anusvara)
    # P27-EXTRACT-RAG: joiner spellings fold in Arabic-script words
    # too (Persian می‌خواهم typed with or without ZWNJ is one word).
    joiner_folds = indic or any(
        0x590 <= ord(ch) <= 0x8FF for ch in folded)
    out: list[str] = []
    for ch in folded:
        code = ord(ch)
        if ch in ("\u200c", "\u200d"):
            # Joiner spellings of one Indic/Arabic word (क्‍ष/क्ष)
            # fold together; elsewhere the joiner is cluster
            # structure for spaceless scripts and stays.
            if not joiner_folds:
                out.append(ch)
            continue
        if ch in ("\u00ad", "\u200b", "\u2060", "\ufeff",
                  "\u061c", "\u200e", "\u200f") \
                or 0x202A <= code <= 0x202E \
                or 0x2066 <= code <= 0x2069 \
                or 0xFE00 <= code <= 0xFE0F:
            continue  # extraction decoration, never a letter
        if ch in _CHILLU:
            # P30-EXTRACT-RAG: Malayalam chillu letters are the
            # consonant+virama spelling in one codepoint.
            out.append(_CHILLU[ch])
            continue
        if ch in _ETHIOPIC_FOLD:
            out.append(_ETHIOPIC_FOLD[ch])
            continue
        if ch in _GEORGIAN_FOLD:
            out.append(_GEORGIAN_FOLD[ch])
            continue
        if ch in ("℃", "℉"):
            out.append("c" if ch == "℃" else "f")
            continue
        if ch in ("々", "ゝ", "ゞ", "ヽ", "ヾ") and out:
            # Iteration marks repeat the previous character
            # (人々 is 人人 spelled short).
            out.append(out[-1][-1])
            continue
        if ch == "〻" and out:
            out.append("".join(out)[-2:])
            continue
        if 0xFB50 <= code <= 0xFDFF or 0xFE70 <= code <= 0xFEFF:
            # P27-EXTRACT-RAG: Arabic presentation forms (ﻛﺘﺎﺏ, ﷲ
            # in old PDFs) are the base letters in disguise.
            out.append(_fold_token(
                unicodedata.normalize("NFKC", ch)))
            continue
        if 0x2160 <= code <= 0x2188 or 0x02B0 <= code <= 0x02FF \
                or 0x2070 <= code <= 0x209F \
                or 0x2100 <= code <= 0x214F \
                or 0x2460 <= code <= 0x24FF \
                or 0x2E80 <= code <= 0x2FDF \
                or 0x3300 <= code <= 0x33FF \
                or 0xFB00 <= code <= 0xFB4F \
                or 0x1D400 <= code <= 0x1D7FF \
                or 0x1F100 <= code <= 0x1F1FF:
            # P28-EXTRACT-RAG: compatibility letters/digits are the
            # base letters in disguise — mathematical alphanumerics
            # (𝐡), circled/parenthesised letters and digits past
            # ⓪ (Ⓗ, ⒜, ⓶, ⑴), letterlike forms (ℎ), modifier
            # letters (ʰ), square units (㎏), Latin/Hebrew
            # ligatures (ﬃ, שׁ) and Roman numerals (Ⅷ) fold to
            # what a searcher types. Only a decomposition that is
            # letters/digits (plus combining marks, or the
            # parentheses/dot of ⑴/⒈) folds; ℃/½ stay as they are.
            compat = unicodedata.normalize("NFKC", ch)
            if compat == ch:
                digit = unicodedata.digit(ch, None)
                out.append(str(digit) if digit is not None else ch)
                continue
            stripped = compat.strip("().")
            if stripped and all(
                    c.isalnum() or unicodedata.combining(c)
                    for c in stripped):
                out.append(_fold_token(stripped))
                continue
            out.append(ch)
            continue
        if ch in _NUKTA:
            continue
        if any(lo <= code <= hi for lo, hi in _FOLD_DROP_RANGES):
            continue
        if 0x3041 <= code <= 0x30F6:
            # P29-EXTRACT-RAG: katakana folds to hiragana — two
            # spellings of one Japanese word, like final sigma.
            # P30-EXTRACT-RAG: homophone kana (づ/ず, ぢ/じ,
            # を/お) and small kana (ゃ/や) fold too.
            hira = chr(code - 0x60) if code >= 0x30A1 else ch
            out.append(hira.translate(_KANA_FOLD))
            continue
        if 0xFF01 <= code <= 0xFF5E:  # fullwidth ASCII
            ch = chr(code - 0xFEE0)  # noqa: PLW2901 — folded form
            code = ord(ch)
        elif 0xFF66 <= code <= 0xFF9D:  # halfwidth katakana
            # Through the fold, so ｶﾀｶﾅ lands on hiragana too.
            out.append(_fold_token(
                unicodedata.normalize("NFKC", ch)))
            continue
        if unicodedata.category(ch) == "Nd":
            out.append(str(unicodedata.digit(ch)))
            continue
        if ch == "ё":
            out.append("е")
            continue
        # Latin (incl. Vietnamese stacked tones), Greek tonos:
        # decompose and keep the base letter(s) only.
        if code < 0x250 or 0x370 <= code <= 0x3FF \
                or 0x1E00 <= code <= 0x1FFF:
            out.append("".join(
                c for c in unicodedata.normalize("NFKD", ch)
                if not unicodedata.combining(c)))
            continue
        out.append(ch)
    return unicodedata.normalize(
        "NFC", "".join(out)).translate(_FOLD_TRANSLATE)


# P24-EXTRACT-RAG: scripts written without spaces (Han, kana,
# Hangul compounds) tokenised as one giant token, so a query phrase
# never equalled any document token and BM25 scored every CJK
# document 0 — keyword search simply did not exist for that text.
# Such runs emit character bigrams (the usual dictionary-free
# segmentation) plus unigrams, bigrams first so the $contains
# prefilter spends its clause budget on the distinctive forms.
_CJK_RE = re.compile(
    "[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
    "\uac00-\ud7af]")

# P25-EXTRACT-RAG: the other spaceless scripts — Thai, Lao, Khmer,
# Myanmar, Yi. Thai tokenised as one long run (BM25 0 for any word
# query, the recorded P24 leftover). No dictionary segmenter is
# bundled (and none is faked): runs emit grapheme-cluster n-grams —
# trigrams, then bigrams, then unigrams, most distinctive first for
# the $contains prefilter budget. Measured on a Thai fixture, a
# phrase query outranked a document holding the same words scattered
# by 1.23x with trigrams vs 1.09x with bigrams alone; unigrams keep
# one-syllable queries (น้ำ) findable inside a long run. Clusters
# (base + combining marks, preposed vowels pulled in, Khmer coeng /
# Myanmar virama pulling their subscript consonant in) keep every
# n-gram a true substring of the run, so a word query's n-grams are
# a subset of any document run containing that word. This is search
# correctness for text already stored, not UI language expansion.
# P26-EXTRACT-RAG: Javanese and Balinese join (the recorded P25
# leftover) — same cluster n-gram mechanism, pangkon/adeg-adeg
# pulling their subscript consonant into the cluster.
_SPACELESS_RE = re.compile(
    "[\u0e01-\u0e4e\u0e81-\u0ecf\u1000-\u103f\u1050-\u109f"
    "\u1780-\u17d3\u17dd\ua000-\ua48f\ua980-\ua9df\u1b00-\u1b7f]")
_PREPOSED_VOWELS = frozenset(
    "\u0e40\u0e41\u0e42\u0e43\u0e44"          # Thai เ แ โ ใ ไ
    "\u0ec0\u0ec1\u0ec2\u0ec3\u0ec4"          # Lao ເ ແ ໂ ໃ ໄ
    "\u17c1\u17c2\u17c3"                      # Khmer េ ែ ៃ
    "\u1031")                                 # Myanmar ေ
_SUBSCRIPT_JOINERS = frozenset({
    "\u17d2", "\u1039",   # Khmer coeng, Myanmar virama
    "\ua9c0", "\u1b44",   # Javanese pangkon, Balinese adeg-adeg
})


def _clusters(run: str) -> list[str]:
    """Grapheme-ish clusters of a spaceless run (see above)."""
    clusters: list[str] = []
    i, n = 0, len(run)
    while i < n:
        start = i
        i += 1
        if run[start] in _PREPOSED_VOWELS and i < n:
            i += 1
        while i < n:
            ch = run[i]
            if ch == "\u200d" and i + 1 < n:  # ZWJ joins the next base
                i += 2
                continue
            if not (unicodedata.combining(ch)
                    or unicodedata.category(ch) in ("Mn", "Mc", "Me")):
                break
            i += 1
            if ch in _SUBSCRIPT_JOINERS and i < n:
                i += 1  # subscript consonant belongs to this cluster
        clusters.append(run[start:i])
    return clusters


def _char_class(ch: str) -> str:
    if _CJK_RE.match(ch):
        return "cjk"
    if _SPACELESS_RE.match(ch):
        return "spaceless"
    return "other"


def _expand_token(token: str) -> list[str]:
    if not (_CJK_RE.search(token) or _SPACELESS_RE.search(token)):
        return [token]
    out: list[str] = []
    run: list[str] = []
    run_class = ""

    def flush() -> None:
        if not run:
            return
        text = "".join(run)
        if run_class == "cjk":
            out.extend(text[i:i + 2] for i in range(len(text) - 1))
            out.extend(text)
        elif run_class == "spaceless":
            clusters = _clusters(text)
            if len(clusters) == 1:
                out.append(clusters[0])
            else:
                for size in (3, 2, 1):
                    out.extend("".join(clusters[i:i + size])
                               for i in range(len(clusters) - size + 1))
        else:
            out.append(text)
        run.clear()

    for ch in token:
        # A combining mark (or joiner) stays with the run it marks,
        # whatever script range it sits in.
        if run and (unicodedata.combining(ch)
                    or unicodedata.category(ch) in ("Mn", "Mc", "Me")
                    or ch in ("\u200c", "\u200d")):
            run.append(ch)
            continue
        cls = _char_class(ch)
        if run and cls != run_class:
            flush()
        run_class = cls
        run.append(ch)
    flush()
    return out


# P26-EXTRACT-RAG: comma-grouped numbers are one number, not three
# fragments — "1,00,000" (Indian lakh grouping) and "1,000,000"
# both fold to the digits a searcher types. A spaced list
# ("100, 200") is untouched, and a year pair ("2026,2027") cannot
# match: the first group is at most three digits at a word edge.
_GROUPED_NUMBER_RE = re.compile(r"(?<!\w)(\d{1,3}(?:,\d{2,3})+)(?!\w)")
# P30-EXTRACT-RAG: NBSP/narrow-NBSP/thin-space grouping is the
# European spelling of the same number ("1 000" with a no-break
# space); a plain-space list ("100 200") stays a list.
_SPACE_GROUPED_RE = re.compile(
    r"(?<!\w)(\d{1,3}(?:[\u00a0\u202f\u2009]\d{3})+)(?!\w)")
# Contraction apostrophes join ("don't" -> "dont", so the typed
# "dont" finds it); elision apostrophes do not ("l'homme" keeps
# "homme" searchable, as before).
_CONTRACTION_RE = re.compile(
    r"(?<=\w)['\u2019\u02bc](?=(?:t|ll|re|ve|d|s|m)\b)",
    re.IGNORECASE)
# P30-EXTRACT-RAG: tech names whose punctuation is the name —
# a searcher types cpp/csharp/dotnet for C++/C#/.NET.
_TECH_SPELLINGS = (
    (re.compile(r"\bc\+\+", re.IGNORECASE), "cpp"),
    (re.compile(r"\bc#", re.IGNORECASE), "csharp"),
    (re.compile(r"\bf#", re.IGNORECASE), "fsharp"),
    (re.compile(r"(?<![\w.])\.net\b", re.IGNORECASE), "dotnet"),
)


# P27-EXTRACT-RAG: a soft hyphen / zero-width space / word joiner
# inside a spaced-script word is PDF-extraction decoration
# ("hel\u00adlo"); left in, it split the word and BM25 scored the
# plain query 0. In spaceless scripts ZWSP is a real word
# separator, so the join only fires between spaced-script letters.
# P30-EXTRACT-RAG: bidi/format controls and variation selectors
# are the same decoration (RTL extraction inserts them mid-word).
_INVISIBLE_JOIN_RE = re.compile(
    r"([^\W_])[\u00ad\u200b\u2060\u061c\u200e\u200f"
    r"\u202a-\u202e\u2066-\u2069\ufeff\ufe00-\ufe0f]+([^\W_])",
    re.UNICODE)
_INVISIBLE_MARKS = ("\u00ad", "\u200b", "\u2060", "\u061c",
                    "\u200e", "\u200f", "\ufeff")


def _join_invisible(text: str) -> str:
    def repl(match: re.Match) -> str:
        if _char_class(match.group(1)) == "other" \
                and _char_class(match.group(2)) == "other":
            return match.group(1) + match.group(2)
        return match.group(0)

    previous = None
    while previous != text:
        previous = text
        text = _INVISIBLE_JOIN_RE.sub(repl, text)
    return text


def _repair_mojibake(text: str) -> str:
    """Double-encoded UTF-8 read back (cafÃ© -> café).

    P34-EXTRACT-RAG: a chunk stored from a mislabelled page
    carries cafÃ©/â€œsmartâ€\x9d; searching café found nothing.
    Only a token whose cp1252/latin-1 bytes decode as clean
    UTF-8 with no marker left is repaired — legitimate text
    (São, a lone Ã) does not decode that way and stays."""
    def repair(match: re.Match) -> str:
        token = match.group(0)
        raw = bytearray()
        for ch in token:
            try:
                raw.extend(ch.encode("cp1252"))
            except UnicodeEncodeError:
                if ord(ch) > 0xFF:
                    return token
                raw.append(ord(ch))
        try:
            decoded = bytes(raw).decode("utf-8")
        except UnicodeDecodeError:
            return token
        if decoded == token or "Ã" in decoded or "â" in decoded:
            return token
        return decoded

    return re.sub(r"\S*(?:Ã|â€)\S*", repair, text)


# P34-EXTRACT-RAG: Indian acronyms are how the user writes
# these; the expansion is the same evidence spelled out.
# PAN is case-sensitive (a pan is also a cooking word).
_ACRONYM_EXPANSIONS = (
    ("gst", "goods services tax", r"goods\s+and\s+services\s+tax"),
    ("emi", "equated monthly instalment installment",
     r"equated\s+monthly\s+instal{1,2}ment"),
    ("upi", "unified payments interface",
     r"unified\s+payments\s+interface"),
    ("neft", "national electronic funds transfer",
     r"national\s+electronic\s+funds\s+transfer"),
    ("ifsc", "indian financial system code",
     r"indian\s+financial\s+system\s+code"),
    ("otp", "one time password", r"one[ -]time\s+password"),
    ("kyc", "know your customer", r"know\s+your\s+customer"),
    # P36-EXTRACT-RAG: the form-field shortening every Indian
    # application form uses.
    ("dob", "date of birth", r"date\s+of\s+birth"),
    # P37-EXTRACT-RAG: degree and country acronyms are how
    # the user writes them (B.Tech, MBA, USA); the expansion
    # is the same evidence spelled out.
    ("btech", "bachelor technology",
     r"bachelor\s+of\s+technology"),
    ("mtech", "master technology",
     r"master\s+of\s+technology"),
    ("bsc", "bachelor science", r"bachelor\s+of\s+science"),
    ("msc", "master science", r"master\s+of\s+science"),
    ("bcom", "bachelor commerce",
     r"bachelor\s+of\s+commerce"),
    ("mcom", "master commerce", r"master\s+of\s+commerce"),
    ("mba", "master business administration",
     r"master\s+of\s+business\s+administration"),
    ("mbbs", "bachelor medicine surgery",
     r"bachelor\s+of\s+medicine"
     r"(?:\s+and\s+bachelor\s+of\s+surgery)?"),
    ("usa", "united states",
     r"united\s+states(?:\s+of\s+america)?"),
    ("uk", "united kingdom", r"united\s+kingdom"),
    ("uae", "united arab emirates",
     r"united\s+arab\s+emirates"),
    # P38-EXTRACT-RAG: finance/housing acronyms are how the
    # user writes these (ITR/TDS/PF/SIP/BHK); the expansion
    # is the same evidence spelled out. fd/rd/ca stay out —
    # rival readings (road, California, current account).
    ("itr", "income tax return",
     r"income\s+tax\s+return"),
    ("tds", "tax deducted source",
     r"tax\s+deducted\s+at\s+source"),
    ("pf", "provident fund", r"provident\s+fund"),
    ("epf", "employees provident fund",
     r"employees\s+provident\s+fund"),
    ("nps", "national pension system",
     r"national\s+pension\s+system"),
    ("sip", "systematic investment plan",
     r"systematic\s+investment\s+plan"),
    ("bhk", "bedroom hall kitchen",
     r"bedroom\s+hall\s+kitchen"),
    ("mbps", "megabits per second",
     r"megabits\s+per\s+second"),
    # P39-EXTRACT-RAG: everyday shopping/health/travel and
    # institution acronyms are how the user writes these
    # (MRP/COD/BP/OPD/ICU/BMI/PNR/PhD/RBI/ISRO); the
    # expansion is the same evidence spelled out. ac stays
    # out — air conditioning / alternating current / account
    # are rival readings.
    ("mrp", "maximum retail price",
     r"maximum\s+retail\s+price"),
    ("cod", "cash delivery",
     r"cash\s+on\s+delivery"),
    ("bp", "blood pressure", r"blood\s+pressure"),
    ("opd", "outpatient department",
     r"out[ -]?patient\s+department"),
    ("icu", "intensive care unit",
     r"intensive\s+care\s+unit"),
    ("bmi", "body mass index", r"body\s+mass\s+index"),
    ("pnr", "passenger name record",
     r"passenger\s+name\s+record"),
    ("phd", "doctor philosophy",
     r"doctor\s+of\s+philosophy"),
    ("rbi", "reserve bank india",
     r"reserve\s+bank\s+of\s+india"),
    ("isro", "indian space research organisation",
     r"indian\s+space\s+research\s+organi[sz]ation"),
    # P40-EXTRACT-RAG: institution and everyday acronyms are
    # how the user writes these (ATM/GPS/PDF/LPG/IRCTC/NEET/
    # SBI); the expansion is the same evidence spelled out.
    # ml/ai/ev/sim/png stay out — rival readings (millilitre,
    # a name, a file format) the short form cannot settle.
    ("atm", "automated teller machine",
     r"automated\s+teller\s+machine"),
    ("gps", "global positioning system",
     r"global\s+positioning\s+system"),
    ("usb", "universal serial bus",
     r"universal\s+serial\s+bus"),
    ("pdf", "portable document format",
     r"portable\s+document\s+format"),
    ("html", "hypertext markup language",
     r"hypertext\s+markup\s+language"),
    ("cng", "compressed natural gas",
     r"compressed\s+natural\s+gas"),
    ("lpg", "liquefied petroleum gas",
     r"liquefied\s+petroleum\s+gas"),
    ("dth", "direct home", r"direct[ -]to[ -]home"),
    ("ott", "over top", r"over[ -]the[ -]top"),
    ("nri", "non resident indian",
     r"non[ -]resident\s+indian"),
    ("huf", "hindu undivided family",
     r"hindu\s+undivided\s+family"),
    ("msme", "micro small medium enterprises",
     r"micro[ ,]+small(?:\s+and)?\s+medium\s+enterprises"),
    ("fssai", "food safety standards authority india",
     r"food\s+safety\s+and\s+standards\s+authority\s+of\s+india"),
    ("irctc", "indian railway catering tourism corporation",
     r"indian\s+railway\s+catering\s+and\s+tourism\s+corporation"),
    ("uidai", "unique identification authority india",
     r"unique\s+identification\s+authority\s+of\s+india"),
    ("sebi", "securities exchange board india",
     r"securities\s+and\s+exchange\s+board\s+of\s+india"),
    ("nse", "national stock exchange",
     r"national\s+stock\s+exchange"),
    ("bse", "bombay stock exchange",
     r"bombay\s+stock\s+exchange"),
    ("iit", "indian institute technology",
     r"indian\s+institute\s+of\s+technology"),
    ("iim", "indian institute management",
     r"indian\s+institute\s+of\s+management"),
    ("aiims", "all india institute medical sciences",
     r"all\s+india\s+institute\s+of\s+medical\s+sciences"),
    ("neet", "national eligibility entrance test",
     r"national\s+eligibility(?:\s+cum)?\s+entrance\s+test"),
    ("jee", "joint entrance examination",
     r"joint\s+entrance\s+examination"),
    ("upsc", "union public service commission",
     r"union\s+public\s+service\s+commission"),
    ("ssc", "staff selection commission",
     r"staff\s+selection\s+commission"),
    ("cbse", "central board secondary education",
     r"central\s+board\s+of\s+secondary\s+education"),
    ("icse", "indian certificate secondary education",
     r"indian\s+certificate\s+of\s+secondary\s+education"),
    ("lic", "life insurance corporation",
     r"life\s+insurance\s+corporation(?:\s+of\s+india)?"),
    ("sbi", "state bank india",
     r"state\s+bank\s+of\s+india"),
    # P41-EXTRACT-RAG: tech and everyday acronyms are how
    # the user writes these (CPU/GPU/SSD/API/FAQ/WFH/IAS/
    # HRA/CTC); the expansion is the same evidence spelled
    # out. ram/rom/wifi stay out — a name, a rival reading
    # and a coined brand word the short form cannot settle.
    ("cpu", "central processing unit",
     r"central\s+processing\s+unit"),
    ("gpu", "graphics processing unit",
     r"graphics\s+processing\s+unit"),
    ("ssd", "solid state drive", r"solid[ -]state\s+drive"),
    ("hdd", "hard disk drive", r"hard\s+disk\s+drive"),
    ("api", "application programming interface",
     r"application\s+programming\s+interface"),
    ("sdk", "software development kit",
     r"software\s+development\s+kit"),
    ("url", "uniform resource locator",
     r"uniform\s+resource\s+locator"),
    ("faq", "frequently asked questions",
     r"frequently\s+asked\s+questions?"),
    ("wfh", "work from home", r"work\s+from\s+home"),
    ("ceo", "chief executive officer",
     r"chief\s+executive\s+officer"),
    ("cfo", "chief financial officer",
     r"chief\s+financial\s+officer"),
    ("cto", "chief technology officer",
     r"chief\s+technology\s+officer"),
    ("ias", "indian administrative service",
     r"indian\s+administrative\s+service"),
    ("ips", "indian police service",
     r"indian\s+police\s+service"),
    ("ncert", "national council educational research training",
     r"national\s+council\s+of\s+educational\s+research"
     r"\s+and\s+training"),
    ("hra", "house rent allowance",
     r"house\s+rent\s+allowance"),
    ("ctc", "cost company", r"cost\s+to\s+company"),
    ("lpa", "lakhs per annum", r"lakhs?\s+per\s+annum"),
    ("hdmi", "high definition multimedia interface",
     r"high[ -]definition\s+multimedia\s+interface"),
    ("diy", "do yourself", r"do\s+it\s+yourself"),
    ("asap", "as soon possible", r"as\s+soon\s+as\s+possible"),
    # P42-EXTRACT-RAG: network/app/medical and everyday
    # acronyms are how the user writes these (SMS/VPN/DNS/
    # SEO/CRM/ERP/IOT/NFC/LCD/DNA/HIV/ECG/MRI/VIP/RTO/PUC);
    # the expansion is the same evidence spelled out.
    # led/wan stay out — a common verb and a rival reading
    # the short form cannot settle.
    ("sms", "short message service",
     r"short\s+message\s+service"),
    ("vpn", "virtual private network",
     r"virtual\s+private\s+network"),
    ("lan", "local area network", r"local\s+area\s+network"),
    ("dns", "domain name system", r"domain\s+name\s+system"),
    ("seo", "search engine optimization",
     r"search\s+engine\s+optimi[sz]ation"),
    ("crm", "customer relationship management",
     r"customer\s+relationship\s+management"),
    ("erp", "enterprise resource planning",
     r"enterprise\s+resource\s+planning"),
    ("iot", "internet things", r"internet\s+of\s+things"),
    ("nfc", "near field communication",
     r"near[ -]field\s+communication"),
    ("lcd", "liquid crystal display",
     r"liquid\s+crystal\s+display"),
    ("dna", "deoxyribonucleic acid",
     r"deoxyribonucleic\s+acid"),
    ("hiv", "human immunodeficiency virus",
     r"human\s+immunodeficiency\s+virus"),
    ("ecg", "electrocardiogram", r"electrocardiogram"),
    ("mri", "magnetic resonance imaging",
     r"magnetic\s+resonance\s+imaging"),
    ("vip", "very important person",
     r"very\s+important\s+person"),
    ("rto", "regional transport office",
     r"regional\s+transport\s+office"),
    ("puc", "pollution control",
     r"pollution\s+under\s+control"),
    ("aka", "also known", r"also\s+known\s+as"),
    ("fyi", "for your information",
     r"for\s+your\s+information"),
    ("ui", "user interface", r"user\s+interface"),
    ("ux", "user experience", r"user\s+experience"),
    # P43-EXTRACT-RAG: Indian everyday acronyms are how
    # the user writes these (HSRP/RAC/UAN/ESIC/CGHS/BPL/
    # EWS/OBC/GSTIN/NOC/CKYC/NPA/KCC/MGNREGA/PDS/PHC/CHC/
    # IPD/NICU/EEG/USG/CBC/LFT/KFT/TSH/PMJAY); the
    # expansion is the same evidence spelled out. sc/st/
    # tan/din/fps/asha stay out — rival readings (saint/
    # street, a colour, a noise, frames per second, a
    # name) the short form cannot settle.
    ("hsrp", "high security registration plate",
     r"high[ -]security\s+registration\s+plate"),
    ("rac", "reservation against cancellation",
     r"reservation\s+against\s+cancellation"),
    ("gnwl", "general waiting list",
     r"general\s+waiting\s+list"),
    ("uan", "universal account number",
     r"universal\s+account\s+number"),
    ("esic", "employees state insurance corporation",
     r"employees\s+state\s+insurance\s+corporation"),
    ("esi", "employees state insurance",
     r"employees\s+state\s+insurance"),
    ("cghs", "central government health scheme",
     r"central\s+government\s+health\s+scheme"),
    ("bpl", "below poverty line", r"below\s+poverty\s+line"),
    ("apl", "above poverty line", r"above\s+poverty\s+line"),
    ("ews", "economically weaker section",
     r"economically\s+weaker\s+section"),
    ("obc", "other backward classes",
     r"other\s+backward\s+classes"),
    ("gstin", "goods services tax identification number",
     r"goods\s+and\s+services\s+tax\s+identification"
     r"\s+number"),
    ("llpin", "limited liability partnership identification number",
     r"limited\s+liability\s+partnership\s+identification"
     r"\s+number"),
    ("noc", "no objection certificate",
     r"no\s+objection\s+certificate"),
    ("ckyc", "central know your customer",
     r"central\s+know\s+your\s+customer"),
    ("npa", "non performing asset",
     r"non[ -]performing\s+asset"),
    ("kcc", "kisan credit card", r"kisan\s+credit\s+card"),
    ("mgnrega", "mahatma gandhi national rural employment guarantee act",
     r"mahatma\s+gandhi\s+national\s+rural\s+employment"
     r"\s+guarantee\s+act"),
    ("nrega", "national rural employment guarantee act",
     r"national\s+rural\s+employment\s+guarantee\s+act"),
    ("pds", "public distribution system",
     r"public\s+distribution\s+system"),
    ("anm", "auxiliary nurse midwife",
     r"auxiliary\s+nurse\s+midwife"),
    ("phc", "primary health centre",
     r"primary\s+health\s+cent(?:re|er)"),
    ("chc", "community health centre",
     r"community\s+health\s+cent(?:re|er)"),
    ("ipd", "inpatient department",
     r"in[ -]?patient\s+department"),
    ("nicu", "neonatal intensive care unit",
     r"neonatal\s+intensive\s+care\s+unit"),
    ("picu", "paediatric intensive care unit",
     r"p(?:ae|e)diatric\s+intensive\s+care\s+unit"),
    ("hdu", "high dependency unit",
     r"high\s+dependency\s+unit"),
    ("eeg", "electroencephalogram", r"electroencephalogram"),
    ("usg", "ultrasonography", r"ultrasonography"),
    ("cbc", "complete blood count",
     r"complete\s+blood\s+count"),
    ("lft", "liver function test",
     r"liver\s+function\s+test"),
    ("kft", "kidney function test",
     r"kidney\s+function\s+test"),
    ("rft", "renal function test",
     r"renal\s+function\s+test"),
    ("tsh", "thyroid stimulating hormone",
     r"thyroid\s+stimulating\s+hormone"),
    ("pmjay", "pradhan mantri jan arogya yojana",
     r"pradhan\s+mantri\s+jan\s+arogya\s+yojana"),
    # P44-EXTRACT-RAG: Indian everyday acronyms are how
    # the user writes these (IMPS/RTGS/MICR/TCS/HSN/CIN/
    # ROC/MCA/UGC/AICTE/NAAC/NTA/CUET/CLAT/ICDS/NHM/NHAI/
    # FCI/NABARD/SIDBI/DRDO/ONGC/BHEL/EPFO/PMAY/APY/IDV/
    # NCB/RRB/IBPS/VPA/NACH/ECS); the expansion is the
    # same evidence spelled out. gate/cat/mat stay out —
    # rival readings (a gate, an animal, a mat) the short
    # form cannot settle.
    ("imps", "immediate payment service",
     r"immediate\s+payment\s+service"),
    ("rtgs", "real time gross settlement",
     r"real[ -]time\s+gross\s+settlement"),
    ("micr", "magnetic ink character recognition",
     r"magnetic\s+ink\s+character\s+recognition"),
    ("tcs", "tax collected source",
     r"tax\s+collected\s+at\s+source"),
    ("hsn", "harmonised system nomenclature",
     r"harmoni[sz]ed\s+system(?:\s+of)?\s+nomenclature"),
    ("cin", "corporate identification number",
     r"corporate\s+identification\s+number"),
    ("roc", "registrar companies",
     r"registrar\s+of\s+companies"),
    ("mca", "ministry corporate affairs",
     r"ministry\s+of\s+corporate\s+affairs"),
    ("ugc", "university grants commission",
     r"university\s+grants\s+commission"),
    ("aicte", "all india council technical education",
     r"all\s+india\s+council\s+for\s+technical\s+education"),
    ("naac", "national assessment accreditation council",
     r"national\s+assessment\s+and\s+accreditation\s+council"),
    ("nta", "national testing agency",
     r"national\s+testing\s+agency"),
    ("cuet", "common university entrance test",
     r"common\s+university\s+entrance\s+test"),
    ("clat", "common law admission test",
     r"common\s+law\s+admission\s+test"),
    ("icds", "integrated child development services",
     r"integrated\s+child\s+development\s+services"),
    ("nhm", "national health mission",
     r"national\s+health\s+mission"),
    ("nhai", "national highways authority india",
     r"national\s+highways\s+authority\s+of\s+india"),
    ("fci", "food corporation india",
     r"food\s+corporation\s+of\s+india"),
    ("nabard",
     "national bank agriculture rural development",
     r"national\s+bank\s+for\s+agriculture\s+and\s+rural"
     r"\s+development"),
    ("sidbi", "small industries development bank india",
     r"small\s+industries\s+development\s+bank\s+of\s+india"),
    ("drdo", "defence research development organisation",
     r"defen[cs]e\s+research\s+and\s+development"
     r"\s+organi[sz]ation"),
    ("ongc", "oil natural gas corporation",
     r"oil\s+and\s+natural\s+gas\s+corporation"),
    ("bhel", "bharat heavy electricals limited",
     r"bharat\s+heavy\s+electricals\s+limited"),
    ("epfo", "employees provident fund organisation",
     r"employees\s+provident\s+fund\s+organi[sz]ation"),
    ("pmay", "pradhan mantri awas yojana",
     r"pradhan\s+mantri\s+awas\s+yojana"),
    ("apy", "atal pension yojana",
     r"atal\s+pension\s+yojana"),
    ("idv", "insured declared value",
     r"insured\s+declared\s+value"),
    ("ncb", "no claim bonus", r"no[ -]claim\s+bonus"),
    ("rrb", "railway recruitment board",
     r"railway\s+recruitment\s+board"),
    ("ibps", "institute banking personnel selection",
     r"institute\s+of\s+banking\s+personnel\s+selection"),
    ("vpa", "virtual payment address",
     r"virtual\s+payment\s+address"),
    ("nach", "national automated clearing house",
     r"national\s+automated\s+clearing\s+house"),
    ("ecs", "electronic clearing service",
     r"electronic\s+clearing\s+service"),
    # P45-EXTRACT-RAG: Indian everyday acronyms are how
    # the user writes these (IRDAI/TRAI/NPCI/GSTN/CBDT/
    # CBIC/CAG/NITI/BARC/CTET/KVS/NVS/NIOS/IGNOU/NSDL/
    # CDSL/HUDCO/IRFC/NTPC/IOCL/HPCL/BPCL/NALCO/MTNL/
    # BSNL/PGIMER/NIMHANS/ICMR/IISER/IISC/CIBIL/PMKISAN/
    # PMJJBY/PMSBY/PMUY/PMFBY/NRLM/JJM/DMRC/MMRDA/CIDCO/
    # MHADA/DDA/RERA/PFRDA/IBBI/NCLT/NHB/RVNL); the
    # expansion is the same evidence spelled out.
    # Longest-phrase-first (P43) keeps GSTN whole against
    # GST and IISER whole against IISC, whose phrase is
    # its prefix. pan/tan/din/sail/nit stay out — rival
    # readings (a pan, a colour, a noise, a sail, a nit).
    ("irdai",
     "insurance regulatory development authority india",
     r"insurance\s+regulatory\s+and\s+development"
     r"\s+authority\s+of\s+india"),
    ("trai", "telecom regulatory authority india",
     r"telecom\s+regulatory\s+authority\s+of\s+india"),
    ("npci", "national payments corporation india",
     r"national\s+payments\s+corporation\s+of\s+india"),
    ("gstn", "goods services tax network",
     r"goods\s+and\s+services\s+tax\s+network"),
    ("cbdt", "central board direct taxes",
     r"central\s+board\s+of\s+direct\s+taxes"),
    ("cbic", "central board indirect taxes customs",
     r"central\s+board\s+of\s+indirect\s+taxes"
     r"\s+and\s+customs"),
    ("cag", "comptroller auditor general india",
     r"comptroller\s+and\s+auditor\s+general"
     r"\s+of\s+india"),
    ("niti", "national institution transforming india",
     r"national\s+institution\s+for\s+transforming"
     r"\s+india"),
    ("barc", "bhabha atomic research centre",
     r"bhabha\s+atomic\s+research\s+cent(?:re|er)"),
    ("ctet", "central teacher eligibility test",
     r"central\s+teacher\s+eligibility\s+test"),
    ("kvs", "kendriya vidyalaya sangathan",
     r"kendriya\s+vidyalaya\s+sangathan"),
    ("nvs", "navodaya vidyalaya samiti",
     r"navodaya\s+vidyalaya\s+samiti"),
    ("nios", "national institute open schooling",
     r"national\s+institute\s+of\s+open\s+schooling"),
    ("ignou", "indira gandhi national open university",
     r"indira\s+gandhi\s+national\s+open\s+university"),
    ("nsdl", "national securities depository",
     r"national\s+securities\s+depository(?:\s+limited)?"),
    ("cdsl", "central depository services",
     r"central\s+depository\s+services(?:\s+limited)?"),
    ("hudco", "housing urban development corporation",
     r"housing\s+and\s+urban\s+development"
     r"\s+corporation"),
    ("irfc", "indian railway finance corporation",
     r"indian\s+railway\s+finance\s+corporation"),
    ("ntpc", "national thermal power corporation",
     r"national\s+thermal\s+power\s+corporation"),
    ("iocl", "indian oil corporation",
     r"indian\s+oil\s+corporation(?:\s+limited)?"),
    ("hpcl", "hindustan petroleum corporation",
     r"hindustan\s+petroleum\s+corporation(?:\s+limited)?"),
    ("bpcl", "bharat petroleum corporation",
     r"bharat\s+petroleum\s+corporation(?:\s+limited)?"),
    ("nalco", "national aluminium company",
     r"national\s+alumin(?:ium|um)\s+company(?:\s+limited)?"),
    ("mtnl", "mahanagar telephone nigam",
     r"mahanagar\s+telephone\s+nigam(?:\s+limited)?"),
    ("bsnl", "bharat sanchar nigam",
     r"bharat\s+sanchar\s+nigam(?:\s+limited)?"),
    ("pgimer",
     "postgraduate institute medical education research",
     r"postgraduate\s+institute\s+of\s+medical"
     r"\s+education\s+and\s+research"),
    ("nimhans",
     "national institute mental health neuro sciences",
     # P49-DOCS-EXTRACT: the official one-word
     # "Neurosciences" beside the spaced spelling; the
     # neuro|sciences compound joins the spaced side.
     r"national\s+institute\s+of\s+mental\s+health"
     r"\s+and\s+neuro\s*sciences"),
    ("icmr", "indian council medical research",
     r"indian\s+council\s+of\s+medical\s+research"),
    ("iiser",
     "indian institute science education research",
     r"indian\s+institute\s+of\s+science\s+education"
     r"\s+and\s+research"),
    ("iisc", "indian institute science",
     r"indian\s+institute\s+of\s+science"),
    ("cibil", "credit information bureau india limited",
     r"credit\s+information\s+bureau\s+india"
     r"\s+limited"),
    ("pmkisan", "pradhan mantri kisan samman nidhi",
     r"pradhan\s+mantri\s+kisan\s+samman\s+nidhi"),
    ("pmjjby", "pradhan mantri jeevan jyoti bima yojana",
     r"pradhan\s+mantri\s+jeevan\s+jyoti\s+bima"
     r"\s+yojana"),
    ("pmsby", "pradhan mantri suraksha bima yojana",
     r"pradhan\s+mantri\s+suraksha\s+bima\s+yojana"),
    ("pmuy", "pradhan mantri ujjwala yojana",
     r"pradhan\s+mantri\s+ujjwala\s+yojana"),
    ("pmfby", "pradhan mantri fasal bima yojana",
     r"pradhan\s+mantri\s+fasal\s+bima\s+yojana"),
    ("nrlm", "national rural livelihoods mission",
     r"national\s+rural\s+livelihoods\s+mission"),
    ("jjm", "jal jeevan mission",
     r"jal\s+jeevan\s+mission"),
    ("dmrc", "delhi metro rail corporation",
     r"delhi\s+metro\s+rail\s+corporation"),
    ("mmrda",
     "mumbai metropolitan region development authority",
     r"mumbai\s+metropolitan\s+region\s+development"
     r"\s+authority"),
    ("cidco", "city industrial development corporation",
     r"city\s+and\s+industrial\s+development"
     r"\s+corporation"),
    ("mhada",
     "maharashtra housing area development authority",
     r"maharashtra\s+housing\s+and\s+area"
     r"\s+development\s+authority"),
    ("dda", "delhi development authority",
     r"delhi\s+development\s+authority"),
    ("rera", "real estate regulatory authority",
     r"real\s+estate\s+regulatory\s+authority"),
    ("pfrda",
     "pension fund regulatory development authority",
     r"pension\s+fund\s+regulatory\s+and"
     r"\s+development\s+authority"),
    ("ibbi", "insolvency bankruptcy board india",
     r"insolvency\s+and\s+bankruptcy\s+board"
     r"\s+of\s+india"),
    ("nclt", "national company law tribunal",
     r"national\s+company\s+law\s+tribunal"),
    ("nhb", "national housing bank",
     r"national\s+housing\s+bank"),
    ("rvnl", "rail vikas nigam",
     r"rail\s+vikas\s+nigam(?:\s+limited)?"),
    # P46-EXTRACT-RAG: Indian everyday acronyms are how
    # the user writes these (CPCB/NGT/IMD/HAL/NPCIL/
    # CSIR/ICAR/IARI/NDRI/GSI/NRSC/VSSC/JIPMER/CCRAS/
    # IIIT/NIFT/EXIM/IREDA/NHPC/DFCCIL/DGCA/IWAI/CDAC/
    # STPI/MEITY/APEDA/MPEDA/DGFT/FICCI/CII/NCLAT/SFIO/
    # ICAI/ICSI/NHRC/NCW/CIC/CVC/CBI/NIA/NSG/CRPF/BSF/
    # CISF/ITBP/NDRF/NDMA/PMGSY/PMJDY/NPTEL/INFLIBNET/
    # IPPB/IRCON/KRCL/BMRC/CMRL/KMRL/MRPL/NMDC/ITDC/
    # CBFC/FTII/BCCI/AIFF/NALSA/ICFRE/DAE/ANRF/TIFR/
    # PRL/CDRI/CFTRI/NGRI/NIOT/INCOIS/SPCB/CGWB/GRSE/
    # IREL/UCIL/ECIL/ICSSR/IVRI/CMFRI/LPSC/AIIA); the
    # expansion is the same evidence spelled out.
    # Longest-phrase-first (P43) keeps CPCB whole
    # against SPCB's shared tail, IIIT against IIT and
    # NCLAT against NCLT. bel/nic/bis/sac/wii/gail/
    # mudra/amrut/rites/nfl/fsi/cwc stay out — rival
    # readings (a name, a bag, a console, a gesture,
    # a rite, a league, a floor-space index) the short
    # form cannot settle.
    ("cpcb", "central pollution control board",
     r"central\s+pollution\s+control\s+board"),
    ("ngt", "national green tribunal",
     r"national\s+green\s+tribunal"),
    ("imd", "india meteorological department",
     r"india\s+meteorological\s+department"),
    ("hal", "hindustan aeronautics",
     r"hindustan\s+aeronautics(?:\s+limited)?"),
    ("npcil", "nuclear power corporation india",
     r"nuclear\s+power\s+corporation\s+of\s+india(?:\s+limited)?"),
    ("csir", "council scientific industrial research",
     r"council\s+of\s+scientific\s+and\s+industrial\s+research"),
    ("icar", "indian council agricultural research",
     r"indian\s+council\s+of\s+agricultural\s+research"),
    ("iari", "indian agricultural research institute",
     r"indian\s+agricultural\s+research\s+institute"),
    ("ndri", "national dairy research institute",
     r"national\s+dairy\s+research\s+institute"),
    ("gsi", "geological survey india",
     r"geological\s+survey\s+of\s+india"),
    ("nrsc", "national remote sensing centre",
     r"national\s+remote\s+sensing\s+cent(?:re|er)"),
    ("vssc", "vikram sarabhai space centre",
     r"vikram\s+sarabhai\s+space\s+cent(?:re|er)"),
    ("jipmer",
     "jawaharlal institute postgraduate medical education research",
     r"jawaharlal\s+institute\s+of"
     r"\s+postgraduate\s+medical\s+education\s+and"
     r"\s+research"),
    ("ccras", "central council research ayurvedic sciences",
     r"central\s+council\s+for\s+research\s+in\s+ayurvedic\s+sciences"),
    ("iiit", "indian institute information technology",
     r"indian\s+institute\s+of\s+information\s+technology"),
    ("nift", "national institute fashion technology",
     r"national\s+institute\s+of\s+fashion\s+technology"),
    ("exim", "export import bank india",
     r"export[ -]import\s+bank\s+of\s+india"),
    ("ireda", "indian renewable energy development agency",
     r"indian\s+renewable\s+energy\s+development\s+agency"),
    ("nhpc", "national hydroelectric power corporation",
     r"national\s+hydroelectric\s+power\s+corporation(?:\s+limited)?"),
    ("dfccil", "dedicated freight corridor corporation india",
     r"dedicated\s+freight\s+corridor\s+corporation\s+of\s+india"),
    ("dgca", "directorate general civil aviation",
     r"directorate\s+general\s+of\s+civil\s+aviation"),
    ("iwai", "inland waterways authority india",
     r"inland\s+waterways\s+authority\s+of\s+india"),
    ("cdac", "centre development advanced computing",
     r"cent(?:re|er)\s+for\s+development\s+of\s+advanced\s+computing"),
    ("stpi", "software technology parks india",
     r"software\s+technology\s+parks\s+of\s+india"),
    ("meity", "ministry electronics information technology",
     r"ministry\s+of\s+electronics\s+and\s+information\s+technology"),
    ("apeda",
     "agricultural processed food products export development authority",
     r"agricultural\s+and\s+processed\s+food"
     r"\s+products\s+export\s+development"
     r"\s+authority"),
    ("mpeda", "marine products export development authority",
     r"marine\s+products\s+export\s+development\s+authority"),
    ("dgft", "directorate general foreign trade",
     r"directorate\s+general\s+of\s+foreign\s+trade"),
    ("ficci",
     "federation indian chambers commerce industry",
     r"federation\s+of\s+indian\s+chambers\s+of"
     r"\s+commerce\s+and\s+industry"),
    ("cii", "confederation indian industry",
     r"confederation\s+of\s+indian\s+industry"),
    ("nclat", "national company law appellate tribunal",
     r"national\s+company\s+law\s+appellate\s+tribunal"),
    ("sfio", "serious fraud investigation office",
     r"serious\s+fraud\s+investigation\s+office"),
    ("icai", "institute chartered accountants india",
     r"institute\s+of\s+chartered\s+accountants\s+of\s+india"),
    ("icsi", "institute company secretaries india",
     r"institute\s+of\s+company\s+secretaries\s+of\s+india"),
    ("nhrc", "national human rights commission",
     r"national\s+human\s+rights\s+commission"),
    ("ncw", "national commission women",
     r"national\s+commission\s+for\s+women"),
    ("cic", "central information commission",
     r"central\s+information\s+commission"),
    ("cvc", "central vigilance commission",
     r"central\s+vigilance\s+commission"),
    ("cbi", "central bureau investigation",
     r"central\s+bureau\s+of\s+investigation"),
    ("nia", "national investigation agency",
     r"national\s+investigation\s+agency"),
    ("nsg", "national security guard",
     r"national\s+security\s+guard"),
    ("crpf", "central reserve police force",
     r"central\s+reserve\s+police\s+force"),
    ("bsf", "border security force",
     r"border\s+security\s+force"),
    ("cisf", "central industrial security force",
     r"central\s+industrial\s+security\s+force"),
    ("itbp", "indo tibetan border police",
     r"indo[ -]tibetan\s+border\s+police"),
    ("ndrf", "national disaster response force",
     r"national\s+disaster\s+response\s+force"),
    ("ndma", "national disaster management authority",
     r"national\s+disaster\s+management\s+authority"),
    ("pmgsy", "pradhan mantri gram sadak yojana",
     r"pradhan\s+mantri\s+gram\s+sadak\s+yojana"),
    ("pmjdy", "pradhan mantri jan dhan yojana",
     r"pradhan\s+mantri\s+jan\s+dhan\s+yojana"),
    ("nptel", "national programme technology enhanced learning",
     r"national\s+program(?:me)?\s+on\s+technology\s+enhanced\s+learning"),
    ("inflibnet", "information library network",
     r"information\s+and\s+library\s+network"),
    ("ippb", "india post payments bank",
     r"india\s+post\s+payments\s+bank"),
    ("ircon", "indian railway construction",
     r"indian\s+railway\s+construction(?:\s+company)?"),
    ("krcl", "konkan railway corporation",
     r"konkan\s+railway\s+corporation(?:\s+limited)?"),
    ("bmrc", "bangalore metro rail corporation",
     r"(?:bangalore|bengaluru)\s+metro\s+rail\s+corporation"),
    ("cmrl", "chennai metro rail limited",
     r"chennai\s+metro\s+rail(?:\s+limited)?"),
    ("kmrl", "kochi metro rail limited",
     r"kochi\s+metro\s+rail(?:\s+limited)?"),
    ("mrpl", "mangalore refinery petrochemicals",
     r"mangalore\s+refinery\s+and\s+petrochemicals(?:\s+limited)?"),
    ("nmdc", "national mineral development corporation",
     r"national\s+mineral\s+development\s+corporation"),
    ("itdc", "india tourism development corporation",
     r"india\s+tourism\s+development\s+corporation"),
    ("cbfc", "central board film certification",
     r"central\s+board\s+of\s+film\s+certification"),
    ("ftii", "film television institute india",
     r"film\s+and\s+television\s+institute\s+of\s+india"),
    ("bcci", "board control cricket india",
     r"board\s+of\s+control\s+for\s+cricket\s+in\s+india"),
    ("aiff", "all india football federation",
     r"all\s+india\s+football\s+federation"),
    ("nalsa", "national legal services authority",
     r"national\s+legal\s+services\s+authority"),
    ("icfre", "indian council forestry research education",
     r"indian\s+council\s+of\s+forestry\s+research\s+and\s+education"),
    ("dae", "department atomic energy",
     r"department\s+of\s+atomic\s+energy"),
    ("anrf", "anusandhan national research foundation",
     r"anusandhan\s+national\s+research\s+foundation"),
    ("tifr", "tata institute fundamental research",
     r"tata\s+institute\s+of\s+fundamental\s+research"),
    ("prl", "physical research laboratory",
     r"physical\s+research\s+laboratory"),
    ("cdri", "central drug research institute",
     r"central\s+drug\s+research\s+institute"),
    ("cftri", "central food technological research institute",
     r"central\s+food\s+technological\s+research\s+institute"),
    ("ngri", "national geophysical research institute",
     r"national\s+geophysical\s+research\s+institute"),
    ("niot", "national institute ocean technology",
     r"national\s+institute\s+of\s+ocean\s+technology"),
    ("incois",
     "indian national centre ocean information services",
     r"indian\s+national\s+cent(?:re|er)\s+for"
     r"\s+ocean\s+information\s+services"),
    ("spcb", "state pollution control board",
     r"state\s+pollution\s+control\s+board"),
    ("cgwb", "central ground water board",
     r"central\s+ground\s+water\s+board"),
    ("grse", "garden reach shipbuilders engineers",
     r"garden\s+reach\s+shipbuilders\s+and\s+engineers(?:\s+limited)?"),
    ("irel", "indian rare earths limited",
     r"indian\s+rare\s+earths(?:\s+limited)?"),
    ("ucil", "uranium corporation india",
     r"uranium\s+corporation\s+of\s+india(?:\s+limited)?"),
    ("ecil", "electronics corporation india limited",
     r"electronics\s+corporation\s+of\s+india(?:\s+limited)?"),
    ("icssr", "indian council social science research",
     r"indian\s+council\s+of\s+social\s+science\s+research"),
    ("ivri", "indian veterinary research institute",
     r"indian\s+veterinary\s+research\s+institute"),
    ("cmfri", "central marine fisheries research institute",
     r"central\s+marine\s+fisheries\s+research\s+institute"),
    ("lpsc", "liquid propulsion systems centre",
     r"liquid\s+propulsion\s+systems\s+cent(?:re|er)"),
    ("aiia", "all india institute ayurveda",
     r"all\s+india\s+institute\s+of\s+ayurveda"),
    # P49-DOCS-EXTRACT: Indian everyday acronyms are how
    # the user writes these transport/metro/electricity/
    # research/defence bodies; the expansion is the same
    # evidence spelled out. sail/best/deal/dare/bro/rec/nfc
    # stay out — rival readings (a boat, a superlative, a
    # bargain, a challenge, a brother, a record, a radio).
    # A dropped PSU "Limited" still matches, and the
    # Bangalore/Bengaluru, Hubli/Hubballi, Gulbarga/
    # Kalaburagi, Calcutta/Kolkata, Bombay/Mumbai and
    # centre/center, organisation/organization, defence/
    # defense spellings are included.
    ("cisce", "council indian school certificate examinations",
     r"council\s+for\s+the\s+indian\s+school\s+certificate\s+examinations"),
    ("nata", "national aptitude test architecture",
     r"national\s+aptitude\s+test\s+in\s+architecture"),
    ("pfc", "power finance corporation",
     r"power\s+finance\s+corporation(?:\s+limited)?"),
    ("cpwd", "central public works department",
     r"central\s+public\s+works\s+department"),
    ("nbcc", "national buildings construction corporation",
     r"national\s+buildings\s+construction\s+corporation(?:\s+limited)?"),
    ("beml", "bharat earth movers limited",
     r"bharat\s+earth\s+movers(?:\s+limited)?"),
    ("moil", "manganese ore india",
     r"manganese\s+ore\s+india(?:\s+limited)?"),
    ("aai", "airports authority india",
     r"airports\s+authority\s+of\s+india"),
    ("sjvn", "satluj jal vidyut nigam",
     r"satluj\s+jal\s+vidyut\s+nigam(?:\s+limited)?"),
    ("thdc", "tehri hydro development corporation",
     r"tehri\s+hydro\s+development\s+corporation(?:\s+limited)?"),
    ("neepco", "north eastern electric power corporation",
     r"north\s+eastern\s+electric\s+power\s+corporation(?:\s+limited)?"),
    ("igcar", "indira gandhi centre atomic research",
     r"indira\s+gandhi\s+cent(?:re|er)\s+for\s+atomic\s+research"),
    ("rrcat", "raja ramanna centre advanced technology",
     r"raja\s+ramanna\s+cent(?:re|er)\s+for\s+advanced\s+technology"),
    ("vecc", "variable energy cyclotron centre",
     r"variable\s+energy\s+cyclotron\s+cent(?:re|er)"),
    ("hwb", "heavy water board",
     r"heavy\s+water\s+board"),
    ("aerb", "atomic energy regulatory board",
     r"atomic\s+energy\s+regulatory\s+board"),
    ("sgpgi", "sanjay gandhi postgraduate institute medical sciences",
     r"sanjay\s+gandhi\s+postgraduate\s+institute\s+of\s+medical\s+sciences"),
    ("ncdc", "national centre disease control",
     r"national\s+cent(?:re|er)\s+for\s+disease\s+control"),
    ("niv", "national institute virology",
     r"national\s+institute\s+of\s+virology"),
    ("gic", "general insurance corporation india",
     r"general\s+insurance\s+corporation\s+of\s+india"),
    ("hmrl", "hyderabad metro rail limited",
     r"hyderabad\s+metro\s+rail(?:\s+limited)?"),
    ("mmrc", "mumbai metro rail corporation",
     r"mumbai\s+metro\s+rail\s+corporation(?:\s+limited)?"),
    ("nmrc", "noida metro rail corporation",
     r"noida\s+metro\s+rail\s+corporation(?:\s+limited)?"),
    ("upmrc", "uttar pradesh metro rail corporation",
     r"uttar\s+pradesh\s+metro\s+rail\s+corporation(?:\s+limited)?"),
    ("jmrc", "jaipur metro rail corporation",
     r"jaipur\s+metro\s+rail\s+corporation(?:\s+limited)?"),
    ("gmrc", "gujarat metro rail corporation",
     r"gujarat\s+metro\s+rail\s+corporation(?:\s+limited)?"),
    ("bmtc", "bangalore metropolitan transport corporation",
     r"(?:bangalore|bengaluru)\s+metropolitan\s+transport\s+corporation"),
    ("dtc", "delhi transport corporation",
     r"delhi\s+transport\s+corporation"),
    ("msrtc", "maharashtra state road transport corporation",
     r"maharashtra\s+state\s+road\s+transport\s+corporation"),
    ("gsrtc", "gujarat state road transport corporation",
     r"gujarat\s+state\s+road\s+transport\s+corporation"),
    ("rsrtc", "rajasthan state road transport corporation",
     r"rajasthan\s+state\s+road\s+transport\s+corporation"),
    ("hrtc", "himachal road transport corporation",
     r"himachal\s+road\s+transport\s+corporation"),
    ("upsrtc", "uttar pradesh state road transport corporation",
     r"uttar\s+pradesh\s+state\s+road\s+transport\s+corporation"),
    ("tnstc", "tamil nadu state transport corporation",
     r"tamil\s+nadu\s+state\s+transport\s+corporation"),
    ("apsrtc", "andhra pradesh state road transport corporation",
     r"andhra\s+pradesh\s+state\s+road\s+transport\s+corporation"),
    ("tsrtc", "telangana state road transport corporation",
     r"telangana\s+state\s+road\s+transport\s+corporation"),
    ("osrtc", "odisha state road transport corporation",
     r"odisha\s+state\s+road\s+transport\s+corporation"),
    ("astc", "assam state transport corporation",
     r"assam\s+state\s+transport\s+corporation"),
    ("prtc", "pepsu road transport corporation",
     r"pepsu\s+road\s+transport\s+corporation"),
    ("pmpml", "pune mahanagar parivahan mahamandal limited",
     r"pune\s+mahanagar\s+parivahan\s+mahamandal(?:\s+limited)?"),
    ("amts", "ahmedabad municipal transport service",
     r"ahmedabad\s+municipal\s+transport\s+service"),
    ("bescom", "bangalore electricity supply company",
     r"(?:bangalore|bengaluru)\s+electricity\s+supply\s+company(?:\s+limited)?"),
    ("mescom", "mangalore electricity supply company",
     r"mangalore\s+electricity\s+supply\s+company(?:\s+limited)?"),
    ("hescom", "hubli electricity supply company",
     r"(?:hubli|hubballi)\s+electricity\s+supply\s+company(?:\s+limited)?"),
    ("gescom", "gulbarga electricity supply company",
     r"(?:gulbarga|kalaburagi)\s+electricity\s+supply\s+company(?:\s+limited)?"),
    ("cescom", "chamundeshwari electricity supply corporation",
     r"chamundeshwari\s+electricity\s+supply\s+corporation(?:\s+limited)?"),
    ("tangedco", "tamil nadu generation distribution corporation",
     r"tamil\s+nadu\s+generation\s+and\s+distribution\s+corporation(?:\s+limited)?"),
    ("msedcl", "maharashtra state electricity distribution company limited",
     r"maharashtra\s+state\s+electricity\s+distribution\s+company(?:\s+limited)?"),
    ("uppcl", "uttar pradesh power corporation limited",
     r"uttar\s+pradesh\s+power\s+corporation(?:\s+limited)?"),
    ("kseb", "kerala state electricity board",
     r"kerala\s+state\s+electricity\s+board(?:\s+limited)?"),
    ("apdcl", "assam power distribution company limited",
     r"assam\s+power\s+distribution\s+company(?:\s+limited)?"),
    ("cesc", "calcutta electric supply corporation",
     r"(?:calcutta|kolkata)\s+electric\s+supply\s+corporation(?:\s+limited)?"),
    ("bses", "bombay suburban electric supply",
     r"(?:bombay|mumbai)\s+suburban\s+electric\s+supply(?:\s+limited)?"),
    ("niser", "national institute science education research",
     r"national\s+institute\s+of\s+science\s+education\s+and\s+research"),
    ("iucaa", "inter university centre astronomy astrophysics",
     r"inter[ -]university\s+cent(?:re|er)\s+for\s+astronomy\s+and\s+astrophysics"),
    ("hbcse", "homi bhabha centre science education",
     r"homi\s+bhabha\s+cent(?:re|er)\s+for\s+science\s+education"),
    ("nbri", "national botanical research institute",
     r"national\s+botanical\s+research\s+institute"),
    ("cimap", "central institute medicinal aromatic plants",
     r"central\s+institute\s+of\s+medicinal\s+and\s+aromatic\s+plants"),
    ("neeri", "national environmental engineering research institute",
     r"national\s+environmental\s+engineering\s+research\s+institute"),
    ("nio", "national institute oceanography",
     r"national\s+institute\s+of\s+oceanography"),
    ("igib", "institute genomics integrative biology",
     r"institute\s+of\s+genomics\s+and\s+integrative\s+biology"),
    ("imtech", "institute microbial technology",
     r"institute\s+of\s+microbial\s+technology"),
    ("ihbt", "institute himalayan bioresource technology",
     r"institute\s+of\s+himalayan\s+bioresource\s+technology"),
    ("iicb", "indian institute chemical biology",
     r"indian\s+institute\s+of\s+chemical\s+biology"),
    ("iict", "indian institute chemical technology",
     r"indian\s+institute\s+of\s+chemical\s+technology"),
    ("iip", "indian institute petroleum",
     r"indian\s+institute\s+of\s+petroleum"),
    ("immt", "institute minerals materials technology",
     r"institute\s+of\s+minerals\s+and\s+materials\s+technology"),
    ("nml", "national metallurgical laboratory",
     r"national\s+metallurgical\s+laboratory"),
    ("cgcri", "central glass ceramic research institute",
     r"central\s+glass\s+and\s+ceramic\s+research\s+institute"),
    ("ceeri", "central electronics engineering research institute",
     r"central\s+electronics\s+engineering\s+research\s+institute"),
    ("csio", "central scientific instruments organisation",
     r"central\s+scientific\s+instruments\s+organi[sz]ation"),
    ("cmeri", "central mechanical engineering research institute",
     r"central\s+mechanical\s+engineering\s+research\s+institute"),
    ("ncl", "national chemical laboratory",
     r"national\s+chemical\s+laboratory"),
    ("nal", "national aerospace laboratories",
     r"national\s+aerospace\s+laboratories"),
    ("dlrl", "defence electronics research laboratory",
     r"defen[cs]e\s+electronics\s+research\s+laboratory"),
    ("drde", "defence research development establishment",
     r"defen[cs]e\s+research\s+and\s+development\s+establishment"),
    ("irde", "instruments research development establishment",
     r"instruments\s+research\s+and\s+development\s+establishment"),
    ("npol", "naval physical oceanographic laboratory",
     r"naval\s+physical\s+and\s+oceanographic\s+laboratory"),
    ("rci", "research centre imarat",
     r"research\s+cent(?:re|er)\s+imarat"),
    ("sspl", "solid state physics laboratory",
     r"solid\s+state\s+physics\s+laboratory"),
    ("vrde", "vehicles research development establishment",
     r"vehicles\s+research\s+and\s+development\s+establishment"),
    ("hemrl", "high energy materials research laboratory",
     r"high\s+energy\s+materials\s+research\s+laboratory"),
    ("gtre", "gas turbine research establishment",
     r"gas\s+turbine\s+research\s+establishment"),
    ("dfrl", "defence food research laboratory",
     r"defen[cs]e\s+food\s+research\s+laboratory"),
    ("inmas", "institute nuclear medicine allied sciences",
     r"institute\s+of\s+nuclear\s+medicine\s+and\s+allied\s+sciences"),
    ("pxe", "proof experimental establishment",
     r"proof\s+and\s+experimental\s+establishment"),
    ("tbrl", "terminal ballistics research laboratory",
     r"terminal\s+ballistics\s+research\s+laboratory"),
    # P50-EXTRACT: Indian everyday acronyms are how
    # the user writes these education/oil/fertiliser/
    # cooperative/regulatory/defence/rail/security/
    # medical/space/research bodies; the expansion is
    # the same evidence spelled out. nic/sac/rites stay
    # out (P46 rival readings: a name, a bag, a rite).
    # A dropped PSU "Limited" still matches (hal/mrpl
    # words above likewise), and centre/center,
    # organisation/organization, fertiliser/fertilizer
    # spellings are included.
    ("nid", "national institute design",
     r"national\s+institute\s+of\s+design(?:\s+limited)?"),
    ("srfti", "satyajit ray film television institute",
     r"satyajit\s+ray\s+film\s+and\s+television\s+institute(?:\s+limited)?"),
    ("iimc", "indian institute mass communication",
     r"indian\s+institute\s+of\s+mass\s+communication(?:\s+limited)?"),
    ("bhu", "banaras hindu university",
     r"banaras\s+hindu\s+university(?:\s+limited)?"),
    ("amu", "aligarh muslim university",
     r"aligarh\s+muslim\s+university(?:\s+limited)?"),
    ("jnu", "jawaharlal nehru university",
     r"jawaharlal\s+nehru\s+university(?:\s+limited)?"),
    ("emrs", "eklavya model residential schools",
     r"eklavya\s+model\s+residential\s+schools(?:\s+limited)?"),
    ("scert", "state council educational research training",
     r"state\s+council\s+of\s+educational\s+research\s+and\s+training(?:\s+limited)?"),
    ("cpcl", "chennai petroleum corporation",
     r"chennai\s+petroleum\s+corporation(?:\s+limited)?"),
    ("nrl", "numaligarh refinery",
     r"numaligarh\s+refinery(?:\s+limited)?"),
    ("bcpl", "brahmaputra cracker polymer",
     r"brahmaputra\s+cracker\s+and\s+polymer(?:\s+limited)?"),
    ("hocl", "hindustan organic chemicals",
     r"hindustan\s+organic\s+chemicals(?:\s+limited)?"),
    ("rcf", "rashtriya chemicals fertilisers",
     r"rashtriya\s+chemicals\s+and\s+fertili[sz]ers(?:\s+limited)?"),
    ("mfl", "madras fertilisers",
     r"madras\s+fertili[sz]ers(?:\s+limited)?"),
    ("kribhco", "krishak bharati cooperative",
     r"krishak\s+bharati\s+cooperative(?:\s+limited)?"),
    ("iffco", "indian farmers fertiliser cooperative",
     r"indian\s+farmers\s+fertili[sz]er\s+cooperative(?:\s+limited)?"),
    ("nafed", "national agricultural cooperative marketing federation",
     r"national\s+agricultural\s+cooperative\s+marketing\s+federation(?:\s+limited)?"),
    ("trifed", "tribal cooperative marketing development federation",
     r"tribal\s+cooperative\s+marketing\s+development\s+federation(?:\s+limited)?"),
    ("kvic", "khadi village industries commission",
     r"khadi\s+and\s+village\s+industries\s+commission(?:\s+limited)?"),
    ("nsic", "national small industries corporation",
     r"national\s+small\s+industries\s+corporation(?:\s+limited)?"),
    ("ifsca", "international financial services centres authority",
     r"international\s+financial\s+services\s+cent(?:res|ers)\s+authority(?:\s+limited)?"),
    ("tdsat", "telecom disputes settlement appellate tribunal",
     r"telecom\s+disputes\s+settlement\s+and\s+appellate\s+tribunal(?:\s+limited)?"),
    ("cerc", "central electricity regulatory commission",
     r"central\s+electricity\s+regulatory\s+commission(?:\s+limited)?"),
    ("pngrb", "petroleum natural gas regulatory board",
     r"petroleum\s+and\s+natural\s+gas\s+regulatory\s+board(?:\s+limited)?"),
    ("bdl", "bharat dynamics",
     r"bharat\s+dynamics(?:\s+limited)?"),
    ("mdl", "mazagon dock shipbuilders",
     r"mazagon\s+dock\s+shipbuilders(?:\s+limited)?"),
    ("gsl", "goa shipyard",
     r"goa\s+shipyard(?:\s+limited)?"),
    ("hsl", "hindustan shipyard",
     r"hindustan\s+shipyard(?:\s+limited)?"),
    ("midhani", "mishra dhatu nigam",
     r"mishra\s+dhatu\s+nigam(?:\s+limited)?"),
    ("tcil", "telecommunications consultants india",
     r"telecommunications\s+consultants\s+india(?:\s+limited)?"),
    ("railtel", "rail tel corporation india",
     r"rail\s+tel\s+corporation\s+of\s+india(?:\s+limited)?"),
    ("concor", "container corporation india",
     r"container\s+corporation\s+of\s+india(?:\s+limited)?"),
    ("nhsrcl", "national high speed rail corporation",
     r"national\s+high\s+speed\s+rail\s+corporation(?:\s+limited)?"),
    ("nhidcl", "national highways infrastructure development corporation",
     r"national\s+highways\s+and\s+infrastructure\s+development\s+corporation(?:\s+limited)?"),
    ("bcas", "bureau civil aviation security",
     r"bureau\s+of\s+civil\s+aviation\s+security(?:\s+limited)?"),
    ("ssb", "sashastra seema bal",
     r"sashastra\s+seema\s+bal(?:\s+limited)?"),
    ("spg", "special protection group",
     r"special\s+protection\s+group(?:\s+limited)?"),
    ("ntro", "national technical research organisation",
     r"national\s+technical\s+research\s+organi[sz]ation(?:\s+limited)?"),
    ("natgrid", "national intelligence grid",
     r"national\s+intelligence\s+grid(?:\s+limited)?"),
    ("certin", "indian computer emergency response team",
     r"indian\s+computer\s+emergency\s+response\s+team(?:\s+limited)?"),
    ("sctimst", "sree chitra tirunal institute medical sciences technology",
     r"sree\s+chitra\s+tirunal\s+institute\s+for\s+medical\s+sciences\s+and\s+technology(?:\s+limited)?"),
    ("ilbs", "institute liver biliary sciences",
     r"institute\s+of\s+liver\s+and\s+biliary\s+sciences(?:\s+limited)?"),
    ("lhmc", "lady hardinge medical college",
     r"lady\s+hardinge\s+medical\s+college(?:\s+limited)?"),
    ("mamc", "maulana azad medical college",
     r"maulana\s+azad\s+medical\s+college(?:\s+limited)?"),
    ("ucms", "university college medical sciences",
     r"university\s+college\s+of\s+medical\s+sciences(?:\s+limited)?"),
    ("vmmc", "vardhman mahavir medical college",
     r"vardhman\s+mahavir\s+medical\s+college(?:\s+limited)?"),
    ("sdsc", "satish dhawan space centre",
     r"satish\s+dhawan\s+space\s+cent(?:re|er)(?:\s+limited)?"),
    ("ursc", "u r rao satellite centre",
     r"u\s+r\s+rao\s+satellite\s+cent(?:re|er)(?:\s+limited)?"),
    ("iirs", "indian institute remote sensing",
     r"indian\s+institute\s+of\s+remote\s+sensing(?:\s+limited)?"),
    ("narl", "national atmospheric research laboratory",
     r"national\s+atmospheric\s+research\s+laboratory(?:\s+limited)?"),
    ("iist", "indian institute space science technology",
     r"indian\s+institute\s+of\s+space\s+science\s+and\s+technology(?:\s+limited)?"),
    ("nsil", "newspace india",
     r"newspace\s+india(?:\s+limited)?"),
    ("cssri", "central soil salinity research institute",
     r"central\s+soil\s+salinity\s+research\s+institute(?:\s+limited)?"),
    ("crida", "central research institute dryland agriculture",
     r"central\s+research\s+institute\s+for\s+dryland\s+agriculture(?:\s+limited)?"),
    ("icrisat", "international crops research institute semi arid tropics",
     r"international\s+crops\s+research\s+institute\s+for\s+the\s+semi\s+arid\s+tropics(?:\s+limited)?"),
    ("cimmyt", "international maize wheat improvement center",
     r"international\s+maize\s+and\s+wheat\s+improvement\s+center(?:\s+limited)?"),
    ("irri", "international rice research institute",
     r"international\s+rice\s+research\s+institute(?:\s+limited)?"),
    ("cgiar", "consultative group international agricultural research",
     r"consultative\s+group\s+on\s+international\s+agricultural\s+research(?:\s+limited)?"),
    # P51-EXTRACT-RAG: Indian everyday acronyms are how
    # the user writes these finance/energy/oil/coal/
    # insurance/agriculture/health/research/space bodies;
    # the expansion is the same evidence spelled out.
    # sail/bel/gail/cwc stay out (rival readings: a boat,
    # a name, a name, a cricket council) and dst stays
    # out (daylight saving). A dropped PSU "Limited"
    # still matches (npcil/krcl/moil/nalco/nsdl/cdsl
    # words above likewise), and centre/center and
    # organisation/organization spellings are included.
    ("dicgc", "deposit insurance credit guarantee corporation",
     r"deposit\s+insurance\s+and\s+credit\s+guarantee\s+corporation(?:\s+limited)?"),
    ("ecgc", "export credit guarantee corporation",
     r"export\s+credit\s+guarantee\s+corporation(?:\s+limited)?"),
    ("pgcil", "power grid corporation india",
     r"power\s+grid\s+corporation\s+of\s+india(?:\s+limited)?"),
    ("aptel", "appellate tribunal electricity",
     r"appellate\s+tribunal\s+for\s+electricity(?:\s+limited)?"),
    ("cea", "central electricity authority",
     r"central\s+electricity\s+authority(?:\s+limited)?"),
    ("mnre", "ministry new renewable energy",
     r"ministry\s+of\s+new\s+and\s+renewable\s+energy(?:\s+limited)?"),
    ("seci", "solar energy corporation india",
     r"solar\s+energy\s+corporation\s+of\s+india(?:\s+limited)?"),
    ("eil", "engineers india",
     r"engineers\s+india(?:\s+limited)?"),
    ("igl", "indraprastha gas",
     r"indraprastha\s+gas(?:\s+limited)?"),
    ("mgl", "mahanagar gas",
     r"mahanagar\s+gas(?:\s+limited)?"),
    ("ppac", "petroleum planning analysis cell",
     r"petroleum\s+planning\s+and\s+analysis\s+cell(?:\s+limited)?"),
    ("dgh", "directorate general hydrocarbons",
     r"directorate\s+general\s+of\s+hydrocarbons(?:\s+limited)?"),
    ("cil", "coal india",
     r"coal\s+india(?:\s+limited)?"),
    ("sccl", "singareni collieries company",
     r"singareni\s+collieries\s+company(?:\s+limited)?"),
    ("rinl", "rashtriya ispat nigam",
     r"rashtriya\s+ispat\s+nigam(?:\s+limited)?"),
    ("hzl", "hindustan zinc",
     r"hindustan\s+zinc(?:\s+limited)?"),
    ("kiocl", "kudremukh iron ore company",
     r"kudremukh\s+iron\s+ore\s+company(?:\s+limited)?"),
    ("mecl", "mineral exploration consultancy",
     r"mineral\s+exploration\s+and\s+consultancy(?:\s+limited)?"),
    ("nwda", "national water development agency",
     r"national\s+water\s+development\s+agency(?:\s+limited)?"),
    ("mrvc", "mumbai railway vikas corporation",
     r"mumbai\s+railway\s+vikas\s+corporation(?:\s+limited)?"),
    ("csl", "cochin shipyard",
     r"cochin\s+shipyard(?:\s+limited)?"),
    ("niacl", "new india assurance company",
     r"new\s+india\s+assurance\s+company(?:\s+limited)?"),
    ("oicl", "oriental insurance company",
     r"oriental\s+insurance\s+company(?:\s+limited)?"),
    ("uiic", "united india insurance company",
     r"united\s+india\s+insurance\s+company(?:\s+limited)?"),
    ("nfra", "national financial reporting authority",
     r"national\s+financial\s+reporting\s+authority(?:\s+limited)?"),
    ("icmai", "institute cost accountants india",
     r"institute\s+of\s+cost\s+accountants\s+of\s+india(?:\s+limited)?"),
    ("cife", "central institute fisheries education",
     r"central\s+institute\s+of\s+fisheries\s+education(?:\s+limited)?"),
    ("ctcri", "central tuber crops research institute",
     r"central\s+tuber\s+crops\s+research\s+institute(?:\s+limited)?"),
    ("iihr", "indian institute horticultural research",
     r"indian\s+institute\s+of\s+horticultural\s+research(?:\s+limited)?"),
    ("iisr", "indian institute sugarcane research",
     r"indian\s+institute\s+of\s+sugarcane\s+research(?:\s+limited)?"),
    ("iipr", "indian institute pulses research",
     r"indian\s+institute\s+of\s+pulses\s+research(?:\s+limited)?"),
    ("iimr", "indian institute millets research",
     r"indian\s+institute\s+of\s+millets\s+research(?:\s+limited)?"),
    ("igfri", "indian grassland fodder research institute",
     r"indian\s+grassland\s+and\s+fodder\s+research\s+institute(?:\s+limited)?"),
    ("cazri", "central arid zone research institute",
     r"central\s+arid\s+zone\s+research\s+institute(?:\s+limited)?"),
    ("nbpgr", "national bureau plant genetic resources",
     r"national\s+bureau\s+of\s+plant\s+genetic\s+resources(?:\s+limited)?"),
    ("nbair", "national bureau agricultural insect resources",
     r"national\s+bureau\s+of\s+agricultural\s+insect\s+resources(?:\s+limited)?"),
    ("naco", "national aids control organisation",
     r"national\s+aids\s+control\s+organi[sz]ation(?:\s+limited)?"),
    ("idsp", "integrated disease surveillance programme",
     r"integrated\s+disease\s+surveillance\s+program(?:me)?(?:\s+limited)?"),
    ("cdsco", "central drugs standard control organisation",
     r"central\s+drugs\s+standard\s+control\s+organi[sz]ation(?:\s+limited)?"),
    ("niper", "national institute pharmaceutical education research",
     r"national\s+institute\s+of\s+pharmaceutical\s+education\s+and\s+research(?:\s+limited)?"),
    ("ccrh", "central council research homoeopathy",
     r"central\s+council\s+for\s+research\s+in\s+homoeopathy(?:\s+limited)?"),
    ("ccrum", "central council research unani medicine",
     r"central\s+council\s+for\s+research\s+in\s+unani\s+medicine(?:\s+limited)?"),
    ("ccrs", "central council research siddha",
     r"central\s+council\s+for\s+research\s+in\s+siddha(?:\s+limited)?"),
    ("ccryn", "central council research yoga naturopathy",
     r"central\s+council\s+for\s+research\s+in\s+yoga\s+and\s+naturopathy(?:\s+limited)?"),
    ("dbt", "direct benefit transfer",
     r"direct\s+benefit\s+transfer(?:\s+limited)?"),
    ("dsir", "department scientific industrial research",
     r"department\s+of\s+scientific\s+and\s+industrial\s+research(?:\s+limited)?"),
    ("ncpor", "national centre polar ocean research",
     r"national\s+cent(?:re|er)\s+for\s+polar\s+and\s+ocean\s+research(?:\s+limited)?"),
    ("ncmrwf", "national centre medium range weather forecasting",
     r"national\s+cent(?:re|er)\s+for\s+medium\s+range\s+weather\s+forecasting(?:\s+limited)?"),
    ("hsfc", "human space flight centre",
     r"human\s+space\s+flight\s+cent(?:re|er)(?:\s+limited)?"),
    ("istrac", "isro telemetry tracking command network",
     r"isro\s+telemetry\s+tracking\s+and\s+command\s+network(?:\s+limited)?"),
    ("kgmu", "king george medical university",
     r"king\s+george\s+medical\s+university(?:\s+limited)?"),
)


# FIX24-SPEED: _prepare runs on every tokenize (twice per tokenize via
# _raw_terms + _space_compounds, and per sentence in best_quote). It
# re-sorted these 507 entries and re-split every expansion's first word
# on every call. Sort once at import, longest phrase first (the P43
# order, stable for ties exactly as the per-call sort was), with the
# first word precomputed. Same entries, same order, same gates.
_ACRONYM_EXPANSIONS_SORTED = tuple(
    (abbr, words, phrase, words.split()[0])
    for abbr, words, phrase in sorted(
        _ACRONYM_EXPANSIONS,
        key=lambda entry: len(entry[2]), reverse=True))


# P36-EXTRACT-RAG: a number glued to its unit (500ml, 50kgs,
# 1.5kg) is the spaced spelling written tight. Only known unit
# suffixes split — a model number (iphone15) and single-letter
# suffixes (5g the network, not 5 grams) never do.
# P37-EXTRACT-RAG: 500rs and 2l are the same tight spelling
# (rs/l after a digit have no rival reading; 5g stays).
# P38-EXTRACT-RAG: 60w/220v likewise (watt/volt after a
# digit; the prefilter fetched nothing for 220v before).
_GLUED_UNIT_RE = re.compile(
    r"(?<!\w)(\d+(?:\.\d+)?)"
    r"(millilitres?|milliliters?|kilograms?|kilometres?|"
    r"kilometers?|centimetres?|centimeters?|millimetres?|"
    r"millimeters?|litres?|liters?|metres?|meters?|grams?|"
    r"kgs?|mgs?|mls?|kms?|cms?|mms?|fts?|feet|foot|inches|"
    r"inch|hrs?|mins?|secs?|yrs?|mos|gbs?|mbs?|tbs?|kbs?|"
    r"khz|mhz|ghz|hz|kws?|mws?|kcals?|cals?|oz|lbs?|yds?|"
    r"mph|kmph|sqft|rs|l|w|v)\b", re.IGNORECASE)


def _prepare(text: str) -> str:  # noqa: PLR0912, PLR0915 — one branch per spelling family
    prepared = text or ""
    if "Ã" in prepared or "â€" in prepared:
        prepared = _repair_mojibake(prepared)
    if "." in prepared:
        # P37-EXTRACT-RAG: dotted degrees join first, so the
        # acronym expansion below can read B.Tech as btech.
        prepared = re.sub(
            r"(?i)\b(b|m)\.(tech|sc|com)\b",
            lambda m: m.group(1) + m.group(2), prepared)
    lowered = prepared.casefold()
    # P43-EXTRACT-RAG: longest phrase first — "goods and
    # services tax" (GST) inside the GSTIN phrase appended
    # "gst" mid-phrase and broke the longer match, so a
    # GSTIN document never stated gstin.
    for abbr, words, phrase, first_word in _ACRONYM_EXPANSIONS_SORTED:
        if abbr in lowered:
            prepared = re.sub(
                rf"(?i)\b{abbr}\b", f"{abbr} {words}", prepared)
        if first_word in lowered:
            prepared = re.sub(
                rf"(?i)\b{phrase}\b",
                lambda m, a=abbr: f"{m.group(0)} {a}", prepared)
    if "PAN" in prepared:
        prepared = re.sub(
            r"\bPAN\b", "PAN permanent account number", prepared)
    # The phrase side does not add "pan" (a pan is a cooking
    # word); the prefilter spells PAN for a phrase query and
    # the document side above expands PAN to the phrase.
    if "km/hr" in lowered or "km / hr" in lowered:
        prepared = re.sub(r"(?i)\bkm\s*/\s*hr\b", "kmh", prepared)
    if "m/s" in lowered:
        prepared = re.sub(
            r"(?<![\w/])m/s(?![\w/])",
            "m/s metres meters per second", prepared,
            flags=re.IGNORECASE)
    if "cetera" in lowered:
        prepared = re.sub(r"(?i)\bet\s+cetera\b", "etc", prepared)
    # P35-EXTRACT-RAG: i.e. is "that is" spelled short, a/c
    # before number/details is the account (a/c alone is also
    # air conditioning and stays), w/o is without.
    if "that is" in lowered:
        prepared = re.sub(r"(?i)\bthat\s+is\b", "that is ie",
                          prepared)
    if "a/c" in lowered:
        prepared = re.sub(
            r"(?i)\ba/c(?=\s+(?:number|no\.?|details)\b)",
            "account", prepared)
    if "w/o" in lowered:
        prepared = re.sub(r"(?i)(?<!\w)w/o(?!\w)", "without",
                          prepared)
    # P36-EXTRACT-RAG: Indian form shortenings c/o, s/o, d/o
    # (w/o above stays "without"; the wife-of reading is not
    # guessed), dotted meridiems standing alone (a.m. is am),
    # mph spelled out, and glued units split (500ml).
    if "/o" in lowered:
        for short, words in (("c/o", "care of"),
                             ("s/o", "son of"),
                             ("d/o", "daughter of")):
            prepared = re.sub(
                rf"(?i)(?<!\w){short}(?!\w)", words, prepared)
    if ".m" in lowered:
        prepared = re.sub(r"(?i)\ba\.m\.?(?!\w)", "am", prepared)
        prepared = re.sub(r"(?i)\bp\.m\.?(?!\w)", "pm", prepared)
    if "mph" in lowered or "miles per hour" in lowered:
        prepared = re.sub(r"(?i)\bmph\b",
                          "mph miles per hour", prepared)
        prepared = re.sub(r"(?i)\bmiles\s+per\s+hour\b",
                          "miles per hour mph", prepared)
    # P37-EXTRACT-RAG: dotted degrees join (B.Tech is btech),
    # rs500 is 500 rupees written tight, kWh is kilowatt
    # hour, cu m / cu ft are cubic units, and sl no / ref no
    # are the serial/reference number phrases written short.
    if "rs" in lowered:
        prepared = re.sub(
            r"(?i)(?<!\w)rs\.?\s*(?=\d)", "rupees ", prepared)
    if "kwh" in lowered or "kilowatt" in lowered:
        prepared = re.sub(r"(?i)\bkwh\b",
                          "kwh kilowatt hour", prepared)
        prepared = re.sub(r"(?i)\bkilowatt[ -]hours?\b",
                          "kilowatt hour kwh", prepared)
    if "cu" in lowered:
        prepared = re.sub(r"(?i)\bcu\.?\s*m\.?\b",
                          "cubic metre meter", prepared)
        prepared = re.sub(r"(?i)\bcu\.?\s*ft\.?\b",
                          "cubic feet foot", prepared)
    if "no" in lowered:
        prepared = re.sub(r"(?i)\bsl\.?\s*no\.?\b",
                          "serial number", prepared)
        prepared = re.sub(r"(?i)\bref\.?\s*no\.?\b",
                          "reference number", prepared)
    # P38-EXTRACT-RAG: form-field phrases written short
    # (ph/mob/tel no, email id, pin + code, std + class
    # number, pan card), kmph spelled out like mph, and
    # hall ticket / admit card — the same document under
    # its two Indian names, each side stating the other.
    if "no" in lowered or "email" in lowered:
        prepared = re.sub(r"(?i)\bph\.?\s*no\.?\b",
                          "phone number", prepared)
        prepared = re.sub(r"(?i)\bmob\.?\s*no\.?\b",
                          "mobile number", prepared)
        prepared = re.sub(r"(?i)\btel\.?\s*no\.?\b",
                          "telephone number", prepared)
        prepared = re.sub(r"(?i)\bemail\s+id\b",
                          "email address id", prepared)
        prepared = re.sub(r"(?i)\bemail\s+address\b",
                          "email address id", prepared)
    if "pin" in lowered:
        prepared = re.sub(r"(?i)\bpin(?=\s*\d{6}\b)",
                          "pincode", prepared)
    if "std" in lowered:
        prepared = re.sub(r"(?i)\bstd\.?\s*(?=\d)",
                          "class ", prepared)
    if "pan" in lowered:
        prepared = re.sub(r"(?i)\bpan\s+card\b",
                          "permanent account number card",
                          prepared)
        # P45-EXTRACT-RAG: the joined pancard spelling is
        # the same card; only the spaced phrase folded.
        prepared = re.sub(r"(?i)\bpancard\b",
                          "permanent account number card",
                          prepared)
    if "kmph" in lowered or "km/h" in lowered \
            or "kilomet" in lowered:
        prepared = re.sub(
            r"(?i)\bkmph\b|(?<![\w/])km/h(?![\w/])",
            "kmph kilometres kilometers per hour", prepared)
        prepared = re.sub(
            r"(?i)\bkilometres?\s+per\s+hour\b"
            r"|\bkilometers?\s+per\s+hour\b",
            "kilometres per hour kmph", prepared)
    if "ticket" in lowered or "admit" in lowered:
        prepared = re.sub(r"(?i)\bhall\s+ticket\b",
                          "hall ticket admit card", prepared)
        prepared = re.sub(r"(?i)\badmit\s+card\b",
                          "admit card hall ticket", prepared)
    # P39-EXTRACT-RAG: rakhi is Raksha Bandhan written
    # short, and non-veg / non veg / non vegetarian /
    # nonvegetarian are one word spelled four ways; each
    # side states the other.
    if "rakhi" in lowered or "raksha" in lowered:
        prepared = re.sub(r"(?i)\brakhi\b",
                          "rakhi raksha bandhan", prepared)
        prepared = re.sub(r"(?i)\braksha\s+bandhan\b",
                          "raksha bandhan rakhi", prepared)
    if "non" in lowered:
        prepared = re.sub(
            r"(?i)\bnon[ -]?veg(?:etarian)?\b"
            r"|\bnon\s+vegetarian\b",
            "nonvegetarian", prepared)
    if any(ch.isdigit() for ch in prepared):
        prepared = _GLUED_UNIT_RE.sub(r"\1 \2", prepared)
    if any(mark in prepared for mark in _INVISIBLE_MARKS) or any(
            "\u202a" <= ch <= "\u202e" or "\u2066" <= ch <= "\u2069"
            or "\ufe00" <= ch <= "\ufe0f" for ch in prepared):
        prepared = _join_invisible(prepared)
    if "," in prepared:
        prepared = _GROUPED_NUMBER_RE.sub(
            lambda m: m.group(1).replace(",", ""), prepared)
    if any(space in prepared
           for space in ("\u00a0", "\u202f", "\u2009")):
        prepared = _SPACE_GROUPED_RE.sub(
            lambda m: re.sub(r"[\u00a0\u202f\u2009]", "",
                             m.group(1)), prepared)
    if "'" in prepared or "\u2019" in prepared \
            or "\u02bc" in prepared:
        prepared = _CONTRACTION_RE.sub("", prepared)
    if any(fraction in prepared for fraction in _FRACTIONS):
        prepared = prepared.translate(
            {ord(k): v for k, v in _FRACTIONS.items()})
    # P32-EXTRACT-RAG: spelled forms that are two tokens or a
    # fraction are one search term (per cent / 50%, half / 1/2,
    # twenty-one / 21 — cardinals never met digits at all).
    if "per" in prepared.casefold():
        prepared = re.sub(r"(?i)\bper\s+cent\b", "percent", prepared)
    if "/" in prepared:
        prepared = re.sub(r"(?<!\d)1/2(?!\d)", " half ", prepared)
        prepared = re.sub(r"(?<!\d)1/4(?!\d)", " quarter ", prepared)
    if "-" in prepared or " " in prepared:
        prepared = re.sub(
            r"(?i)\b(twenty|thirty|forty|fifty|sixty|seventy|"
            r"eighty|ninety)[- ](one|two|three|four|five|six|"
            r"seven|eight|nine)\b",
            lambda m: m.group(1).casefold() + m.group(2).casefold(),
            prepared)
        # P33-EXTRACT-RAG: compound ordinals join the same way
        # (twenty-first / 21st — the P32 leftover scored 0).
        prepared = re.sub(
            r"(?i)\b(twenty|thirty|forty|fifty|sixty|seventy|"
            r"eighty|ninety)[- ](first|second|third|fourth|fifth|"
            r"sixth|seventh|eighth|ninth)\b",
            lambda m: m.group(1).casefold() + m.group(2).casefold(),
            prepared)
    # P33-EXTRACT-RAG: dotted Latin abbreviations, squared/
    # cubed units, version shorthand, decimal fractions and
    # dimension spellings are the same term written short
    # (e.g./for example, m²/square metres, v2/version 2,
    # 0.5/half, 3x4/3×4). The spelled form rides beside the
    # short one; a hex literal (0x10) is not a dimension.
    if "." in prepared:
        prepared = re.sub(r"(?i)\be\.g\.?(?=\s|$|[,;:])",
                          "eg example", prepared)
        prepared = re.sub(r"(?i)\bi\.e\.?(?=\s|$|[,;:])",
                          "ie that is", prepared)
        prepared = re.sub(r"(?<!\d)0\.5(?!\d)", "0.5 half", prepared)
        prepared = re.sub(r"(?<!\d)0\.25(?!\d)",
                          "0.25 quarter", prepared)
        prepared = re.sub(r"(?<!\d)0\.75(?!\d)",
                          "0.75 three quarters", prepared)
    if "²" in prepared or "³" in prepared:
        prepared = prepared.replace("m²", "m2 square metres")
        prepared = prepared.replace("m³", "m3 cubic metres")
        prepared = prepared.replace("ft²", "ft2 square feet")
    if "sq" in prepared.casefold():
        prepared = re.sub(r"(?i)\bsq\.?\s*ft\.?\b|\bsqft\b",
                          "sqft square feet", prepared)
        # P35-EXTRACT-RAG: sq m / sq km / sq cm beside sq ft.
        prepared = re.sub(
            r"(?i)\bsq\.?\s*km\.?\b|\bsqkm\b",
            "sqkm square kilometres kilometers", prepared)
        prepared = re.sub(
            r"(?i)\bsq\.?\s*cm\.?\b|\bsqcm\b",
            "sqcm square centimetres centimeters", prepared)
        prepared = re.sub(
            r"(?i)\bsq\.?\s*m\.?\b|\bsqm\b",
            "sqm square metres meters", prepared)
    if "v" in prepared.casefold():
        prepared = re.sub(
            r"(?i)(?<![\w.])v(\d+(?:\.\d+)?)\b",
            lambda m: f"v{m.group(1)} version {m.group(1)}",
            prepared)
    if "x" in prepared.casefold() or "×" in prepared:
        prepared = re.sub(
            r"(?<![\w.])(\d+)\s*[x×]\s*(\d+)(?![\w])",
            lambda m: m.group(0) if m.group(1) == "0"
            else f"{m.group(1)} {m.group(2)}",
            prepared)
    if "+" in prepared or "#" in prepared or "." in prepared:
        for pattern, replacement in _TECH_SPELLINGS:
            prepared = pattern.sub(replacement, prepared)
    # P31-EXTRACT-RAG: unit/currency symbols are the spelled
    # word in short form (50% / 30° / 10 Ω / ₹500); a searcher
    # types the word. Only the symbol shapes fold — a % or $
    # in code with no digit beside it is left alone.
    if any(sym in prepared for sym in "%°ΩΩÅ₹€£$′″"):
        prepared = re.sub(r"(?i)°\s*c\b", " celsius", prepared)
        prepared = re.sub(r"(?i)°\s*f\b", " fahrenheit", prepared)
        prepared = re.sub(r"(?<=\d)\s*%", " percent", prepared)
        # P35-EXTRACT-RAG: a bare headline "% increase" is the
        # percent word in symbol form.
        prepared = re.sub(r"(?:^|(?<=[\s(]))%(?=\s)",
                          "percent", prepared)
        prepared = re.sub(r"(?<=\d)\s*°", " degrees", prepared)
        prepared = re.sub(r"(?<=\d)\s*′", " feet", prepared)
        prepared = re.sub(r"(?<=\d)\s*″", " inches", prepared)
        prepared = prepared.replace("Ω", " ohm ").replace(
            "Ω", " ohm ").replace("Å", " angstrom ")
        prepared = re.sub(r"(?<!\w)Å(?!\w)", " angstrom ", prepared)
        prepared = prepared.replace("₹", " rupees ").replace(
            "€", " euros ").replace("£", " pounds ")
        prepared = re.sub(r"\$(?=\d)|(?<=\d)\$", " dollars ",
                          prepared)
    return prepared


def _raw_terms(text: str,
               prepared: str | None = None) -> list[tuple[str, str]]:
    """(raw, folded) content terms of *text*, stopwords removed.

    FIX24-SPEED: ``prepared`` lets a caller that already ran
    ``_prepare(text)`` share it (tokenize/coverage prepared the same
    text three-plus times); the gate still reads the original text.
    """
    if not text:
        return []
    if prepared is None:
        prepared = _prepare(text)
    terms = []
    for raw in _TOKEN_RE.findall(prepared):
        folded = _fold_token(raw)
        if folded and folded not in _STOPWORDS:
            terms.append((raw, folded))
    return terms


def content_terms(text: str) -> list[str]:
    """Folded content terms WITHOUT n-gram expansion.

    For query rewriting: joining expanded tokens turned a Thai/CJK
    query into n-gram soup whose embedding and re-tokenisation were
    both worse than the phrase the user typed. Spaced-script terms
    are exactly what ``tokenize`` returned before expansion existed.
    """
    return [folded for _raw, folded in _raw_terms(text)]


_CAMEL_BOUNDARY_RE = re.compile(r"[a-z0-9][A-Z]|[A-Z][A-Z][a-z]")


def _camel_parts(raw: str) -> list[str]:
    """Folded parts of a camelCase identifier (getUserById ->
    get/user/by/id, HTTPServer -> http/server). The whole token is
    always kept by the caller, so an exact-compound query still
    matches; parts only add recall for "user id" style queries."""
    if not _CAMEL_BOUNDARY_RE.search(raw) and (
            raw.isascii()
            or not (any(ch.isupper() for ch in raw)
                    and any(ch.islower() for ch in raw))):
        return []
    parts, start = [], 0
    for i in range(1, len(raw)):
        prev, cur = raw[i - 1], raw[i]
        nxt = raw[i + 1] if i + 1 < len(raw) else ""
        if cur.isupper() and (prev.islower() or prev.isdigit()
                              or (prev.isupper() and nxt.islower())):
            parts.append(raw[start:i])
            start = i
    parts.append(raw[start:])
    if len(parts) < 2:
        return []
    return [folded for part in parts
            if len(folded := _fold_token(part)) >= 2]


# P29-EXTRACT-RAG: separator-joined compounds are one word
# spelled two ways (well-known/wellknown, Node.js/nodejs,
# e-mail/email, snake_case, TCP/IP, mother-in-law) — the
# recorded P28 leftover scored BM25 0 in both directions.
# tokenize keeps the parts (existing recall) and also emits
# the joined compound, mirroring camelCase whole+parts.
# Pure-number joins (2026-12-15, 3.14) are dates/decimals,
# not compounds, and a space never joins ("hell o" != hello).
_COMPOUND_SEP = ("[-._/'\u2019\u02bc\u2010\u2011\u2012\u2013"
                 "\u2014\u2015\u00b7\u2024\u2212\u2044\uff0f\uff3f]")
_COMPOUND_RE = re.compile(
    _TOKEN_RE.pattern + f"(?:{_COMPOUND_SEP}" + _TOKEN_RE.pattern + ")+",
    re.UNICODE)


def _compounds(text: str,
               prepared: str | None = None) -> list[tuple[str, list[str]]]:
    """(joined, folded non-stopword parts) per compound in *text*."""
    if not text or not any(sep in text for sep in "-._/'\u2019"
                           "\u02bc\u2010\u2011\u2012\u2013\u2014"
                           "\u2015\u00b7\u2024\u2212\u2044"
                           "\uff0f\uff3f"):
        return []
    out: list[tuple[str, list[str]]] = []
    for match in _COMPOUND_RE.finditer(
            _prepare(text) if prepared is None else prepared):
        raw_parts = re.split(_COMPOUND_SEP, match.group(0))
        if not 2 <= len(raw_parts) <= 5:
            continue
        folded = [_fold_token(part) for part in raw_parts]
        joined = "".join(folded)
        if len(joined) < 3 or joined in _STOPWORDS:
            continue
        if not any(ch.isalpha() for ch in joined):
            continue
        parts = [part for part in folded
                 if part and part not in _STOPWORDS]
        out.append((joined, parts))
    return out


# P30-EXTRACT-RAG: Germanic digraph spellings — Müller is
# written Mueller, Søren Soeren, Schäfer Schaefer when the
# umlaut is unavailable. tokenize emits the digraph variant
# beside the folded form (mirroring camelCase whole+parts),
# and a "ue" between consonants also emits its collapsed form
# so the plain-ASCII query (muller) meets the digraph document
# (Mueller). "oe"/"ae" do not collapse — poet/Michael are not
# pöt/Michäl.
_DIGRAPH = {"ä": "ae", "ö": "oe", "ü": "ue", "å": "aa",
            "ø": "oe", "æ": "ae", "œ": "oe"}
_UE_COLLAPSE_RE = re.compile(
    r"(?<=[bcdfghjklmnpqrstvwxz])ue(?=[bcdfghjklmnpqrstvwxz])")


# P31-EXTRACT-RAG: regular English inflection is one word in two
# shapes (cats/cat, cities/city, running/run, John's/John — the
# possessive already folds to johns). tokenize emits the base
# form beside the inflected one, mirroring digraph variants, so
# either query shape meets either document shape; coverage counts
# the group as one piece of evidence. Conservative guards keep
# glass/news/bus/analysis from stemming into other words, and a
# small exception set covers -ing/-s nouns that are not inflections
# of the stem they would produce. This is search correctness for
# text already stored, not UI language expansion.
_IRREGULAR = {
    "children": "child", "men": "man", "women": "woman",
    "feet": "foot", "teeth": "tooth", "geese": "goose",
    "mice": "mouse", "people": "person", "oxen": "ox",
    # P32-EXTRACT-RAG: -f/-fe plurals and learned plurals.
    "lives": "life", "wives": "wife", "wolves": "wolf",
    "knives": "knife", "leaves": "leaf", "halves": "half",
    "shelves": "shelf", "thieves": "thief", "loaves": "loaf",
    "analyses": "analysis", "crises": "crisis",
    "theses": "thesis", "diagnoses": "diagnosis",
    "indices": "index", "matrices": "matrix",
    "vertices": "vertex", "appendices": "appendix",
    "criteria": "criterion", "phenomena": "phenomenon",
    "cacti": "cactus", "fungi": "fungus", "nuclei": "nucleus",
    "alumni": "alumnus", "bacteria": "bacterium",
    "curricula": "curriculum", "memoranda": "memorandum",
    "strata": "stratum", "errata": "erratum",
}
_IRREGULAR_REVERSE = {base: form for form, base in _IRREGULAR.items()}
_STEM_EXCEPTIONS = frozenset({
    "news", "series", "species", "always", "perhaps", "besides",
    "morning", "evening", "during", "something", "anything",
    "nothing", "ceiling", "hundred", "sacred", "wicked",
    "business", "analysis", "status", "lens", "chaos",
})
_ORDINALS = {
    "first": "1st", "second": "2nd", "third": "3rd",
    "fourth": "4th", "fifth": "5th", "sixth": "6th",
    "seventh": "7th", "eighth": "8th", "ninth": "9th",
    "tenth": "10th", "eleventh": "11th", "twelfth": "12th",
    "thirteenth": "13th", "fourteenth": "14th", "fifteenth": "15th",
    "sixteenth": "16th", "seventeenth": "17th",
    "eighteenth": "18th", "nineteenth": "19th", "twentieth": "20th",
    # P33-EXTRACT-RAG: the tens/hundred/thousand ordinals and
    # compound ordinals (twenty-first/21st) join first..twentieth.
    "thirtieth": "30th", "fortieth": "40th", "fiftieth": "50th",
    "sixtieth": "60th", "seventieth": "70th", "eightieth": "80th",
    "ninetieth": "90th", "hundredth": "100th",
    "thousandth": "1000th",
}
_ORDINAL_UNITS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9,
}
_COMPOUND_ORDINALS = {}
for _ten, _tens in (("twenty", 20), ("thirty", 30), ("forty", 40),
                    ("fifty", 50), ("sixty", 60), ("seventy", 70),
                    ("eighty", 80), ("ninety", 90)):
    for _unit, _digit in _ORDINAL_UNITS.items():
        _number = _tens + _digit
        _suffix = {1: "st", 2: "nd", 3: "rd"}.get(_digit, "th")
        _COMPOUND_ORDINALS[_ten + _unit] = f"{_number}{_suffix}"
_ORDINAL_WORDS = {digit: word for word, digit in _ORDINALS.items()}
_ORDINAL_WORDS.update(
    {digit: word for word, digit in _COMPOUND_ORDINALS.items()})
_SYMBOL_FORMS = {
    "percent": ("%",), "degree": ("°",), "degrees": ("°",),
    "celsius": ("°C", "°c"), "fahrenheit": ("°F", "°f"),
    "ohm": ("Ω", "Ω"), "ohms": ("Ω", "Ω"),
    "angstrom": ("Å", "Å"), "angstroms": ("Å", "Å"),
    "rupee": ("₹",), "rupees": ("₹",),
    "euro": ("€",), "euros": ("€",),
    "pound": ("£",), "pounds": ("£",),
    "dollar": ("$",), "dollars": ("$",),
    "feet": ("′",), "inches": ("″",),
}

# P32-EXTRACT-RAG: the P31 leftovers plus the families probing
# showed scored BM25 0 both ways — British/American spellings,
# cardinal number words vs digits, comparatives, irregular
# verbs, month/unit/title abbreviations, space compounds and
# negated contractions. Variants ride the same _variant_group
# machinery as inflection, so coverage counts each group as one
# piece of evidence and the prefilter (which spells tokenize's
# variant terms) fetches the other spelling. This is search
# correctness for text already stored, not UI language work.
_CARDINALS = {
    "zero": "0", "one": "1", "two": "2", "three": "3",
    "four": "4", "five": "5", "six": "6", "seven": "7",
    "eight": "8", "nine": "9", "ten": "10", "eleven": "11",
    "twelve": "12", "thirteen": "13", "fourteen": "14",
    "fifteen": "15", "sixteen": "16", "seventeen": "17",
    "eighteen": "18", "nineteen": "19", "twenty": "20",
    "thirty": "30", "forty": "40", "fifty": "50",
    "sixty": "60", "seventy": "70", "eighty": "80",
    "ninety": "90", "hundred": "100", "thousand": "1000",
    "million": "1000000", "billion": "1000000000",
    "trillion": "1000000000000",
}
_CARDINAL_WORDS = {digit: word for word, digit in _CARDINALS.items()}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
         "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_UNITS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
          "six": 6, "seven": 7, "eight": 8, "nine": 9}
_COMPOUND_CARDINALS = {
    ten + unit: str(_TENS[ten] + _UNITS[unit])
    for ten in _TENS for unit in _UNITS}
_COMPOUND_CARDINAL_WORDS = {
    digit: word for word, digit in _COMPOUND_CARDINALS.items()}

_IRREGULAR_VERBS = {
    "went": "go", "gone": "go", "made": "make",
    "took": "take", "taken": "take", "came": "come",
    "gave": "give", "given": "give", "found": "find",
    "thought": "think", "bought": "buy", "brought": "bring",
    "taught": "teach", "caught": "catch", "wrote": "write",
    "written": "write", "spoke": "speak", "spoken": "speak",
    "broke": "break", "broken": "break", "chose": "choose",
    "chosen": "choose", "drove": "drive", "driven": "drive",
    "ate": "eat", "eaten": "eat", "fell": "fall",
    "fallen": "fall", "felt": "feel", "kept": "keep",
    "slept": "sleep", "met": "meet", "paid": "pay",
    "said": "say", "sold": "sell", "told": "tell",
    "stood": "stand", "understood": "understand", "won": "win",
    "lost": "lose", "sent": "send", "built": "build",
    "spent": "spend", "grew": "grow", "grown": "grow",
    "knew": "know", "known": "know", "threw": "throw",
    "thrown": "throw", "wore": "wear", "worn": "wear",
    "began": "begin", "begun": "begin", "drank": "drink",
    "drunk": "drink", "sang": "sing", "sung": "sing",
    "sat": "sit", "ran": "run", "got": "get",
    "became": "become", "forgot": "forget",
    "forgotten": "forget", "hid": "hide", "hidden": "hide",
    "bit": "bite", "bitten": "bite", "rode": "ride",
    "ridden": "ride", "rose": "rise", "risen": "rise",
    "shook": "shake", "shaken": "shake", "stole": "steal",
    "stolen": "steal", "woke": "wake", "woken": "wake",
    "drew": "draw", "drawn": "draw", "flew": "fly",
    "flown": "fly", "froze": "freeze", "frozen": "freeze",
    "learnt": "learn", "spelt": "spell", "burnt": "burn",
    "dreamt": "dream", "leapt": "leap", "spilt": "spill",
    "spoilt": "spoil", "dealt": "deal", "meant": "mean",
    "lent": "lend", "bent": "bend", "crept": "creep",
    "wept": "weep", "swept": "sweep", "knelt": "kneel",
    "dwelt": "dwell",
}
_VERB_FORMS: dict[str, list[str]] = {}
for _form, _base in _IRREGULAR_VERBS.items():
    _VERB_FORMS.setdefault(_base, []).append(_form)

# Comparatives from a known adjective list only: a generic
# -er strip turns mother/number/butter into moth/numb/butt.
_COMPARATIVE_ADJECTIVES = (  # noqa: SIM905 — a word list reads as words
    "fast slow big small large happy easy early late high low "
    "long short strong weak young old new hard soft quick "
    "bright dark light heavy busy pretty funny sunny rainy "
    "healthy wealthy safe wide narrow simple gentle brave "
    "nice fine free true full clean clear deep cheap rich "
    "poor tall thick thin hot cold warm cool wet dry sad "
    "glad mad fat flat red slim sweet sour sharp smooth "
    "rough tough loud quiet clever polite common pleasant "
    "modern simple humble subtle feeble noble stable able "
    "likely lonely lovely friendly deadly costly timely "
    "ugly silly merry jolly cozy cosy grey gray"
).split()  # noqa: SIM905 — a word list reads as words


def _comparative_forms(base: str) -> tuple[str, str]:
    if base.endswith("y") and base[-2] not in "aeiou":
        return base[:-1] + "ier", base[:-1] + "iest"
    if base.endswith("e"):
        return base + "r", base + "st"
    if len(base) <= 4 and base[-1] not in "aeiouwxy" \
            and base[-2] in "aeiou" and base[-3] not in "aeiou":
        return base + base[-1] + "er", base + base[-1] + "est"
    return base + "er", base + "est"


_COMPARATIVES: dict[str, str] = {}
_COMPARATIVE_FORMS: dict[str, list[str]] = {}
for _adj in _COMPARATIVE_ADJECTIVES:
    _er, _est = _comparative_forms(_adj)
    _COMPARATIVES[_er] = _adj
    _COMPARATIVES[_est] = _adj
    _COMPARATIVE_FORMS[_adj] = [_er, _est]
for _form, _base in {
        "better": "good", "best": "good", "worse": "bad",
        "worst": "bad", "farther": "far", "farthest": "far",
        "further": "far", "furthest": "far", "elder": "old",
        "eldest": "old"}.items():
    _COMPARATIVES[_form] = _base
    _COMPARATIVE_FORMS.setdefault(_base, []).append(_form)

# Abbreviation <-> expansion pairs (months, units, titles,
# common shortenings). Ambiguous ones stay out: st (saint/
# street), rd, no (number/negation), sun/sat (words themselves).
_ALIAS_PAIRS = [
    ("jan", "january"), ("feb", "february"), ("mar", "march"),
    ("apr", "april"), ("jun", "june"), ("jul", "july"),
    ("aug", "august"), ("sep", "september"),
    ("sept", "september"), ("oct", "october"),
    ("nov", "november"), ("dec", "december"),
    # P33-EXTRACT-RAG: weekday shortenings beside the month
    # ones (sat/sun stay out — a verb and a noun themselves).
    ("mon", "monday"), ("tue", "tuesday"), ("tues", "tuesday"),
    ("wed", "wednesday"), ("thu", "thursday"),
    ("thur", "thursday"), ("thurs", "thursday"),
    ("fri", "friday"),
    ("qty", "quantity"), ("amt", "amount"), ("rs", "rupee"),
    ("kmph", "kmh"), ("eg", "example"),
    # P34-EXTRACT-RAG: Indian spellings/abbreviations and the
    # British forms no rule spells (favourite's our is not at
    # the end, enrolment's doubled l takes -ment).
    ("aadhar", "aadhaar"), ("wt", "weight"),
    ("appt", "appointment"), ("pic", "picture"),
    # P35-EXTRACT-RAG: address/time shortenings and the
    # okay spelling (apt/pc stay out — adjective / ambiguous).
    ("bldg", "building"), ("hwy", "highway"),
    # P36-EXTRACT-RAG: form/company shortenings (pvt/dist/
    # asst/txn/mob/tel/addr/misc), kilo, xmas, focussed and
    # the remaining unit shortenings (yd/lbs/kgs).
    ("pvt", "private"), ("dist", "district"),
    ("asst", "assistant"), ("txn", "transaction"),
    ("mob", "mobile"), ("tel", "telephone"),
    ("addr", "address"), ("misc", "miscellaneous"),
    ("kilo", "kilogram"), ("kilos", "kilogram"),
    ("xmas", "christmas"), ("focussed", "focused"),
    ("yd", "yard"), ("yds", "yard"), ("lbs", "pound"),
    ("kgs", "kilogram"),
    # P37-EXTRACT-RAG: institution/address shortenings and
    # the paisa/paise irregular plural (nr/sec/ph stay out —
    # rival readings).
    ("inst", "institute"), ("assoc", "association"),
    ("extn", "extension"), ("blk", "block"),
    ("flr", "floor"), ("paisa", "paise"),
    ("etc", "etcetera"),
    # P38-EXTRACT-RAG: renamed cities and festival/title
    # spellings are the same place/day written as the user
    # knows it (Bangalore/Bengaluru, Deepavali/Diwali);
    # unit-plural shortenings (gms/cms/mtrs) beside the
    # singular ones already here. st (saint/street) and
    # mum/mom stay out — rival readings.
    ("bangalore", "bengaluru"), ("bombay", "mumbai"),
    ("madras", "chennai"), ("calcutta", "kolkata"),
    ("banaras", "varanasi"), ("allahabad", "prayagraj"),
    ("poona", "pune"), ("deepavali", "diwali"),
    ("dussehra", "dasara"), ("shri", "sri"),
    ("smt", "shrimati"), ("adv", "advocate"),
    ("engr", "engineer"), ("veg", "vegetarian"),
    ("agri", "agriculture"), ("cert", "certificate"),
    ("deduction", "deducted"),
    ("gms", "gram"), ("cms", "centimetre"),
    ("cms", "centimeter"), ("mtrs", "metre"),
    ("mtrs", "meter"), ("mths", "month"),
    ("kms", "kilometre"), ("kms", "kilometer"),
    ("mls", "millilitre"), ("mls", "milliliter"),
    ("ltrs", "litre"), ("ltrs", "liter"),
    ("w", "watt"), ("v", "volt"), ("voltage", "volt"),
    # P39-EXTRACT-RAG: the renamed-place list continued
    # (Gurgaon/Gurugram, Baroda/Vadodara, Vizag/
    # Visakhapatnam), everyday shortenings (hosp/acct/capt),
    # centigrade, the INR code beside rupees and lac beside
    # lakh. col stays out — colonel/column/colony rival.
    ("gurgaon", "gurugram"), ("baroda", "vadodara"),
    ("cochin", "kochi"),
    ("trivandrum", "thiruvananthapuram"),
    ("mysore", "mysuru"), ("orissa", "odisha"),
    ("pondicherry", "puducherry"),
    ("vizag", "visakhapatnam"), ("gauhati", "guwahati"),
    ("hubli", "hubballi"), ("belgaum", "belagavi"),
    ("gulbarga", "kalaburagi"),
    ("uttaranchal", "uttarakhand"),
    ("hosp", "hospital"), ("acct", "account"),
    ("capt", "captain"), ("centigrade", "celsius"),
    ("inr", "rupee"), ("lac", "lakh"),
    # P40-EXTRACT-RAG: the renamed-place list continued
    # again (Aurangabad/Sambhajinagar — the full new name
    # carries the alias token — Osmanabad/Dharashiv,
    # Faizabad/Ayodhya, Ooty/Udhagamandalam), subject
    # shortenings, and transliteration spellings of the
    # same festival/food word. eng/bio stay out —
    # English/biography are rival readings.
    ("aurangabad", "sambhajinagar"),
    ("osmanabad", "dharashiv"), ("faizabad", "ayodhya"),
    ("simla", "shimla"), ("ooty", "udhagamandalam"),
    ("tanjore", "thanjavur"),
    ("tinnevelly", "tirunelveli"), ("cawnpore", "kanpur"),
    ("dacca", "dhaka"), ("rangoon", "yangon"),
    ("peking", "beijing"),
    ("sci", "science"), ("chem", "chemistry"),
    ("phy", "physics"), ("hist", "history"),
    ("geo", "geography"), ("resv", "reservation"),
    ("regn", "registration"),
    ("navratri", "navaratri"), ("muharram", "moharam"),
    ("biryani", "biriyani"), ("idli", "idly"),
    ("sabzi", "sabji"),
    # P41-EXTRACT-RAG: the renamed-place list continued
    # (Kerala/Tamil old names, Benares, Burma/Siam/Formosa/
    # Swaziland) and transliteration spellings of the same
    # festival/food/name word. Holland stays out — a region,
    # not the country's other name.
    ("jubbulpore", "jabalpur"), ("quilon", "kollam"),
    ("alleppey", "alappuzha"), ("calicut", "kozhikode"),
    ("trichur", "thrissur"), ("palghat", "palakkad"),
    ("cannanore", "kannur"), ("tuticorin", "thoothukudi"),
    ("conjeevaram", "kanchipuram"),
    ("trichinopoly", "tiruchirappalli"),
    ("benares", "varanasi"), ("burma", "myanmar"),
    ("siam", "thailand"), ("formosa", "taiwan"),
    ("swaziland", "eswatini"),
    ("koran", "quran"), ("mohammed", "muhammad"),
    ("mohammad", "muhammad"), ("mecca", "makkah"),
    ("medina", "madinah"), ("ramzan", "ramadan"),
    ("hajj", "haj"), ("laxmi", "lakshmi"),
    ("ganpati", "ganesh"), ("cauvery", "kaveri"),
    ("dosai", "dosa"), ("sambhar", "sambar"),
    ("poori", "puri"), ("parantha", "paratha"),
    # P42-EXTRACT-RAG: the renamed-place list continued
    # (Karnataka/Andhra/Kerala/Tamil/Bengal/Odisha/Assam/
    # Bihar old names, Rhodesia/Abyssinia/Dahomey/
    # Basutoland/Bechuanaland/Nyasaland, Constantinople/
    # Smyrna/Angora) and river/food/festival
    # transliteration spellings of the same word.
    ("mangalore", "mangaluru"), ("shimoga", "shivamogga"),
    ("tumkur", "tumakuru"), ("bellary", "ballari"),
    ("bijapur", "vijayapura"), ("cuddapah", "kadapa"),
    ("bezwada", "vijayawada"), ("cocanada", "kakinada"),
    ("masulipatnam", "machilipatnam"),
    ("tellicherry", "thalassery"), ("kasargod", "kasaragod"),
    ("wynad", "wayanad"), ("chingleput", "chengalpattu"),
    ("negapatam", "nagapattinam"),
    ("ramnad", "ramanathapuram"), ("burdwan", "bardhaman"),
    ("midnapore", "medinipur"), ("berhampore", "baharampur"),
    ("balasore", "baleshwar"), ("keonjhar", "kendujhar"),
    ("nowgong", "nagaon"), ("monghyr", "munger"),
    ("purnea", "purnia"), ("brindavan", "vrindavan"),
    ("rhodesia", "zimbabwe"), ("abyssinia", "ethiopia"),
    ("dahomey", "benin"), ("basutoland", "lesotho"),
    ("bechuanaland", "botswana"), ("nyasaland", "malawi"),
    ("constantinople", "istanbul"), ("smyrna", "izmir"),
    ("angora", "ankara"),
    ("ganga", "ganges"), ("jumna", "yamuna"),
    ("kistna", "krishna"), ("nerbudda", "narmada"),
    ("satluj", "sutlej"), ("hugli", "hooghly"),
    ("bagdad", "baghdad"), ("teheran", "tehran"),
    ("baisakhi", "vaisakhi"), ("rasogolla", "rasgulla"),
    ("burfi", "barfi"), ("laddoo", "laddu"),
    ("jilapi", "jalebi"), ("halva", "halwa"),
    ("chapatti", "chapati"), ("wada", "vada"),
    ("oothappam", "uttapam"),
    # P43-EXTRACT-RAG: the renamed-place list continued
    # (MP/Gujarat/Rajasthan/UP/Goa old names, Leningrad's
    # successors aside — Stalingrad/Batavia/Kampuchea/
    # Byzantium/Edo/Canton) and food transliteration
    # spellings of the same word. Karnavati (proposed,
    # not official), Marwar/Mewar (regions) and
    # saigon/ceylon/persia/holland (multi-word/historical,
    # P41 record) stay out.
    ("saugor", "sagar"), ("hoshangabad", "narmadapuram"),
    ("bhilsa", "vidisha"), ("amdavad", "ahmedabad"),
    ("bhaunagar", "bhavnagar"), ("junagarh", "junagadh"),
    ("kotah", "kota"), ("ulwar", "alwar"),
    ("bhurtpore", "bharatpur"), ("lakhnao", "lucknow"),
    ("akbarabad", "agra"), ("bareli", "bareilly"),
    ("muttra", "mathura"), ("dharmshala", "dharamshala"),
    ("aijal", "aizawl"), ("pataliputra", "patna"),
    ("tatanagar", "jamshedpur"), ("kataka", "cuttack"),
    ("bhuvaneswar", "bhubaneswar"), ("orugallu", "warangal"),
    ("indur", "nizamabad"), ("tirupathi", "tirupati"),
    ("rajamahendravaram", "rajahmundry"),
    ("madhurai", "madurai"), ("davanagere", "davangere"),
    ("udipi", "udupi"), ("dharwar", "dharwad"),
    ("bagalkote", "bagalkot"), ("panjim", "panaji"),
    ("madgaon", "margao"), ("mapuca", "mapusa"),
    ("karikal", "karaikal"), ("stalingrad", "volgograd"),
    ("batavia", "jakarta"), ("kampuchea", "cambodia"),
    ("byzantium", "istanbul"), ("edo", "tokyo"),
    ("canton", "guangzhou"), ("katmandu", "kathmandu"),
    ("thimpu", "thimphu"),
    ("chhole", "chole"), ("daal", "dal"),
    ("gobhi", "gobi"), ("mooli", "muli"),
    ("pao", "pav"), ("missal", "misal"),
    ("pohe", "poha"), ("uppuma", "upma"),
    ("kheema", "keema"), ("kabab", "kebab"),
    ("pakoda", "pakora"), ("bhajia", "bhajiya"),
    ("rabdi", "rabri"), ("faluda", "falooda"),
    ("chhas", "chaas"), ("sharbat", "sherbet"),
    # P44-EXTRACT-RAG: the renamed-place list continued
    # (Maharashtra/Gujarat/Rajasthan/Punjab/Haryana/
    # Uttarakhand/Bihar/Bengal/Assam/Kerala/Tamil old
    # names, Bangladesh renames, Tiflis/Erivan/Frunze/
    # Stalinabad/Tsaritsyn, Kyiv/Kharkiv/Odesa/Lviv
    # spellings, old China spellings, Danzig/Breslau/
    # Konigsberg/Reval/Wilno/Cracow/Praha/Warszawa) and
    # food transliteration spellings of the same word.
    # Islamabad/Anantnag stays out — a rival capital.
    ("sholapur", "solapur"), ("nasik", "nashik"),
    ("ahmednagar", "ahilyanagar"), ("broach", "bharuch"),
    ("cambay", "khambhat"), ("ajmere", "ajmer"),
    ("jeypore", "jaipur"), ("ferozepore", "ferozepur"),
    ("jullundur", "jalandhar"), ("hissar", "hisar"),
    ("sonepat", "sonipat"), ("hardwar", "haridwar"),
    ("mussorie", "mussoorie"), ("chapra", "chhapra"),
    ("maldah", "malda"), ("srirampur", "serampore"),
    ("sibsagar", "sivasagar"), ("coorg", "kodagu"),
    ("kovai", "coimbatore"), ("kadalur", "cuddalore"),
    ("ujjayini", "ujjain"), ("gwaliyar", "gwalior"),
    ("nimach", "neemuch"), ("chittagong", "chattogram"),
    ("comilla", "cumilla"), ("barisal", "barishal"),
    ("jessore", "jashore"), ("tiflis", "tbilisi"),
    ("erivan", "yerevan"), ("frunze", "bishkek"),
    ("stalinabad", "dushanbe"), ("tsaritsyn", "volgograd"),
    ("kiev", "kyiv"), ("kharkov", "kharkiv"),
    ("odessa", "odesa"), ("lvov", "lviv"),
    ("nanking", "nanjing"), ("chungking", "chongqing"),
    ("amoy", "xiamen"), ("foochow", "fuzhou"),
    ("tientsin", "tianjin"), ("mukden", "shenyang"),
    ("danzig", "gdansk"), ("breslau", "wroclaw"),
    ("konigsberg", "kaliningrad"), ("reval", "tallinn"),
    ("wilno", "vilnius"), ("cracow", "krakow"),
    ("praha", "prague"), ("warszawa", "warsaw"),
    ("khichri", "khichdi"), ("alu", "aloo"),
    ("pyaz", "pyaaz"), ("dhania", "dhaniya"),
    ("amchoor", "amchur"), ("shira", "sheera"),
    ("khir", "kheer"), ("sondesh", "sandesh"),
    ("loochi", "luchi"), ("aviyal", "avial"),
    ("aappam", "appam"), ("pittu", "puttu"),
    ("ilish", "hilsa"), ("pulav", "pulao"),
    ("kachauri", "kachori"), ("gujia", "gujiya"),
    ("tahri", "tehri"),
    # P45-EXTRACT-RAG: the renamed-place list continued
    # (old Indian spellings, Cabool/Candahar, European
    # endonym/old names, Leopoldville/Tananarive/Habana/
    # Chuquisaca) and food transliteration spellings of
    # the same word. Salisbury (a rival English city),
    # gent (a gentleman) and peta (the organisation)
    # stay out — rival readings.
    ("surrat", "surat"), ("dvaraka", "dwarka"),
    ("beekaneer", "bikaner"), ("oodypore", "udaipur"),
    ("jessulmer", "jaisalmer"), ("umritsar", "amritsar"),
    ("loodianah", "ludhiana"), ("umballa", "ambala"),
    ("paniput", "panipat"), ("mirut", "meerut"),
    ("allygurh", "aligarh"), ("goruckpore", "gorakhpur"),
    ("jhansee", "jhansi"), ("indoore", "indore"),
    ("bhopaul", "bhopal"), ("rutlam", "ratlam"),
    ("boorhanpoor", "burhanpur"), ("reewah", "rewa"),
    ("gya", "gaya"), ("bhaugulpore", "bhagalpur"),
    ("durbhunga", "darbhanga"), ("pooree", "puri"),
    ("sumbulpore", "sambalpur"), ("dibrooghur", "dibrugarh"),
    ("madura", "madurai"), ("velore", "vellore"),
    ("sikandarabad", "secunderabad"), ("nelloor", "nellore"),
    ("goontoor", "guntur"), ("kurnul", "kurnool"),
    ("cottayam", "kottayam"), ("dhulia", "dhule"),
    ("bhir", "beed"), ("cabool", "kabul"),
    ("candahar", "kandahar"), ("athina", "athens"),
    ("milano", "milan"), ("napoli", "naples"),
    ("venezia", "venice"), ("firenze", "florence"),
    ("torino", "turin"), ("genova", "genoa"),
    ("lisboa", "lisbon"), ("sevilla", "seville"),
    ("cordova", "cordoba"), ("wien", "vienna"),
    ("geneve", "geneva"), ("bruxelles", "brussels"),
    ("antwerpen", "antwerp"), ("brugge", "bruges"),
    ("helsingfors", "helsinki"), ("christiania", "oslo"),
    ("moskva", "moscow"), ("pressburg", "bratislava"),
    ("bucuresti", "bucharest"), ("beograd", "belgrade"),
    ("agram", "zagreb"), ("laibach", "ljubljana"),
    ("titograd", "podgorica"), ("leopoldville", "kinshasa"),
    ("tananarive", "antananarivo"), ("habana", "havana"),
    ("chuquisaca", "sucre"),
    ("biriani", "biryani"), ("qorma", "korma"),
    ("nehari", "nihari"), ("shaami", "shami"),
    ("galawati", "galouti"), ("qeema", "keema"),
    ("murg", "murgh"), ("karahi", "kadai"),
    ("bhoona", "bhuna"), ("tarka", "tadka"),
    ("zeera", "jeera"), ("ajowan", "ajwain"),
    ("kalaunji", "kalonji"), ("thoren", "thoran"),
    ("erisheri", "erissery"), ("koottu", "kootu"),
    ("idiappam", "idiyappam"), ("punukulu", "punugulu"),
    ("shondesh", "sandesh"), ("misti", "mishti"),
    ("pedha", "peda"), ("motichur", "motichoor"),
    ("gajjak", "gajak"), ("fulka", "phulka"),
    ("samoosa", "samosa"), ("vadai", "vada"),
    ("imarati", "imarti"), ("chatni", "chutney"),
    ("rayta", "raita"), ("papadum", "papad"),
    ("pappadam", "papad"), ("achaar", "achar"),
    ("murraba", "murabba"),
    # P46-EXTRACT-RAG: the renamed-place list continued
    # (European endonym/old names, Elisabethville/
    # Stanleyville/Gaberones, Singapura/Soerabaja/
    # Bandoeng/Djokjakarta, Hankow/Dairen/Tsingtao/
    # Swatow/Chefoo, Hanseong/Pusan/Inchon/Taegu/
    # Kwangju/Taejon, Mogadiscio, old Indian spellings)
    # and food transliteration spellings of the same
    # word. Bathurst (a rival Australian city), Bharat/
    # Hindustan/Kashi/Prayag/Rajputana (alternate names
    # and a region, not spellings) and Tshwane/Pretoria
    # (municipality/city) stay out.
    ("roma", "rome"), ("oporto", "porto"), ("saragossa", "zaragoza"),
    ("majorca", "mallorca"), ("minorca", "menorca"), ("eivissa", "ibiza"),
    ("nizza", "nice"), ("berne", "bern"), ("lucerne", "luzern"),
    ("munchen", "munich"), ("koln", "cologne"), ("nurnberg", "nuremberg"),
    ("hannover", "hanover"), ("braunschweig", "brunswick"),
    ("kobenhavn", "copenhagen"), ("goteborg", "gothenburg"),
    ("trondhjem", "trondheim"), ("tammerfors", "tampere"),
    ("kovno", "kaunas"), ("memel", "klaipeda"), ("posen", "poznan"),
    ("stettin", "szczecin"), ("brunn", "brno"), ("klausenburg", "cluj"),
    ("temesvar", "timisoara"), ("jassy", "iasi"), ("uskub", "skopje"),
    ("philippopolis", "plovdiv"), ("salonika", "thessaloniki"),
    ("trebizond", "trabzon"), ("adalia", "antalya"), ("brussa", "bursa"),
    ("iconium", "konya"), ("dnipropetrovsk", "dnipro"),
    ("elisabethville", "lubumbashi"), ("stanleyville", "kisangani"),
    ("gaberones", "gaborone"), ("singapura", "singapore"),
    ("soerabaja", "surabaya"), ("bandoeng", "bandung"),
    ("samarang", "semarang"), ("djokjakarta", "yogyakarta"),
    ("hankow", "wuhan"), ("dairen", "dalian"), ("tsingtao", "qingdao"),
    ("swatow", "shantou"), ("chefoo", "yantai"), ("hanseong", "seoul"),
    ("pusan", "busan"), ("inchon", "incheon"), ("taegu", "daegu"),
    ("kwangju", "gwangju"), ("taejon", "daejeon"), ("jodhpore", "jodhpur"),
    ("puttiala", "patiala"), ("bhatinda", "bathinda"),
    ("hushiarpur", "hoshiarpur"), ("rohtuck", "rohtak"),
    ("kurnal", "karnal"), ("mooradabad", "moradabad"),
    ("seharunpore", "saharanpur"), ("furruckabad", "farrukhabad"),
    ("seetapore", "sitapur"), ("oonao", "unnao"), ("joanpore", "jaunpur"),
    ("mozuffarpore", "muzaffarpur"), ("haora", "howrah"),
    ("moorshedabad", "murshidabad"), ("julpigoree", "jalpaiguri"),
    ("dorjiling", "darjeeling"), ("kurrugpore", "kharagpur"),
    ("brahmapur", "berhampur"), ("bolangir", "balangir"),
    ("jajapore", "jajpur"), ("nagpore", "nagpur"),
    ("umravati", "amravati"), ("kolhapore", "kolhapur"),
    ("sattara", "satara"), ("julgaon", "jalgaon"),
    ("rutnagherry", "ratnagiri"), ("chittledroog", "chitradurga"),
    ("raichore", "raichur"), ("carwar", "karwar"),
    ("anantapoor", "anantapur"), ("nawanagar", "jamnagar"),
    ("mogadiscio", "mogadishu"), ("suji", "sooji"), ("mung", "moong"),
    ("channa", "chana"), ("rajmah", "rajma"), ("tanduri", "tandoori"),
    ("jhunka", "zhunka"), ("chenna", "chhena"), ("hummous", "hummus"),
    ("tahina", "tahini"), ("szechwan", "schezwan"), ("khakhra", "khakra"),
    ("muthiya", "muthia"), ("undhiyo", "undhiyu"), ("qahwa", "kahwa"),
    ("shirmal", "sheermal"), ("vindalu", "vindaloo"),
    ("shakuti", "xacuti"), ("bibik", "bebinca"), ("khichuri", "khichdi"),
    ("sheekh", "seekh"), ("shammi", "shami"), ("phirni", "firni"),
    ("bundi", "boondi"), ("chiwda", "chivda"), ("gathia", "gathiya"),
    ("bhujiya", "bhujia"), ("namkin", "namkeen"),
    ("thalipith", "thalipeeth"), ("sarso", "sarson"), ("bajri", "bajra"),
    ("jowari", "jowar"), ("satoo", "sattu"), ("makana", "makhana"),
    ("thekuwa", "thekua"), ("balushai", "balushahi"),
    # P49-DOCS-EXTRACT: the renamed-place list continued
    # (European endonym/old names, Adrianople/Halab/Dimashq/
    # Esfahan/Tabreez, Jellalabad/Peshawur/Karachee/Mooltan,
    # Silhet/Pokhra, Moulmein/Bassein/Akyab, Tourane/
    # Viangchan, Pinang/Melaka/Ujungpandang, old China/Taiwan/
    # Korea spellings, Central Asian and Caucasus renames,
    # Ukrainian/Russian renames, African old names, Cuzco/
    # Costermansville/Luluabourg, old Indian spellings) and
    # food transliteration spellings of the same word.
    # Salisbury/gent/peta/bathurst/tamale (rival readings)
    # and multi-word/historical names stay out (P41-P46).
    ("strasbourg", "strassburg"), ("mainz", "mayence"),
    ("leuven", "louvain"), ("tournai", "doornik"),
    ("luxembourg", "luxemburg"), ("padua", "padova"),
    ("mantua", "mantova"), ("syracuse", "siracusa"),
    ("dubrovnik", "ragusa"), ("zadar", "zara"), ("rijeka", "fiume"),
    ("pula", "pola"), ("trieste", "trst"), ("celje", "cilli"),
    ("kosice", "kaschau"), ("debrecen", "debreczin"),
    ("brasov", "kronstadt"), ("sibiu", "hermannstadt"),
    ("oradea", "nagyvarad"), ("sofia", "sofija"), ("ruse", "rustchuk"),
    ("vidin", "widdin"), ("bitola", "monastir"), ("durres", "durazzo"),
    ("shkoder", "scutari"), ("corfu", "kerkyra"), ("rhodes", "rodos"),
    ("crete", "kriti"), ("patras", "patra"), ("chania", "hania"),
    ("heraklion", "iraklio"), ("nicosia", "lefkosia"),
    ("edirne", "adrianople"), ("erzurum", "erzerum"),
    ("gaziantep", "antep"), ("aleppo", "halab"), ("damascus", "dimashq"),
    ("basra", "basrah"), ("erbil", "arbil"), ("karbala", "kerbala"),
    ("isfahan", "esfahan"), ("tabriz", "tabreez"), ("mashhad", "meshed"),
    ("qom", "ghom"), ("ahvaz", "ahwaz"), ("jalalabad", "jellalabad"),
    ("peshawar", "peshawur"), ("karachi", "karachee"),
    ("multan", "mooltan"), ("sialkot", "sealkote"), ("sylhet", "silhet"),
    ("pokhara", "pokhra"), ("mawlamyine", "moulmein"),
    ("pathein", "bassein"), ("sittwe", "akyab"), ("ayutthaya", "ayuthaya"),
    ("danang", "tourane"), ("vientiane", "viangchan"),
    ("penang", "pinang"), ("malacca", "melaka"),
    ("makassar", "ujungpandang"), ("harbin", "kharbin"),
    ("urumqi", "urumchi"), ("chengdu", "chengtu"), ("xian", "sian"),
    ("luoyang", "loyang"), ("jinan", "tsinan"), ("hangzhou", "hangchow"),
    ("suzhou", "soochow"), ("ningbo", "ningpo"), ("wenzhou", "wenchow"),
    ("hefei", "hofei"), ("zhengzhou", "chengchow"), ("taipei", "taihoku"),
    ("kaohsiung", "takao"), ("taichung", "taichu"), ("jeonju", "chonju"),
    ("ulaanbaatar", "ulanbator"), ("astana", "nursultan"),
    ("shymkent", "chimkent"), ("aktobe", "aktyubinsk"),
    ("taraz", "zhambyl"), ("semey", "semipalatinsk"), ("atyrau", "guryev"),
    ("kostanay", "kustanay"), ("tashkent", "tashkend"),
    ("samarkand", "samarqand"), ("bukhara", "bokhara"),
    ("andijan", "andizhan"), ("fergana", "ferghana"),
    ("khujand", "leninabad"), ("asgabat", "ashkhabad"),
    ("turkmenabat", "charjou"), ("baku", "baki"), ("ganja", "gandzha"),
    ("sumqayit", "sumgait"), ("batumi", "batum"), ("gyumri", "leninakan"),
    ("vanadzor", "kirovakan"), ("gomel", "homyel"),
    ("vitebsk", "vitsyebsk"), ("grodno", "hrodna"),
    ("mogilev", "mahilyow"), ("zaporizhzhia", "zaporozhye"),
    ("mykolaiv", "nikolayev"), ("chernihiv", "chernigov"),
    ("cherkasy", "cherkassy"), ("zhytomyr", "zhitomir"),
    ("rivne", "rovno"), ("ternopil", "ternopol"), ("uzhhorod", "uzhgorod"),
    ("kropyvnytskyi", "kirovograd"), ("khmelnytskyi", "khmelnitsky"),
    ("vinnytsia", "vinnitsa"), ("novosibirsk", "novonikolaevsk"),
    ("yekaterinburg", "sverdlovsk"), ("samara", "kuibyshev"),
    ("perm", "molotov"), ("izhevsk", "ustinov"), ("ulyanovsk", "simbirsk"),
    ("makhachkala", "petrovsk"), ("orenburg", "chkalov"),
    ("novokuznetsk", "stalinsk"), ("kirov", "vyatka"), ("tver", "kalinin"),
    ("arkhangelsk", "archangel"), ("orel", "oryol"),
    ("vladikavkaz", "ordzhonikidze"), ("grozny", "groznyy"),
    ("aswan", "assuan"), ("ismailia", "ismailiya"),
    ("mansoura", "mansura"), ("khartoum", "khartum"),
    ("hargeisa", "hargeysa"), ("kismayo", "kismaayo"),
    ("livingstone", "maramba"), ("mutare", "umtali"), ("gweru", "gwelo"),
    ("kwekwe", "quekwe"), ("toamasina", "tamatave"),
    ("mahajanga", "majunga"), ("luanda", "loanda"),
    ("windhoek", "windhuk"), ("kumasi", "coomassie"),
    ("timbuktu", "tombouctou"), ("ndjamena", "fortlamy"),
    ("algiers", "alger"), ("oran", "wahran"), ("constantine", "qacentina"),
    ("sousse", "susa"), ("kairouan", "qayrawan"), ("bizerte", "bizerta"),
    ("tripoli", "tarabulus"), ("benghazi", "bengasi"),
    ("misrata", "misurata"), ("tobruk", "tobruch"),
    ("marrakech", "marrakesh"), ("fes", "fez"), ("tangier", "tanja"),
    ("meknes", "meknas"), ("tetouan", "tetuan"), ("laayoune", "elaiun"),
    ("cusco", "cuzco"), ("bukavu", "costermansville"),
    ("kananga", "luluabourg"), ("rishikesh", "hrishikesh"),
    ("fatehpur", "futtehpore"), ("mainpuri", "mynpooree"),
    ("hathras", "hatras"), ("ghaziabad", "gaziabad"),
    ("sultanpur", "sooltanpore"), ("pratapgarh", "partabgarh"),
    ("raebareli", "raibareli"), ("balrampur", "bulrampore"),
    ("basti", "bustee"), ("deoria", "deorea"), ("azamgarh", "azimgarh"),
    ("ghazipur", "gazeepore"), ("mirzapur", "mirzapoor"),
    ("kaushambi", "kosambi"), ("pesarattu", "pesarat"),
    ("chakkuli", "chukkuli"), ("masur", "masoor"), ("chawli", "chowli"),
    ("lobia", "lobiya"), ("val", "vaal"), ("harbhara", "hurbhara"),
    ("vatana", "vutana"), ("shrikhand", "shreekhand"),
    ("basundi", "basundee"), ("kulfi", "kulfee"), ("kalakand", "kalakund"),
    ("mathri", "mathree"), ("farsan", "farsun"), ("khaman", "khumun"),
    ("chikki", "chikkee"), ("revdi", "revdee"), ("patisha", "patisa"),
    ("karanji", "karanjee"), ("ragi", "ragee"), ("nachni", "nuchnee"),
    ("kangni", "kungnee"), ("rajgira", "rajgeera"),
    ("singhara", "singhura"), ("sabudana", "saboodana"),
    ("chura", "choora"), ("bhakri", "bhakree"), ("bhatura", "bhatoora"),
    ("dabeli", "dabelee"), ("yomari", "yomaree"),
    ("chatamari", "chatamaree"), ("kwati", "kwatee"),
    ("sukuti", "sukutee"), ("haleem", "halim"), ("kaleji", "kalejee"),
    ("boti", "botee"), ("kalmi", "kulmee"), ("tangdi", "tungdee"),
    ("reshmi", "reshmee"), ("hariyali", "hariyalee"),
    ("afghani", "afghanee"), ("kolambi", "kolambee"),
    ("machli", "machlee"), ("singhi", "singhee"), ("puti", "putee"),
    ("kachki", "kachkee"), ("akuri", "akoori"), ("malido", "maleedo"),
    ("sadya", "sadhya"), ("pachadi", "pachchadi"), ("kichadi", "khichadi"),
    ("pulissery", "pulisseree"), ("rasam", "rasum"),
    ("payasam", "payusum"), ("ghugni", "ghugnee"), ("makuni", "makunee"),
    ("farali", "faralee"), ("khichu", "khichoo"), ("modak", "modaka"),
    ("satori", "satoree"), ("khaproli", "khaprolee"),
    ("amboli", "ambolee"), ("obbattu", "obattu"),
    ("pootharekulu", "putharekulu"), ("ariselu", "arisa"),
    ("sunnundalu", "sunnunda"), ("bobbatlu", "bobattu"),
    ("bakshalu", "baksham"), ("seeyam", "suyyam"), ("pongal", "pongala"),
    ("sakkarai", "sakkara"), ("bajji", "bajjee"), ("omapodi", "omapodee"),
    ("toor", "tur"), ("paneer", "panir"), ("soanpapdi", "sonpapdi"),
    ("chakli", "chuklee"),
    ("ok", "okay"), ("viz", "namely"),
    ("hrs", "hour"), ("yrs", "year"), ("mos", "month"),
    ("mins", "minute"), ("secs", "second"), ("g", "gram"),
    ("favourite", "favorite"), ("enrolment", "enrollment"),
    ("fulfilment", "fulfillment"), ("whisky", "whiskey"),
    ("l", "litre"), ("l", "liter"), ("annual", "yearly"),
    ("sceptical", "skeptical"), ("scepticism", "skepticism"),
    ("km", "kilometer"), ("km", "kilometre"),
    ("cm", "centimeter"), ("cm", "centimetre"),
    ("mm", "millimeter"), ("mm", "millimetre"),
    ("kg", "kilogram"), ("mg", "milligram"),
    ("ml", "milliliter"), ("ml", "millilitre"),
    ("gb", "gigabyte"), ("mb", "megabyte"), ("tb", "terabyte"),
    ("kb", "kilobyte"), ("hz", "hertz"), ("khz", "kilohertz"),
    ("mhz", "megahertz"), ("ghz", "gigahertz"),
    ("kw", "kilowatt"), ("mw", "megawatt"),
    ("cal", "calorie"), ("kcal", "kilocalorie"),
    ("sec", "second"), ("min", "minute"), ("hr", "hour"),
    ("yr", "year"), ("wk", "week"), ("oz", "ounce"),
    ("lb", "pound"), ("ft", "foot"),
    ("vs", "versus"), ("approx", "approximately"),
    ("dept", "department"), ("univ", "university"),
    ("govt", "government"), ("assn", "association"),
    ("prof", "professor"), ("dr", "doctor"), ("mr", "mister"),
    ("ave", "avenue"), ("blvd", "boulevard"), ("fig", "figure"),
    ("vol", "volume"), ("sr", "senior"), ("jr", "junior"),
    ("bros", "brothers"), ("inc", "incorporated"),
    ("ltd", "limited"), ("corp", "corporation"),
    ("co", "company"), ("mt", "mount"), ("mt", "mountain"),
    ("info", "information"), ("photo", "photograph"),
    ("bike", "bicycle"), ("phone", "telephone"),
    ("tv", "television"), ("fridge", "refrigerator"),
    ("lab", "laboratory"), ("exam", "examination"),
    ("math", "mathematics"), ("maths", "mathematics"),
    ("ad", "advertisement"), ("advert", "advertisement"),
    ("flu", "influenza"), ("cant", "cannot"),
    # British/American pairs no rule spells.
    ("grey", "gray"), ("cheque", "check"),
    ("programme", "program"), ("licence", "license"),
    ("practise", "practice"), ("defence", "defense"),
    ("offence", "offense"), ("pretence", "pretense"),
    ("kerb", "curb"), ("tyre", "tire"), ("pyjamas", "pajamas"),
    ("pyjama", "pajama"), ("aluminium", "aluminum"),
    ("sulphur", "sulfur"), ("sulphate", "sulfate"),
    ("mould", "mold"), ("plough", "plow"), ("storey", "story"),
    ("draught", "draft"), ("sceptic", "skeptic"),
    ("cosy", "cozy"), ("doughnut", "donut"),
    ("moustache", "mustache"), ("fulfil", "fulfill"),
    ("enrol", "enroll"), ("instalment", "installment"),
    ("skilful", "skillful"), ("wilful", "willful"),
    ("ageing", "aging"), ("likeable", "likable"),
    ("sizeable", "sizable"), ("judgement", "judgment"),
    ("acknowledgement", "acknowledgment"),
    ("anaemia", "anemia"), ("anaemic", "anemic"),
    ("oestrogen", "estrogen"), ("foetus", "fetus"),
    ("foetal", "fetal"), ("diarrhoea", "diarrhea"),
    ("haemoglobin", "hemoglobin"), ("leukaemia", "leukemia"),
    ("encyclopaedia", "encyclopedia"),
    ("mediaeval", "medieval"), ("aetiology", "etiology"),
    ("oedema", "edema"), ("oesophagus", "esophagus"),
    ("coeliac", "celiac"), ("paediatric", "pediatric"),
    ("gynaecology", "gynecology"),
    ("orthopaedic", "orthopedic"), ("aeroplane", "airplane"),
    ("aerofoil", "airfoil"), ("amoeba", "ameba"),
    ("faeces", "feces"), ("manoeuvre", "maneuver"),
    ("leucocyte", "leukocyte"),
    # P50-EXTRACT: renamed places continued (endonym/
    # old-name and old Indian spellings) and food/
    # ingredient transliterations are the same place/
    # dish written as the user knows it. Synonyms
    # (khoya/mawa, curd/dahi, pickle/achaar) and rival
    # readings (pali the language, mandi the market,
    # salvador/bahia the state) stay out.
    ("kaunas", "kowno"), ("tartu", "dorpat"), ("turku", "abo"),
    ("thessaloniki", "salonica"), ("bursa", "brusa"),
    ("beirut", "beyrouth"), ("alexandria", "iskandariya"),
    ("seoul", "keijo"), ("pyongyang", "heijo"),
    ("incheon", "chemulpo"), ("lanzhou", "lanchow"),
    ("kunming", "yunnanfu"), ("visakhapatnam", "vizagapatam"),
    ("machilipatnam", "masulipatam"), ("ouagadougou", "wagadugu"),
    ("lviv", "lemberg"), ("chernivtsi", "czernowitz"),
    ("uzhhorod", "ungvar"), ("mukachevo", "munkacs"),
    ("mykolaiv", "nikolaev"), ("ashgabat", "ashkhabad"),
    ("almaty", "almaata"), ("nuh", "mewat"),
    ("chikkamagaluru", "chikmagalur"), ("vadakara", "badagara"),
    ("kanchipuram", "conjeeveram"), ("mamallapuram", "mahabalipuram"),
    ("rameshwaram", "rameswaram"), ("mahabubnagar", "mahbubnagar"),
    ("amravati", "amraoti"), ("chandrapur", "chanda"),
    ("aligarh", "koil"), ("vrindavan", "brindaban"),
    ("etawah", "itwa"), ("shahjahanpur", "shahjehanpur"),
    ("saharanpur", "seharunpoor"), ("budaun", "badaon"),
    ("pilibhit", "pilleebheet"), ("hardoi", "hurdoi"),
    ("barabanki", "barabunkee"), ("bahraich", "byraich"),
    ("gonda", "gondah"), ("ballia", "bullia"), ("jaunpur", "jounpore"),
    ("muzaffarpur", "mozufferpore"), ("purnia", "purneah"),
    ("chhapra", "chupra"), ("bettiah", "betteeah"),
    ("motihari", "moteeharee"), ("siwan", "sewan"),
    ("ranchi", "ranchee"), ("hazaribagh", "hazareebaugh"),
    ("giridih", "girideeh"), ("deoghar", "baidyanath"),
    ("dumka", "doomka"), ("chaibasa", "chyebassa"),
    ("daltonganj", "medininagar"), ("chatra", "chuttra"),
    ("godda", "goddah"), ("sahibganj", "sahebganj"),
    ("pakur", "pakour"), ("gumla", "goumla"), ("khunti", "khoontee"),
    ("cuttack", "katak"), ("bhubaneswar", "bhubaneshwar"),
    ("bhadrak", "bhudruck"), ("khordha", "khurda"),
    ("phulbani", "kandhamal"), ("boudh", "baudh"),
    ("sonepur", "subarnapur"), ("nabarangpur", "nowrangpur"),
    ("paralakhemundi", "parlakimedi"), ("jorhat", "jorehaut"),
    ("tezpur", "tezpore"), ("dhubri", "dhoobree"),
    ("goalpara", "gowalpara"), ("barpeta", "burpettah"),
    ("mangaldai", "munguldai"), ("karimganj", "sribhumi"),
    ("golaghat", "golaghaut"), ("tinsukia", "tinsookia"),
    ("lunglei", "lungleh"), ("udaipur", "oodeypore"),
    ("bikaner", "bickaneer"), ("sikar", "seekur"),
    ("jhunjhunu", "jhunjhnoo"), ("churu", "chooroo"),
    ("nagaur", "nagore"), ("barmer", "barmere"),
    ("bhilwara", "bheelwara"), ("chittorgarh", "chittore"),
    ("dungarpur", "doongurpore"), ("banswara", "banswarra"),
    ("bundi", "boondee"), ("dausa", "doosa"), ("karauli", "kerowlee"),
    ("dholpur", "dholpore"), ("surat", "soorat"),
    ("rajkot", "rajkote"), ("junagadh", "joonaghur"),
    ("nadiad", "nuddead"), ("valsad", "bulsar"),
    ("navsari", "nowsaree"), ("porbandar", "porbunder"),
    ("morbi", "morvee"), ("surendranagar", "wadhwan"),
    ("mehsana", "mahesana"), ("palanpur", "pahlunpore"),
    ("bhuj", "bhooj"), ("veraval", "verawul"), ("dahod", "dohad"),
    ("idar", "eedur"), ("radhanpur", "radhunpore"),
    ("amreli", "umrellee"), ("faridabad", "furreedabad"),
    ("panipat", "paneeput"), ("karnal", "kurnaul"),
    ("bhiwani", "bhewanee"), ("jind", "jeend"), ("kaithal", "kythal"),
    ("rewari", "rewaree"), ("palwal", "pulwul"),
    ("ludhiana", "loodhiana"), ("amritsar", "umritsur"),
    ("hoshiarpur", "hooshiarpore"), ("pathankot", "puthankote"),
    ("moga", "mogah"), ("abohar", "abohur"), ("khanna", "khunnah"),
    ("phagwara", "phugwara"), ("muktsar", "mooktsur"),
    ("barnala", "burnala"), ("rajpura", "rajpoora"),
    ("kapurthala", "kuppoorthulla"), ("sangrur", "sungroor"),
    ("firozpur", "ferozepore"), ("faridkot", "fureedkote"),
    ("gurdaspur", "goordaspore"), ("rupnagar", "ropar"),
    ("dharamshala", "dharmsala"), ("kullu", "koolloo"),
    ("manali", "munalee"), ("bilaspur", "bilaspore"),
    ("chamba", "chumba"), ("palampur", "pulampore"),
    ("nahan", "nahun"), ("baddi", "buddee"), ("nalagarh", "nulaghur"),
    ("kasauli", "kussowlee"), ("haridwar", "hurdwar"),
    ("haldwani", "huldwanee"), ("kashipur", "kasheepore"),
    ("rudrapur", "roodurpore"), ("kotdwar", "kotdwara"),
    ("pithoragarh", "pithoragurh"), ("almora", "ulmore"),
    ("ranikhet", "raneekhet"), ("mussoorie", "mussooree"),
    ("pauri", "powree"), ("chamoli", "chumolee"),
    ("uttarkashi", "ooturkashi"), ("tehri", "tehree"),
    ("bageshwar", "bageshur"), ("champawat", "chumpawut"),
    ("rudraprayag", "roodurprayag"), ("joshimath", "jyotirmath"),
    ("badrinath", "budrinath"), ("gangotri", "gungotree"),
    ("yamunotri", "jamnotri"), ("srinagar", "serinagur"),
    ("jammu", "jummoo"), ("baramulla", "baramula"),
    ("sopore", "sopoor"), ("udhampur", "oodumpore"),
    ("kathua", "kuthua"), ("rajouri", "rajouree"),
    ("gangtok", "gantok"), ("namchi", "namchee"),
    ("gyalshing", "geyzing"), ("agartala", "agartallah"),
    ("kailashahar", "kailasahar"), ("kyoto", "kioto"),
    ("osaka", "oosaka"), ("kobe", "koobe"), ("fukuoka", "hukuoka"),
    ("hiroshima", "hirosima"), ("manila", "maynila"), ("cebu", "sebu"),
    ("davao", "dabaw"), ("bacolod", "bakolod"), ("cagayan", "kagayan"),
    ("zamboanga", "samboanga"), ("baguio", "bagyo"),
    ("vigan", "bigan"), ("laoag", "lawag"),
    ("tuguegarao", "tugegarao"), ("legazpi", "legaspi"),
    ("tacloban", "takloban"), ("cotabato", "kutabato"),
    ("bangkok", "krungthep"), ("kotakinabalu", "jesselton"),
    ("jayapura", "hollandia"), ("ambon", "amboina"),
    ("cirebon", "cheribon"), ("sukabumi", "soekaboemi"),
    ("bogor", "buitenzorg"), ("surakarta", "solo"),
    ("madiun", "madioen"), ("mojokerto", "modjokerto"),
    ("pasuruan", "pasoeroean"), ("banyuwangi", "banjoewangi"),
    ("jember", "djember"), ("purwokerto", "poerwokerto"),
    ("cilacap", "tjilatjap"), ("kudus", "koedoes"),
    ("jepara", "djapara"), ("bojonegoro", "bodjonegoro"),
    ("gresik", "grissee"), ("sidoarjo", "sidoardjo"),
    ("sumenep", "soemenep"), ("uttapam", "uthappam"),
    ("kozhukattai", "kolukattai"), ("sundal", "soondal"),
    ("jalebi", "jalebee"), ("chamcham", "chumchum"),
    ("pantua", "pantuya"), ("langcha", "lyangcha"),
    ("khaja", "khajja"), ("anarsa", "anarasa"),
    ("shankarapali", "shankarpali"), ("thepla", "thepala"),
    ("dhokla", "dhokala"), ("handvo", "handwa"), ("patra", "pathra"),
    ("chole", "chhola"), ("erissery", "erisery"),
    ("poriyal", "porial"), ("lassi", "lasi"), ("kokum", "kokam"),
    ("aamras", "amras"), ("balushahi", "badusha"),
    ("ghewar", "ghevar"), ("pheni", "feeni"),
    ("bisibelebath", "bisibelabath"), ("puliyogare", "puliyodharai"),
    ("sevai", "sevvai"), ("venpongal", "venpongala"),
    ("kesari", "kesaree"), ("kuska", "kushka"),
    ("chettinad", "chettinadu"), ("malpua", "malpoa"),
    ("thekua", "thekwa"), ("litti", "littee"), ("kaju", "kaaju"),
    ("badam", "badaam"), ("pista", "pistah"), ("akhrot", "akhroat"),
    ("kishmish", "kishmis"), ("khajoor", "khajur"),
    ("anjeer", "anjir"), ("nariyal", "nariyel"), ("imli", "imlee"),
    ("hing", "heeng"), ("haldi", "huldi"), ("mirchi", "mirchee"),
    ("adrak", "adraq"), ("lehsun", "lahsun"), ("tamatar", "tamaatar"),
    ("aloo", "aalu"), ("bhindi", "bhindee"), ("baingan", "baigan"),
    ("karela", "kareela"), ("lauki", "louki"), ("tori", "toree"),
    ("parwal", "parval"), ("kaddu", "kaddoo"), ("matar", "muttar"),
    ("palak", "paalak"), ("methi", "methee"), ("bathua", "bathuwa"),
    ("chaulai", "chaulaee"), ("kulfa", "kulfaa"), ("arbi", "arbee"),
    ("jimikand", "zimikand"), ("suran", "sooran"),
    ("shakarkand", "shakarkandi"), ("magaz", "magaj"),
    ("alsi", "alsee"), ("ajwain", "ajwaiin"), ("saunf", "sauf"),
    ("elaichi", "ilaichi"), ("laung", "lavang"),
    ("dalchini", "dalcheenee"), ("tejpatta", "tejpat"),
    ("jaiphal", "jaifal"), ("javitri", "jaavitri"),
    ("kesar", "keshar"), ("gulab", "gulaab"), ("kewra", "kevda"),
    ("mishri", "misri"), ("bura", "boora"), ("gur", "gud"),
    ("khandsari", "khandsaree"), ("batasha", "batasa"),
    ("revdi", "rewri"), ("gajak", "gachak"), ("tilkut", "tilkuta"),
    ("imarti", "amitti"), ("rabri", "rabdee"), ("malai", "malaee"),
    ("chenna", "chhana"), ("gulabjamun", "gulabjaman"),
    ("kalajamun", "kalajaman"), ("rasmalai", "rasmalaee"),
    # P51-EXTRACT-RAG: renamed places continued (old
    # Indian spellings and endonym/old names) and food/
    # ingredient transliterations are the same place/
    # dish written as the user knows it. Synonyms and
    # rival readings (indur the old name of Nizamabad,
    # beer the drink, sail/bel/gail/cwc above) stay out.
    ("sanchi", "sanchee"), ("orchha", "oorchha"), ("ujjain", "oojein"),
    ("betul", "baitool"), ("seoni", "seonee"), ("mandla", "mundlah"),
    ("panna", "punnah"), ("satna", "sutna"), ("rewa", "rewah"),
    ("sidhi", "seedhee"), ("raipur", "rypoor"), ("durg", "doorg"),
    ("jagdalpur", "jugdalpore"), ("dantewada", "dantewara"),
    ("sangli", "sanglee"), ("ratnagiri", "rutnagiri"), ("thane", "tanna"),
    ("nanded", "nandair"), ("latur", "latoor"), ("parbhani", "parbhanee"),
    ("jalna", "jalnah"), ("wardha", "wurdha"), ("bhandara", "bhundara"),
    ("chitradurga", "chitaldroog"), ("kolar", "colar"),
    ("raichur", "raichoor"), ("bidar", "beeder"), ("gadag", "gudduk"),
    ("kasaragod", "cassergode"), ("kanyakumari", "comorin"),
    ("vijayawada", "bezawada"), ("guntur", "guntoor"), ("eluru", "ellore"),
    ("karimnagar", "karimnugur"), ("durgapur", "doorgapore"),
    ("asansol", "asansole"), ("kharagpur", "khurrugpore"),
    ("krishnanagar", "kishnagar"), ("bankura", "bancoora"),
    ("purulia", "purolia"), ("coochbehar", "kochbihar"),
    ("dibrugarh", "deebroogurh"), ("khulna", "khoolna"),
    ("karachi", "kurrachee"), ("faisalabad", "lyallpur"),
    ("rawalpindi", "rawalpindee"), ("isfahan", "ispahan"),
    ("tabriz", "tauris"), ("kerman", "kirman"), ("basra", "bussora"),
    ("kirkuk", "kerkuk"), ("kayseri", "caesarea"), ("giza", "gizeh"),
    ("luxor", "luksor"), ("hochiminh", "saigon"), ("ayutthaya", "ayudhya"),
    ("dnipro", "dnepropetrovsk"), ("oslo", "christianiya"),
    ("cardiff", "caerdydd"), ("sansebastian", "donostia"),
    ("heraklion", "iraklion"), ("ostrava", "ostrau"), ("kosice", "kassa"),
    ("constanta", "constanza"), ("sofia", "sofiya"),
    ("novisad", "neusatz"), ("nis", "nish"), ("skopje", "skoplje"),
    ("maribor", "marburg"), ("tirana", "tirane"),
    ("pristina", "prishtina"), ("mombasa", "mombassa"),
    ("bujumbura", "usumbura"), ("maputo", "lourencomarques"),
    ("tangier", "tanger"), ("manaus", "manaos"),
    ("christchurch", "otautahi"), ("dunedin", "otepoti"),
    ("hamilton", "kirikiriroa"), ("shivpuri", "seepree"),
    ("guna", "goona"), ("datia", "duteea"), ("tikamgarh", "teekumgurh"),
    ("chhatarpur", "chutterpore"), ("chhindwara", "chindwara"),
    ("narsinghpur", "nursingpore"), ("harda", "hurdah"),
    ("khandwa", "kundwa"), ("barwani", "burwanee"), ("jhabua", "jhabooa"),
    ("mandsaur", "mundisore"), ("shajapur", "shujapore"),
    ("rajgarh", "rajgurh"), ("raisen", "ryseen"), ("umaria", "oomaria"),
    ("gadchiroli", "gurchirolee"), ("hingoli", "hingolee"),
    ("palghar", "palghur"), ("dhule", "dhoolia"), ("buldhana", "booldana"),
    ("yavatmal", "eotmal"), ("ahmedabad", "ahmadabad"), ("anand", "anund"),
    ("vapi", "wapee"), ("kheda", "kaira"), ("patan", "puttun"),
    ("alwar", "ulwur"), ("kishangarh", "kishengurh"), ("beawar", "byawur"),
    ("sirohi", "serohi"), ("pratapgarh", "pratapgurh"),
    ("jhalawar", "jhalawur"), ("sawaimadhopur", "madhopore"),
    ("hanumangarh", "hanumangurh"), ("sriganganagar", "ganganagar"),
    ("chhotaudaipur", "chotaudepur"), ("khichuri", "khichudi"),
    ("chapati", "chapathi"), ("kulcha", "kulchaa"),
    ("paniyaram", "paniyaaram"), ("adai", "aadai"), ("upma", "upama"),
    ("poha", "pohaa"), ("khandvi", "khandavi"), ("chakli", "chakali"),
    ("murukku", "muruku"), ("kachori", "kachodi"), ("laddu", "ladoo"),
    ("karanji", "karaji"), ("ghee", "ghi"), ("nimbu", "neembu"),
    ("santra", "santara"), ("mausambi", "mosambi"), ("ananas", "annanas"),
    ("papita", "papeeta"), ("tarbooz", "tarbuj"),
    ("kharbooja", "kharbuja"), ("kela", "kelaa"),
    ("nashpati", "nashpatee"), ("amrood", "amrud"), ("chikoo", "chiku"),
    ("anar", "anaar"), ("jamun", "jamoon"), ("kathal", "katahal"),
    ("kundru", "kundroo"), ("bajra", "bajraa"), ("makki", "makkee"),
    ("gehu", "gehoon"), ("kalonji", "kalonjee"), ("pudina", "pudeena"),
    ("murgi", "murgee"), ("machli", "machhli"), ("jhinga", "jheenga"),
    ("kekda", "kekdaa"), ("anda", "andaa"), ("paya", "paaya"),
    ("payasam", "payasama"), ("modak", "modakam"), ("pithe", "pitha"),
    ("roti", "rotti"), ("thoran", "thorana"), ("olan", "olana"),
    ("pachadi", "pachadee"), ("puttu", "puttoo"),
    ("pesarattu", "pesaratto"), ("fafda", "fafdaa"),
    ("thattai", "thattaee"), ("samosa", "samosaa"),
    ("kalakand", "kalakanda"), ("amrakhand", "amrakhanda"),
    ("patishapta", "patisapta"), ("shimlamirch", "shimlamirchi"),
    ("dalia", "daliya"), ("atta", "aata"), ("chira", "chiraa"),
    ("muri", "moori"), ("chaach", "chhachh"), ("til", "tila"),
]
_ALIASES: dict[str, set[str]] = {}
for _a, _b in _ALIAS_PAIRS:
    _ALIASES.setdefault(_a, set()).add(_b)
    _ALIASES.setdefault(_b, set()).add(_a)

# Productive British/American rules. Reverse directions that
# would invent collisions (actor -> actour, doctor, motor)
# are restricted to the stems that really vary.
_OR_OUR_STEMS = frozenset(
    "color favor behavior neighbor harbor labor honor rumor "  # noqa: SIM905 — a word list reads as words
    "tumor vapor flavor endeavor humor armor parlor savior "
    "glamour vigor rigor odor fervor splendor candor rancor "
    "clamor ardor".split())
_ER_RE_STEMS = frozenset(
    "center theater fiber liter meter kilometer centimeter "  # noqa: SIM905 — a word list reads as words
    "millimeter somber luster caliber specter saber titer "
    "miter niter scepter".split())
_OG_OGUE_STEMS = frozenset(
    "catalog dialog analog prolog epilog travelog".split())  # noqa: SIM905 — a word list reads as words
_DOUBLED_L_STEMS = (
    "travel", "cancel", "model", "label", "fuel", "enrol",
    "appal", "equal", "signal", "total", "panel", "channel",
    "counsel", "marvel", "quarrel",
)


def _british_variants(term: str) -> set[str]:  # noqa: PLR0912 — one branch per spelling rule
    """The other side of a British/American spelling."""
    if not term.isascii() or not term.isalpha():
        return set()
    out: set[str] = set()
    if len(term) >= 5 and term.endswith("our"):
        out.add(term[:-3] + "or")        # colour -> color
    if term in _OR_OUR_STEMS:
        out.add(term[:-2] + "our")       # color -> colour
    if len(term) >= 5 and term.endswith("re") \
            and term[-3] not in "aeiou":
        out.add(term[:-2] + "er")        # centre -> center
    if term in _ER_RE_STEMS:
        out.add(term[:-2] + "re")        # center -> centre
    for british, american in (
            ("isation", "ization"), ("isations", "izations"),
            ("ised", "ized"), ("ising", "izing"),
            ("ises", "izes"), ("iser", "izer"),
            ("isers", "izers"), ("ise", "ize"),
            ("yse", "yze"), ("ysed", "yzed"), ("ysing", "yzing")):
        if len(term) > len(british) + 1 and term.endswith(british):
            out.add(term[:-len(british)] + american)
        if len(term) > len(american) + 1 \
                and term.endswith(american):
            out.add(term[:-len(american)] + british)
    if len(term) >= 8 and term.endswith("ogue"):
        out.add(term[:-4] + "og")        # catalogue -> catalog
    if term in _OG_OGUE_STEMS:
        out.add(term + "ue")             # catalog -> catalogue
    for stem in _DOUBLED_L_STEMS:
        if term.startswith(stem + "l"):
            suffix = term[len(stem) + 1:]
            if suffix in ("ed", "ing", "er", "ers"):
                out.add(stem + suffix)   # travelled -> traveled
        elif term.startswith(stem):
            suffix = term[len(stem):]
            if suffix in ("ed", "ing", "er", "ers"):
                out.add(stem + "l" + suffix)
    return {v for v in out if len(v) >= 3 and v != term}


# Space compounds: one word spelled with a space or joined
# (website/web site — the P31 leftover). Adjacent tokens emit
# the joined form in tokenize; a sentence boundary never joins.
_SPACE_COMPOUNDS = {
    joined: tuple(joined.split("|"))
    for joined in (
        "web|site", "well|known", "data|base", "user|name",
        "smart|phone", "health|care", "child|care",
        "note|book", "text|book", "home|work", "week|end",
        "birth|day", "every|thing", "any|thing", "every|one",
        "some|one", "any|one", "every|body", "some|body",
        "any|body", "pass|word", "home|page", "web|page",
        "screen|shot", "key|board", "touch|screen",
        "full|name", "first|name", "last|name", "check|list",
        "work|flow", "time|line", "dead|line", "guide|line",
        "frame|work", "team|work", "life|style", "world|wide",
        "nation|wide", "country|side", "river|side",
        "mountain|side", "down|town", "up|stairs",
        "down|stairs", "in|doors", "out|doors", "every|day",
        "any|more", "mean|while", "other|wise", "how|ever",
        "what|ever", "when|ever", "where|ever", "who|ever",
        "more|over", "soft|ware", "hard|ware", "net|work",
        "lap|top", "desk|top", "back|ground", "fore|ground",
        "under|stand", "over|come", "out|come",
        "sun|rise", "sun|set", "moon|light", "day|light",
        "rain|fall", "snow|fall", "water|fall", "fire|wall",
        "pass|port", "air|port", "air|line", "rail|way",
        "high|way", "foot|ball", "base|ball", "basket|ball",
        "news|paper", "book|store", "class|room", "bed|room",
        "bath|room", "living|room", "dining|room",
        # P36-EXTRACT-RAG: family/everyday compounds and the
        # phrasal-verb spellings (set up/setup, log in/login).
        "grand|mother", "grand|father", "school|bag",
        "water|bottle", "air|conditioner", "set|up",
        "log|in", "sign|up", "check|in", "follow|up",
        "wi|fi",
        # P37-EXTRACT-RAG: compass, pincode and cannot
        # compounds (south west / southwest, pin code /
        # pincode, can not / cannot).
        "south|west", "north|east", "south|east",
        "north|west", "pin|code", "can|not",
        # P38-EXTRACT-RAG: everyday joined/spaced pairs
        # (online/on line, upto/up to, payslip/pay slip).
        "on|line", "take|away", "anti|virus",
        "micro|finance", "up|to", "pay|slip",
        "mark|sheet", "auto|rickshaw",
        # P39-EXTRACT-RAG: log out beside log in (P36).
        "log|out",
        # P40-EXTRACT-RAG: sign in beside sign up, off line
        # beside on line, and the everyday joined/spaced
        # pairs a searcher types either way.
        "sign|in", "back|up", "off|line", "cell|phone",
        "smart|watch", "hand|bag", "sun|glasses",
        "tooth|brush", "good|night", "good|morning",
        "thank|you", "new|year",
        # P41-EXTRACT-RAG: everyday joined/spaced pairs a
        # searcher types either way (backpack/back pack,
        # download/down load, checkout/check out).
        "back|pack", "down|load", "chat|bot", "check|out",
        "feed|back", "super|market", "earth|quake",
        "play|ground", "work|place", "market|place",
        # P42-EXTRACT-RAG: everyday joined/spaced pairs a
        # searcher types either way (upload/up load,
        # toothpaste/tooth paste, microwave/micro wave).
        "up|load", "hair|cut", "tooth|paste", "sun|screen",
        "lip|stick", "make|up", "hand|shake", "eye|brow",
        "fore|head", "dish|washer", "micro|wave",
        "book|shelf", "bed|sheet", "rain|coat",
        "volley|ball", "chess|board", "wall|paper",
        "wrist|watch",
        # P43-EXTRACT-RAG: everyday joined/spaced pairs a
        # searcher types either way (handwash/hand wash,
        # buttermilk/butter milk, xray/x ray).
        "hand|wash", "face|wash", "body|wash", "dish|wash",
        "head|phone", "dust|bin", "dumb|bell",
        "shuttle|cock", "suit|case", "band|aid",
        "sauce|pan", "butter|milk", "jal|jeera",
        "sugar|cane", "water|melon", "musk|melon",
        "pine|apple", "beet|root", "wheat|grass", "x|ray",
        # P44-EXTRACT-RAG: everyday joined/spaced pairs a
        # searcher types either way (earphone/ear phone,
        # powerbank/power bank, icecream/ice cream).
        "ear|phone", "ear|bud", "power|bank", "mouse|pad",
        "web|cam", "pen|drive", "memory|card", "sim|card",
        "debit|card", "credit|card", "gift|card",
        "boarding|pass", "id|card", "ration|card",
        "pressure|cooker", "washing|machine",
        "ceiling|fan", "table|fan", "exhaust|fan",
        "water|purifier", "ice|cream", "cold|coffee",
        "peanut|butter", "coconut|water", "lunch|box",
        "tiffin|box", "story|book", "comic|book",
        "hair|fall", "weight|loss", "blood|test",
        "blood|sugar", "heart|rate",
        # P45-EXTRACT-RAG: everyday joined/spaced pairs a
        # searcher types either way (hairdryer/hair dryer,
        # gascylinder/gas cylinder, masaladosa/masala dosa).
        "hair|dryer", "hand|sanitizer", "face|mask",
        "safety|pin", "hair|pin", "nail|cutter",
        "nail|polish", "lip|balm", "face|cream",
        "body|lotion", "hair|oil", "coconut|oil",
        "mustard|oil", "baby|powder", "baking|powder",
        "baking|soda", "rock|salt", "brown|sugar",
        "gas|stove", "gas|cylinder", "mixer|grinder",
        "air|fryer", "rice|cooker", "water|heater",
        "air|cooler", "work|book", "hand|book",
        "guide|book", "cook|book", "pass|book",
        "cheque|book", "log|book", "year|book",
        "scrap|book", "photo|album", "train|ticket",
        "bus|ticket", "bus|pass", "gate|pass",
        "metro|card", "smart|card", "pan|card",
        "aadhaar|card", "birth|certificate",
        "masala|dosa", "butter|chicken", "chicken|curry",
        "fish|curry", "dal|fry", "palak|paneer",
        # P46-EXTRACT-RAG: everyday joined/spaced pairs a
        # searcher types either way (schoolbus/school bus,
        # questionpaper/question paper, pavbhaji/pav bhaji,
        # garammasala/garam masala).
        "school|bus", "pencil|box", "geometry|box", "sketch|book",
        "drawing|book", "question|paper", "answer|key", "answer|sheet",
        "report|card", "time|table", "key|chain", "shoulder|bag",
        "sling|bag", "tote|bag", "travel|bag", "shopping|bag", "paper|bag",
        "plastic|bag", "store|room", "guest|room", "study|room",
        "pooja|room", "door|bell", "door|mat", "pillow|cover",
        "cushion|cover", "table|cloth", "hand|towel", "bath|towel",
        "broom|stick", "garbage|bag", "laundry|bag", "sewing|machine",
        "match|box", "match|stick", "flash|light", "night|lamp",
        "table|lamp", "tube|light", "power|cut", "extension|board",
        "switch|board", "charging|cable", "phone|cover", "screen|guard",
        "tempered|glass", "mobile|charger", "solar|panel", "water|tank",
        "bore|well", "hand|pump", "food|processor", "coffee|maker",
        "electric|kettle", "water|filter", "deep|freezer",
        "sandwich|maker", "rolling|pin", "chopping|board", "spice|box",
        "masala|box", "pav|bhaji", "vada|pav", "puran|poli", "sol|kadhi",
        "ras|malai", "gulab|jamun", "kala|jamun", "besan|laddu",
        "milk|cake", "mysore|pak", "gajar|halwa", "masala|tea",
        "green|tea", "black|tea", "black|coffee", "filter|coffee",
        "sweet|lassi", "mango|lassi", "aloo|paratha", "paneer|paratha",
        "dal|makhani", "dal|tadka", "chana|masala", "egg|curry",
        "mutton|curry", "prawn|curry", "chicken|fry", "fish|fry",
        "rogan|josh", "dum|aloo", "kadhai|paneer", "matar|paneer",
        "shahi|paneer", "paneer|tikka", "paneer|bhurji", "aloo|gobi",
        "baingan|bharta", "mix|veg", "mushroom|masala", "chow|mein",
        "spring|roll", "fried|rice", "hakka|noodles", "chilli|chicken",
        "lemon|rice", "curd|rice", "coconut|rice", "tomato|rice",
        "jeera|rice", "coconut|chutney", "tomato|chutney", "mint|chutney",
        "peanut|chutney", "mango|pickle", "lemon|pickle", "mixed|pickle",
        "sambar|powder", "rasam|powder", "garam|masala", "chaat|masala",
        "banana|chips", "jackfruit|chips",
        # P49-DOCS-EXTRACT: everyday joined/spaced pairs a
        # searcher types either way (misalpav/misal pav,
        # masaladosa/masala dosa, waterbottle/water bottle,
        # railwaystation/railway station).
        "misal|pav", "medu|vada", "masala|vada", "dahi|vada",
        "sambar|vada", "aloo|bonda", "bread|pakoda", "paneer|pakoda",
        "chicken|pakoda", "fish|pakoda", "egg|pakoda", "onion|pakoda",
        "palak|pakoda", "gobi|manchurian", "paneer|manchurian",
        "chicken|manchurian", "veg|manchurian", "manchow|soup",
        "tomato|soup", "mushroom|soup", "chicken|soup", "mutton|soup",
        "sweetcorn|soup", "lemon|rasam", "pepper|rasam", "garlic|rasam",
        "tomato|rasam", "jeera|rasam", "ginger|rasam", "sev|puri",
        "dahi|puri", "aloo|tikki", "samosa|chaat",
        "papdi|chaat", "raj|kachori", "bedmi|puri", "chole|kulche",
        "besan|chilla", "rava|chilla", "paneer|chilla", "litti|chokha",
        "sattu|paratha", "aloo|bhujia", "coconut|laddu", "rava|laddu",
        "sev|khamani", "usal|pav", "sabudana|khichdi", "sabudana|vada",
        "coconut|barfi", "kaju|katli", "kaju|roll", "pista|roll",
        "chocolate|barfi", "pista|barfi", "besan|burfi", "god|poli",
        "naral|poli", "til|poli", "neer|dosa", "kori|rotti", "akki|rotti",
        "ragi|mudde", "masala|dosa", "set|dosa", "rava|dosa", "onion|dosa",
        "paper|dosa", "thatte|idli", "button|idli", "mini|idli",
        "sambar|idli", "idli|vada", "mirchi|bajji", "aloo|bajji",
        "onion|bajji", "bread|bajji", "paneer|bajji", "chicken|bajji",
        "fish|bajji", "egg|bajji", "gobi|bajji", "potato|bajji",
        "water|bottle", "school|bag", "laptop|bag", "hand|bag", "key|ring",
        "door|lock", "pad|lock", "main|gate", "front|door", "back|door",
        "living|room", "dining|room", "drawing|room", "bus|stop",
        "railway|station", "police|station", "fire|station", "post|office",
        "head|office", "branch|office", "home|office", "tool|kit",
        "sewing|kit", "makeup|kit", "travel|kit", "emergency|kit",
        "cricket|kit", "skin|care", "hair|care", "nail|care", "body|care",
        "oral|care", "eye|care", "foot|care", "hand|care", "face|care", "neuro|sciences",
        # P50-EXTRACT: everyday joined/spaced pairs a
        # searcher types either way (washingpowder/
        # washing powder, birthdaycake/birthday cake,
        # metrostation/metro station, tomatosauce/
        # tomato sauce).
        "washing|powder", "dish|soap", "floor|cleaner",
        "toilet|cleaner", "room|freshener", "mosquito|coil",
        "mosquito|repellent", "incense|stick", "cotton|bud",
        "hair|clip", "hair|band", "nail|file", "kitchen|towel",
        "dust|cloth", "mop|stick", "dust|pan", "garbage|bin",
        "waste|bin", "water|jug", "steel|bottle", "lunch|bag",
        "school|uniform", "sports|shoes", "running|shoes",
        "formal|shirt", "cotton|shirt", "silk|saree", "wedding|card",
        "birthday|cake", "chocolate|cake", "fruit|cake", "tea|cup",
        "coffee|mug", "water|glass", "steel|plate", "dinner|plate",
        "serving|spoon", "table|spoon", "tea|spoon", "soup|spoon",
        "idli|maker", "dosa|tawa", "iron|box", "steam|iron",
        "hair|straightener", "electric|shaver", "mobile|stand",
        "laptop|stand", "keyboard|cover", "earphone|case",
        "charging|point", "power|socket", "extension|cord",
        "inverter|battery", "solar|light", "ceiling|light",
        "wall|clock", "alarm|clock", "fitness|band", "sugar|test",
        "pregnancy|test", "exam|hall", "answer|book", "rough|book",
        "drawing|sheet", "chart|paper", "graph|paper", "brown|paper",
        "carbon|paper", "tissue|paper", "toilet|paper",
        "magazine|rack", "study|table", "computer|table",
        "dining|table", "side|table", "dressing|table", "coffee|table",
        "tea|table", "office|chair", "plastic|chair", "wooden|chair",
        "sofa|set", "blanket|cover", "curtain|rod", "door|curtain",
        "window|curtain", "mosquito|net", "bus|stand", "bus|depot",
        "auto|stand", "taxi|stand", "metro|station",
        "airport|terminal", "boarding|gate", "luggage|bag",
        "trolley|bag", "duffel|bag", "waist|bag", "money|purse",
        "coin|purse", "card|holder", "key|holder", "pen|stand",
        "mobile|holder", "bottle|holder", "soap|dish", "towel|rod",
        "towel|ring", "tomato|sauce", "chilli|sauce", "soya|sauce",
        "cooking|oil", "sunflower|oil", "groundnut|oil", "sesame|oil",
        "olive|oil", "castor|oil", "almond|oil", "tea|powder",
        "coffee|powder", "milk|powder", "protein|powder",
        "turmeric|powder", "chilli|powder", "coriander|powder",
        "cumin|powder", "black|pepper", "white|pepper", "bay|leaf",
        "curry|leaf", "mint|leaf", "coriander|leaf", "banana|leaf",
        "mango|juice", "orange|juice", "apple|juice", "grape|juice",
        "lemon|juice", "coconut|milk", "almond|milk", "soya|milk",
        "oat|milk", "tamarind|rice", "vegetable|rice", "egg|rice",
        "chicken|rice", "prawn|fry", "crab|curry", "egg|roast",
        "chicken|roast", "mutton|roast", "fish|molee",
        # P51-EXTRACT-RAG: everyday joined/spaced pairs a
        # searcher types either way (schoolshoes/school
        # shoes, hotwater/hot water, chickenbiryani/
        # chicken biryani, fruitsalad/fruit salad).
        "school|shoes", "leather|shoes", "canvas|shoes", "sports|bag",
        "gym|bag", "travel|pillow", "neck|pillow", "eye|mask", "ear|plugs",
        "air|purifier", "room|heater", "water|geyser", "gas|geyser",
        "solar|cooker", "pressure|pan", "frying|pan", "tawa|pan",
        "kadai|pan", "mixer|jar", "blender|jar", "juice|jar", "spice|jar",
        "cookie|jar", "jam|jar", "pickle|jar", "glass|jar", "steel|glass",
        "copper|bottle", "plastic|bottle", "glass|bottle", "milk|bottle",
        "feeding|bottle", "hot|water", "cold|water", "drinking|water",
        "mineral|water", "soda|water", "rose|water", "lemon|water",
        "buttermilk|glass", "veg|biryani", "chicken|biryani",
        "mutton|biryani", "egg|biryani", "prawn|biryani", "fish|biryani",
        "hyderabadi|biryani", "masala|chai", "ginger|chai", "elaichi|chai",
        "tulsi|chai", "lemon|chai", "honey|lemon", "hot|chocolate",
        "cold|drink", "soft|drink", "energy|drink", "fruit|juice",
        "mixed|juice", "pineapple|juice", "watermelon|juice",
        "pomegranate|juice", "carrot|juice", "beetroot|juice",
        "sugarcane|juice", "butter|naan", "garlic|naan", "cheese|naan",
        "plain|naan", "tandoori|roti", "rumali|roti", "missi|roti",
        "bajra|roti", "jowar|roti", "makki|roti", "ragi|roti",
        "wheat|flour", "rice|flour", "besan|flour", "maida|flour",
        "atta|flour", "ragi|flour", "jowar|flour", "bajra|flour",
        "corn|flour", "oat|flour", "almond|flour", "coconut|flour",
        "soya|flour", "gram|flour", "urad|dal", "moong|dal", "masoor|dal",
        "toor|dal", "arhar|dal", "chana|dal", "kala|chana", "kabuli|chana",
        "rajma|curry", "chole|curry", "aloo|curry", "gobi|curry",
        "bhindi|curry", "baingan|curry", "karela|curry", "lauki|curry",
        "mushroom|curry", "paneer|curry", "soya|curry", "mixed|veg",
        "veg|curry", "veg|soup", "veg|salad", "fruit|salad", "onion|salad",
        "cucumber|salad", "tomato|salad", "sprout|salad", "chicken|salad",
        "egg|salad", "potato|salad", "pasta|salad", "greek|salad",
        "caesar|salad",
    )
}
_SPACE_COMPOUND_JOINED = {
    "".join(parts): parts for parts in _SPACE_COMPOUNDS.values()}
_NEGATED_CONTRACTIONS = frozenset({
    "dont", "cant", "wont", "isnt", "arent", "wasnt", "werent",
    "havent", "hasnt", "hadnt", "doesnt", "didnt", "couldnt",
    "wouldnt", "shouldnt", "mustnt", "aint", "neednt", "darent",
})
# Document spellings no variant term can substring-spell, for
# the prefilter (half in "1/2", not in "don't", website in
# "web site", 21 in "twenty one").
_PREFILTER_FORMS: dict[str, tuple[str, ...]] = {
    "half": ("1/2", "½", "0.5"),
    "quarter": ("1/4", "¼", "0.25"),
    # P33-EXTRACT-RAG: document spellings of the short forms.
    "kmh": ("km/h", "KM/H", "km/hr", "KM/HR", "kmph", "KMPH"),
    # P34-EXTRACT-RAG: document spellings of the litre symbol,
    # metres-per-second and et cetera.
    "litre": (" L", " l", " L.", " ltr", " Ltr"),
    "liter": (" L", " l", " L.", " ltr", " Ltr"),
    "metre": ("m/s",),
    "meter": ("m/s",),
    "etc": ("et cetera", "Et cetera"),
    # P35-EXTRACT-RAG: document spellings of the short forms.
    "ie": ("i.e.", "that is", "That is"),
    "account": ("a/c", "A/c"),
    "without": ("w/o", "W/o"),
    "square": ("m²", "ft²", "sq m", "sq. m.", "sq km",
               "sq. km.", "sq cm", "sq ft", "sq. ft."),
    "cubic": ("m³", "cu m", "cu ft"),
    # P37-EXTRACT-RAG: document spellings of the degree
    # acronyms, kWh and the number phrases.
    "btech": ("B.Tech", "b.tech", "BTech"),
    "mtech": ("M.Tech", "m.tech", "MTech"),
    "bsc": ("B.Sc", "b.sc", "BSc"),
    "msc": ("M.Sc", "m.sc", "MSc"),
    "bcom": ("B.Com", "b.com", "BCom"),
    "mcom": ("M.Com", "m.com", "MCom"),
    "kwh": ("kWh", "KWH"),
    "serial": ("sl no", "Sl no", "SL NO"),
    "reference": ("ref no", "Ref no", "REF NO"),
    # P38-EXTRACT-RAG: document spellings of the form
    # phrases and glued electric units.
    "phone": ("ph no", "Ph no", "PH NO"),
    "mobile": ("mob no", "Mob no", "MOB NO"),
    "telephone": ("tel no", "Tel no", "TEL NO"),
    "permanent": ("PAN", "pan card", "PAN card"),
    "pincode": ("pin ", "Pin ", "PIN "),
    "class": ("std ", "Std ", "STD "),
    "hall": ("admit card", "Admit card"),
    "admit": ("hall ticket", "Hall ticket"),
    "kmph": ("km/h", "KM/H", "kilometres per hour",
             "kilometers per hour"),
    # P39-EXTRACT-RAG: document spellings of the folded
    # non-veg / rakhi terms.
    "nonvegetarian": ("non-veg", "non veg", "Non-veg",
                      "non vegetarian", "Non vegetarian"),
    "rakhi": ("raksha bandhan", "Raksha bandhan"),
    "raksha": ("rakhi", "Rakhi"),
    "kilometres": ("kmph", "KMPH", "km/h"),
    "eg": ("e.g.", "e.g"),
    # P36-EXTRACT-RAG: document spellings of the form
    # shortenings and dotted meridiems.
    "care": ("c/o", "C/o"),
    "son": ("s/o", "S/o"),
    "daughter": ("d/o", "D/o"),
    "am": ("a.m.", "A.M.", "a.m"),
    "pm": ("p.m.", "P.M.", "p.m"),
    "example": ("e.g.", "e.g"),
    "percent": ("per cent", "Per cent", "PER CENT"),
    "not": ("don't", "dont", "can't", "cant", "won't", "wont",
            "isn't", "isnt", "doesn't", "doesnt", "didn't",
            "didnt", "couldn't", "couldnt", "wouldn't",
            "wouldnt", "shouldn't", "shouldnt", "cannot",
            "don’t", "can’t", "won’t", "isn’t"),
}
for _joined, _parts in _SPACE_COMPOUND_JOINED.items():
    _spaced = " ".join(_parts)
    _PREFILTER_FORMS[_joined] = (
        _spaced, _spaced.capitalize(), _spaced.upper())
for _word, _digit in _COMPOUND_CARDINALS.items():
    for _ten in _TENS:
        if _word.startswith(_ten):
            _spaced = f"{_ten} {_word[len(_ten):]}"
            break
    _forms = (_spaced, _spaced.capitalize(),
              _spaced.replace(" ", "-"),
              _spaced.capitalize().replace(" ", "-"))
    _PREFILTER_FORMS[_digit] = _forms
    _PREFILTER_FORMS[_word] = _forms
# P33-EXTRACT-RAG: compound ordinals spell the same way
# (21st prefetches "twenty-first"; the joined token alone
# is not a substring of either document spelling).
for _word, _digit in _COMPOUND_ORDINALS.items():
    for _ten in _TENS:
        if _word.startswith(_ten):
            _spaced = f"{_ten} {_word[len(_ten):]}"
            break
    _forms = (_spaced, _spaced.capitalize(),
              _spaced.replace(" ", "-"),
              _spaced.capitalize().replace(" ", "-"))
    _PREFILTER_FORMS[_digit] = _forms
    _PREFILTER_FORMS[_word] = _forms


def _undoubled(base: str) -> str:
    if len(base) >= 3 and base[-1] == base[-2] \
            and base[-1] not in "aeioulsz":
        return base[:-1]
    return base


def _e_restored(base: str) -> str:
    """make from mak, love from lov — but not reade from read or
    walke from walk (the vowel before the final consonant must
    itself follow a consonant)."""
    if len(base) >= 3 and base[-1] not in "aeiouwxy" \
            and base[-2] in "aeiou" and base[-3] not in "aeiou":
        return base + "e"
    return ""


def _stem_variants(term: str) -> set[str]:  # noqa: PLR0912 — one branch per inflection family
    """Base forms of a regularly inflected English term."""
    if not term.isascii() or not term.isalpha() \
            or term in _STEM_EXCEPTIONS:
        return set()
    if term in _IRREGULAR:
        out = {_IRREGULAR[term]}
        if term.endswith("s") and len(term) >= 5:
            # lives is also live+s, leaves leave+s, analyses
            # analyse+s — the regular reading stays searchable.
            out.add(term[:-1])
        return out
    if term in _IRREGULAR_VERBS:
        return {_IRREGULAR_VERBS[term]}
    if term in _COMPARATIVES:
        return {_COMPARATIVES[term]}
    out: set[str] = set()
    if len(term) >= 5 and term.endswith("ies"):
        out.add(term[:-3] + "y")          # cities -> city
    elif len(term) >= 6 and term.endswith("ied"):
        out.add(term[:-3] + "y")          # studied -> study
    elif len(term) >= 6 and term.endswith("ing"):
        base = term[:-3]                  # running/making/reading
        out.add(_undoubled(base))
        restored = _e_restored(base)
        if restored:
            out.add(restored)
    elif len(term) >= 5 and term.endswith("ed"):
        base = term[:-2]                  # walked/loved/stopped
        out.add(_undoubled(base))
        restored = _e_restored(base)
        if restored:
            out.add(restored)
    elif len(term) >= 5 and term.endswith(
            ("ses", "xes", "zes", "ches", "shes", "oes")):
        out.add(term[:-2])                # boxes -> box
    elif len(term) >= 4 and term.endswith("s") \
            and not term.endswith(("ss", "us", "is")):
        out.add(term[:-1])                # cats/johns/degrees
    if len(term) >= 6 and term.endswith("ly") \
            and term[-3] not in "aeiou":
        out.add(term[:-2])                # quickly -> quick
    return {v for v in out if len(v) >= 3 and v != term}


def _inflected_forms(term: str) -> list[str]:
    """Document spellings of a base term for the prefilter
    (city -> cities, child -> children, make -> making)."""
    if not term.isascii() or not term.isalpha() or len(term) < 2 \
            or _stem_variants(term):
        return []
    forms = []
    if term in _IRREGULAR_REVERSE:
        forms.append(_IRREGULAR_REVERSE[term])
    # P32: irregular verb / comparative document forms
    # (go -> went/gone, good -> better/best, big -> bigger).
    forms.extend(_VERB_FORMS.get(term, []))
    forms.extend(_COMPARATIVE_FORMS.get(term, []))
    if term.endswith("y") and term[-2] not in "aeiou":
        forms += [term[:-1] + "ies", term[:-1] + "ied"]
    elif term.endswith(("s", "x", "z", "ch", "sh")):
        forms.append(term + "es")
    else:
        forms.append(term + "s")
    if term.endswith("e") and not term.endswith("ee"):
        forms.append(term[:-1] + "ing")
    elif len(term) >= 3 and term[-1] not in "aeiouwxy" \
            and term[-2] in "aeiou" and term[-3] not in "aeiou":
        forms.append(term + term[-1] + "ing")   # run -> running
    else:
        forms.append(term + "ing")
    forms.append(term + "ed")
    return forms


@lru_cache(maxsize=8192)
def _variant_group(raw: str, term: str) -> frozenset[str]:  # noqa: PLR0912 — one branch per variant family
    """Alternative spellings of one term, for tokenize/coverage.

    FIX24-SPEED: pure in (raw, term) and called for every token
    occurrence — the same vocabulary repeats across every chunk in
    a retrieval pool, and the British/stem rule tables were walked
    per occurrence. Bounded LRU (the _fold_token precedent);
    frozenset because callers only iterate/union/intersect it, and
    a shared mutable set could be poisoned by one caller.
    """
    group = {term}
    lowered = raw.casefold()
    if any(ch in _DIGRAPH for ch in lowered):
        variant = "".join(
            _DIGRAPH.get(ch) or _fold_token(ch) for ch in lowered)
        if len(variant) >= 3:
            group.add(variant)
    if _UE_COLLAPSE_RE.search(term):
        group.add(_UE_COLLAPSE_RE.sub("u", term))
    # P31-EXTRACT-RAG: inflection and ordinal spellings.
    stems = _stem_variants(term)
    group.update(stems)
    if term in _ORDINALS:
        group.add(_ORDINALS[term])
        group.add(_ORDINALS[term][:-2])
    elif term in _COMPOUND_ORDINALS:
        group.add(_COMPOUND_ORDINALS[term])
        group.add(_COMPOUND_ORDINALS[term][:-2])
    elif term in _ORDINAL_WORDS:
        group.add(_ORDINAL_WORDS[term])
        group.add(term[:-2])
    # P32-EXTRACT-RAG: British/American spellings, abbreviation
    # expansions and cardinal digits, applied to the term and
    # its stem (kilometers -> kilometer -> km, colours ->
    # colour -> color, organised -> organise -> organize).
    for base in {term, *stems}:
        group.update(_ALIASES.get(base, ()))
        group.update(_british_variants(base))
        if base in _CARDINALS:
            group.add(_CARDINALS[base])
    if term in _CARDINAL_WORDS:
        group.add(_CARDINAL_WORDS[term])
    if term in _COMPOUND_CARDINALS:
        group.add(_COMPOUND_CARDINALS[term])
    elif term in _COMPOUND_CARDINAL_WORDS:
        group.add(_COMPOUND_CARDINAL_WORDS[term])
    if term in _NEGATED_CONTRACTIONS:
        group.add("not")
    # P33-EXTRACT-RAG: a dozen is twelve, and the squared/
    # cubed unit tokens carry their spelled form.
    if term == "dozen":
        group.add("12")
    elif term == "12":
        group.add("dozen")
    elif term == "m2":
        group.update(("square", "metre", "meter"))
    elif term == "m3":
        group.update(("cubic", "metre", "meter"))
    elif term == "sqft":
        group.update(("square", "foot", "feet"))
    elif term == "sqm":
        group.update(("square", "metre", "meter"))
    elif term == "sqkm":
        group.update(("square", "kilometre", "kilometer"))
    elif term == "sqcm":
        group.update(("square", "centimetre", "centimeter"))
    return {v for v in group if v and v not in _STOPWORDS}


def _space_compounds(
        text: str,
        prepared: str | None = None) -> list[tuple[str, list[str]]]:
    """(joined, parts) per known space compound in *text*.

    Only a whitespace gap joins — "the web. Site owners" is
    two sentences, not a website (P32-EXTRACT-RAG)."""
    if not text or " " not in text:
        return []
    if prepared is None:
        prepared = _prepare(text)
    matches = list(_TOKEN_RE.finditer(prepared))
    out: list[tuple[str, list[str]]] = []
    for first, second in zip(matches, matches[1:], strict=False):
        gap = prepared[first.end():second.start()]
        if not gap or gap.strip():
            continue
        parts = [_fold_token(first.group(0)),
                 _fold_token(second.group(0))]
        joined = "".join(parts)
        if _SPACE_COMPOUND_JOINED.get(joined) == tuple(parts):
            out.append((joined, parts))
    return out


# P33-EXTRACT-RAG: amount and clock-time phrases are one piece
# of evidence spelled two ways — "five lakh"/500000, "2.5
# crore"/25000000, "one hundred five"/105, "3 pm"/"15:00".
# tokenize emits a canonical token beside the phrase's own
# terms (the digits for an amount, timeHHMM for a clock time),
# so either spelling scores against either document spelling;
# coverage counts the phrase once, and the prefilter spells
# the phrase back for a digit/canonical query. Indian scales
# (lakh/crore) are first-class: they are how the user writes
# amounts. A malformed number phrase ("twenty twenty",
# "five lakh crore") emits nothing — never a guessed value.
_AMOUNT_SCALES = {
    "hundred": 100, "thousand": 1_000, "lakh": 100_000,
    "lac": 100_000, "million": 1_000_000, "crore": 10_000_000,
    "billion": 1_000_000_000, "trillion": 1_000_000_000_000,
    "dozen": 12,
}
_AMOUNT_WORDS = (  # noqa: SIM905 — a word list reads as words
    "zero one two three four five six seven eight nine ten "
    "eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen twenty thirty forty fifty sixty seventy "
    "eighty ninety hundred thousand lakh lakhs lac lacs million "
    "crore crores billion trillion dozen").split()  # noqa: SIM905
_AMOUNT_PHRASE_RE = re.compile(
    r"(?i)\b(?:a|an|half|quarter|"
    + "|".join(_AMOUNT_WORDS)
    + r")(?:[ -](?:and|a|an|half|quarter|"
    + "|".join(_AMOUNT_WORDS) + r"))*\b")
_AMOUNT_DIGIT_RE = re.compile(
    r"(?<!\d)(\d+(?:\.\d+)?)\s*"
    r"(thousand|lakh|lakhs|lac|lacs|million|crore|crores|"
    r"billion|dozen)\b", re.IGNORECASE)
_TIME_RE = re.compile(
    r"(?<!\d)(\d{1,2}):(\d{2})(?::\d{2})?\s*([ap])\.?m\.?\b"
    r"|(?<!\d)(\d{1,2}):(\d{2})(?::\d{2})?(?!\d)"
    r"|(?<!\d)(\d{1,2})(?:\.(\d{2}))?\s*([ap])\.?m\.?\b"
    r"|\b(noon|midnight)\b", re.IGNORECASE)
# P34-EXTRACT-RAG: the remaining amount/time/phone/period
# spellings — 5k/1.5k, compound Indian amounts (1 lakh 50
# thousand), spoken times (quarter to four), grouped Indian
# mobile numbers (+91 98765 43210) and period phrases
# (fortnight/14 days, p.a./per annum).
_K_AMOUNT_RE = re.compile(
    r"(?<![\w.])(\d+(?:\.\d+)?)\s*k\b", re.IGNORECASE)
_AMOUNT_GROUP_RE = re.compile(
    r"\b(\d+(?:\.\d+)?|(?:twenty|thirty|forty|fifty|sixty|"
    r"seventy|eighty|ninety)(?:[ -](?:one|two|three|four|five|"
    r"six|seven|eight|nine))?|one|two|three|four|five|six|"
    r"seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
    r"fifteen|sixteen|seventeen|eighteen|nineteen)\s+"
    r"(thousand|lakh|lakhs|lac|lacs|million|crore|crores|"
    r"billion|trillion)\b", re.IGNORECASE)
_SPOKEN_TIME_RE = re.compile(
    r"\b(half|quarter|five|ten|twenty(?:[ -]five)?)\s+"
    r"(past|to)\s+"
    r"(one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|noon|midnight|\d{1,2})"
    r"(?:\s*(a\.?m\.?|p\.?m\.?|in the morning|"
    r"in the afternoon|in the evening))?\b", re.IGNORECASE)
_PHONE_RE = re.compile(
    r"\+91[\s-]?([6-9]\d{4})[\s-]?(\d{5})(?!\d)"
    r"|(?<!\d)0([6-9]\d{4})[\s-](\d{5})(?!\d)"
    r"|(?<!\d)([6-9]\d{4})[\s-](\d{5})(?!\d)"
    # P36-EXTRACT-RAG: glued trunk/country code (09876543210,
    # +919876543210) is the same bare mobile.
    r"|\+91([6-9]\d{9})(?!\d)"
    r"|(?<!\d)0([6-9]\d{9})(?!\d)")
_PERIOD_RES = (
    # P37-EXTRACT-RAG: every/each + unit is the adverb
    # spelled out (every day is daily); hourly joins them.
    ("period1h", re.compile(
        r"\b(?:hourly|per\s+hour|every\s+hour|each\s+hour)\b",
        re.I)),
    ("period1d", re.compile(
        r"\b(?:daily|per\s+day|every\s+day|each\s+day)\b",
        re.I)),
    ("period7d", re.compile(
        r"\b(?:weekly|per\s+week|every\s+week|each\s+week)\b",
        re.I)),
    ("period2d", re.compile(
        r"\b(?:every\s+other\s+day|alternate\s+days|"
        r"every\s+two\s+days|every\s+2\s+days)\b", re.I)),
    ("period14d", re.compile(
        r"\b(?:fortnight(?:ly)?|14\s+days|fourteen\s+days|"
        r"two\s+weeks|2\s+weeks|every\s+other\s+week)\b", re.I)),
    ("period1mo", re.compile(
        r"\b(?:monthly|per\s+month|every\s+month|each\s+month)"
        r"\b", re.I)),
    ("period3mo", re.compile(
        r"\b(?:quarterly|per\s+quarter|every\s+quarter|"
        r"each\s+quarter|every\s+three\s+months|"
        r"every\s+3\s+months)\b", re.I)),
    ("period6mo", re.compile(
        r"\b(?:half[ -]yearly|semi[ -]?annual(?:ly)?|"
        r"every\s+six\s+months|every\s+6\s+months)\b", re.I)),
    ("period1y", re.compile(
        r"\b(?:annual(?:ly)?|yearly|per\s+year|per\s+annum|"
        r"every\s+year|each\s+year)\b"
        r"|\bp\.a\.(?!\w)", re.I)),
)
_PERIOD_PREFILTER_FORMS = {
    "period2d": ("every other day", "alternate days",
                 "every two days"),
    "period1h": ("hourly", "Hourly", "per hour", "every hour"),
    "period1d": ("daily", "Daily", "per day", "every day",
                 "each day"),
    "period7d": ("weekly", "Weekly", "per week", "every week"),
    "period14d": ("fortnight", "Fortnight", "14 days",
                  "fourteen days", "two weeks"),
    "period1mo": ("monthly", "Monthly", "per month",
                  "every month"),
    "period3mo": ("quarterly", "Quarterly", "per quarter",
                  "every quarter", "every three months"),
    "period6mo": ("half-yearly", "half yearly", "semi-annual",
                  "every six months"),
    "period1y": ("annual", "Annual", "yearly", "Yearly",
                 "per year", "per annum", "every year", "p.a."),
}
# P35-EXTRACT-RAG: the recorded P34 leftovers that are
# presentation, not arithmetic — spoken years (twenty
# twenty-six), STD landlines (011-4155 1234 is the bare
# subscriber number with its area code), frequency phrases
# (twice a day / two times daily) and night/noon spoken
# times (9 at night, quarter past noon). Unit conversions
# and biweekly (twice a week or every two weeks) stay
# unfolded: arithmetic / genuinely ambiguous.
_YEAR_CENTURIES = {
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20,
}
_SPOKEN_YEAR_RE = re.compile(
    r"\b(ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
    r"seventeen|eighteen|nineteen|twenty)[ -]"
    r"(hundred|(?:oh|zero)[ -](?:one|two|three|four|five|six|"
    r"seven|eight|nine)|ten|eleven|twelve|thirteen|fourteen|"
    r"fifteen|sixteen|seventeen|eighteen|nineteen|"
    r"(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
    r"(?:[ -](?:one|two|three|four|five|six|seven|eight|nine))?)"
    r"\b", re.IGNORECASE)
_LANDLINE_RE = re.compile(
    r"(?<!\d)(?:\+91[\s-]?|0)"
    r"(11|22|33|44|20|40|79|80|\d{3,4})[\s-]"
    r"(\d[\d\s-]{4,}\d)(?!\d)")
_FREQUENCY_RE = re.compile(
    r"\b(once|twice|thrice|one\s+time|two\s+times|three\s+times|"
    r"four\s+times|\d+\s+times)"
    r"(?:\s+(?:a|per|every)\s+(day|week|month|year)"
    r"|\s+(daily|weekly|monthly|yearly))?\b",
    re.IGNORECASE)
_FREQUENCY_COUNTS = {"once": 1, "twice": 2, "thrice": 3,
                     "one": 1, "two": 2, "three": 3, "four": 4}
_FREQUENCY_UNITS = {"day": "d", "daily": "d", "week": "w",
                    "weekly": "w", "month": "mo",
                    "monthly": "mo", "year": "y", "yearly": "y"}
_FREQUENCY_PREFILTER_FORMS = {
    "freq1x": ("once", "one time", "1 times"),
    "freq2x": ("twice", "two times", "2 times"),
    "freq3x": ("thrice", "three times", "3 times"),
    "freq4x": ("four times", "4 times"),
    "freq1d": ("once a day", "daily", "one time a day"),
    "freq2d": ("twice a day", "two times daily",
               "twice daily", "2 times a day"),
    "freq3d": ("thrice a day", "three times daily"),
    "freq1w": ("once a week", "weekly"),
    "freq2w": ("twice a week", "two times weekly"),
    "freq1mo": ("once a month", "monthly"),
    "freq2mo": ("twice a month", "two times monthly"),
    "freq1y": ("once a year", "yearly"),
}
_NIGHT_TIME_RE = re.compile(
    r"\b(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|"
    r"ten|eleven|twelve)(?::(\d{2}))?\s+"
    r"(at\s+night|in\s+the\s+evening|in\s+the\s+afternoon|"
    r"in\s+the\s+morning)\b", re.IGNORECASE)
# P36-EXTRACT-RAG: duration fractions and hour/minute
# durations (half an hour / 30 minutes, one and a half hours /
# 90 minutes, 2 hours / 120 minutes) — the fortnight/14-days
# precedent: one stated duration, two spellings. A different
# duration never meets. Military clock (0930 hrs) is 9:30 am
# with the unit stated; a bare 0930 is an amount, not a time.
_DURATION_RE = re.compile(
    r"\b(?:(half|quarter|three[ -]quarters?)(?:\s+of)?\s+an?\s+hour"
    r"|(half|quarter)[ -]hour"
    r"|(one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|\d+(?:\.\d+)?)(\s+and\s+a\s+half)?\s+"
    r"(hours?|hrs?|minutes?|mins?)"
    r"|(an?)\s+(hour|minute))\b", re.IGNORECASE)
_DURATION_PREFILTER_FORMS = {
    "dur15m": ("quarter of an hour", "quarter hour",
               "15 minutes", "15 mins"),
    "dur30m": ("half an hour", "half hour",
               "30 minutes", "30 mins"),
    "dur45m": ("three quarters of an hour", "45 minutes"),
    "dur60m": ("an hour", "one hour", "60 minutes"),
    "dur90m": ("one and a half hours", "90 minutes"),
    "dur120m": ("two hours", "2 hours", "120 minutes"),
}
_MILITARY_TIME_RE = re.compile(
    r"(?<!\d)([01]\d|2[0-3])([0-5]\d)\s*(?:hrs?|hours)\b",
    re.IGNORECASE)
# P36-EXTRACT-RAG: "one and a half lakh" is 150000 — the
# spoken half-amount the digit spelling 1.5 lakh already met.
_HALF_AMOUNT_RE = re.compile(
    r"\b(one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
    r"seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|"
    r"sixty|seventy|eighty|ninety|\d+)\s+and\s+a\s+half\s+"
    r"(thousand|lakh|lakhs|lac|lacs|million|crore|crores|"
    r"billion)\b", re.IGNORECASE)


def _parse_amount_phrase(  # noqa: PLR0911, PLR0912 — one return/branch per amount shape
        words: list[str]) -> int | None:
    """Value of an English/Indian amount phrase, else None."""
    words = [w.rstrip("s") if w in ("lakhs", "lacs", "crores")
             else w for w in words]
    if len(words) < 2:
        return None
    if words[0] in ("half", "quarter"):
        if len(words) != 2 or words[1] not in _AMOUNT_SCALES:
            return None
        value = _AMOUNT_SCALES[words[1]] // (
            2 if words[0] == "half" else 4)
        return value if value * (
            2 if words[0] == "half" else 4) == \
            _AMOUNT_SCALES[words[1]] else None
    if words[0] in ("a", "an"):
        words = ["one", *words[1:]]
    total = current = 0
    last_scale = None
    hundred_used = False
    saw_scale = False
    for word in words:
        if word == "and":
            continue
        if word in _AMOUNT_SCALES and word != "hundred":
            scale = _AMOUNT_SCALES[word]
            if last_scale is not None and scale >= last_scale:
                return None  # scales must descend (lakh crore ✗)
            total += (current or 1) * scale
            current = 0
            last_scale = scale
            hundred_used = False
            saw_scale = True
        elif word == "hundred":
            if hundred_used:
                return None
            current = (current or 1) * 100
            hundred_used = True
            saw_scale = True
        elif word in _CARDINALS:
            value = int(_CARDINALS[word])
            if value >= 100:
                return None
            if value < 10:
                if current % 10:
                    return None  # five five ✗
            elif current % 100:
                return None  # twenty twenty ✗
            current += value
        else:
            return None
    if not saw_scale:
        return None
    value = total + current
    return value if value > 0 else None


# P38-EXTRACT-RAG: a calendar date is one piece of evidence
# spelled many ways (16/12/2026, 16-12-2026, 2026-12-16,
# 16 December 2026, December 16 2026, 16-Dec-2026).
# Citation folding knew this since P34; search did not, so
# the date itself never scored. Slash/dash/dot numeric
# dates read day-first (the Indian format) unless only
# month-first names a real date; an impossible date
# (31 February) emits nothing — never a guessed day. The
# month-day canonical rides beside the full date so a
# year-less spelling (16/12) meets the written one.
_DATE_MONTHS = {name: index for index, name in enumerate(
    ("january", "february", "march", "april", "may", "june",
     "july", "august", "september", "october", "november",
     "december"), start=1)}
_DATE_MONTHS.update({name[:3]: index
                     for name, index in list(_DATE_MONTHS.items())})
_DATE_MONTHS["sept"] = 9
_DATE_MONTH_ALT = "|".join(sorted(_DATE_MONTHS, key=len, reverse=True))
_ISO_DATE_RE = re.compile(
    r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_NUMERIC_DATE_RE = re.compile(
    r"(?<!\d)(\d{1,2})([/.-])(\d{1,2})\2(\d{4})(?!\d)")
_NUMERIC_MD_RE = re.compile(
    r"(?<!\d)(\d{1,2})/((?:1[0-2])|(?:0?[1-9]))(?!\d|/)")
_WRITTEN_DATE_RES = (
    re.compile(
        rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[ -]({_DATE_MONTH_ALT})"
        rf"\.?[ -](\d{{4}})\b", re.IGNORECASE),
    re.compile(
        rf"\b({_DATE_MONTH_ALT})\.?\s+(\d{{1,2}})"
        rf"(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.IGNORECASE),
    re.compile(
        rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[ -]({_DATE_MONTH_ALT})"
        rf"\.?(?!\s*\d{{4}})\b", re.IGNORECASE),
    re.compile(
        rf"\b({_DATE_MONTH_ALT})\.?\s+(\d{{1,2}})"
        rf"(?:st|nd|rd|th)?(?!\s*,?\s*\d{{4}})\b",
        re.IGNORECASE),
)


def _date_canonical_tokens(year, month, day):
    """(full, month-day) canonicals for a real date, else ()."""
    import datetime  # noqa: PLC0415

    try:
        datetime.date(year or 2000, month, day)
    except ValueError:
        return ()
    tokens = [f"datemd{month:02d}{day:02d}"]
    if year:
        tokens.insert(0, f"date{year:04d}{month:02d}{day:02d}")
    return tuple(tokens)


def _date_prefilter_forms(term: str) -> list[str]:
    """Date spellings of a date canonical for the prefilter."""
    match = re.fullmatch(r"date(\d{4})(\d{2})(\d{2})", term)
    md_match = re.fullmatch(r"datemd(\d{2})(\d{2})", term)
    if not match and not md_match:
        return []
    if match:
        year, month, day = (int(match.group(i)) for i in (1, 2, 3))
    else:
        year = None
        month, day = int(md_match.group(1)), int(md_match.group(2))
    month_name = (
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November",
        "December")[month - 1]
    forms = [f"{day}/{month}", f"{day:02d}/{month:02d}",
             f"{day} {month_name}", f"{day} {month_name[:3]}",
             f"{month_name} {day}", f"{month_name[:3]} {day}",
             f"{day}-{month_name[:3]}"]
    if year:
        forms += [
            f"{day}/{month}/{year}", f"{day:02d}/{month:02d}/{year}",
            f"{day}-{month}-{year}", f"{day:02d}-{month:02d}-{year}",
            f"{day}.{month}.{year}",
            f"{year}-{month:02d}-{day:02d}",
            f"{day} {month_name} {year}",
            f"{day} {month_name[:3]} {year}",
            f"{month_name} {day}, {year}",
            f"{month_name} {day} {year}",
            f"{month_name[:3]} {day} {year}",
            f"{day}-{month_name[:3]}-{year}",
        ]
    return forms


def _phrase_canonicals(  # noqa: PLR0912, PLR0915 — amount/time/phone/period shapes
        text: str) -> list[tuple[str, set[str]]]:
    """(canonical token, source terms) per amount/time phrase."""
    if not text:
        return []
    out: list[tuple[str, set[str]]] = []
    lowered = text.casefold()
    if any(word in lowered for word in
           ("lakh", "crore", "hundred", "thousand", "million",
            "billion", "dozen")):
        for match in _AMOUNT_PHRASE_RE.finditer(text):
            words = re.split(r"[ -]+", match.group(0).casefold())
            value = _parse_amount_phrase(words)
            if value is not None:
                source = {term for _raw, term
                          in _raw_terms(match.group(0))}
                out.append((str(value), source))
    for match in _AMOUNT_DIGIT_RE.finditer(text):
        scale_word = match.group(2).casefold().rstrip("s")
        value = float(match.group(1)) * _AMOUNT_SCALES[scale_word]
        if value == int(value) and value > 0:
            source = {term for _raw, term
                      in _raw_terms(match.group(0))}
            out.append((str(int(value)), source))
    # P34-EXTRACT-RAG: 5k/1.5k are thousands (5kg is not —
    # the word boundary after k excludes it).
    for match in _K_AMOUNT_RE.finditer(text):
        value = float(match.group(1)) * 1_000
        if value == int(value) and value > 0:
            source = {term for _raw, term
                      in _raw_terms(match.group(0))}
            out.append((str(int(value)), source))
    # P34-EXTRACT-RAG: compound amounts mixing digit and word
    # groups (1 lakh 50 thousand, 2 crore 50 lakh) — adjacent
    # groups with strictly descending scales sum; ascending
    # scales are malformed and emit no compound value.
    groups = list(_AMOUNT_GROUP_RE.finditer(text))
    chain: list = []

    def flush_chain() -> None:
        if len(chain) < 2:
            return
        total = 0.0
        for group in chain:
            coeff = group.group(1).casefold()
            if coeff[0].isdigit():
                number = float(coeff)
            else:
                number = sum(
                    int(_CARDINALS[word])
                    for word in re.split(r"[ -]+", coeff))
            scale = _AMOUNT_SCALES[
                group.group(2).casefold().rstrip("s")]
            total += number * scale
        if total == int(total) and total > 0:
            span = text[chain[0].start():chain[-1].end()]
            source = {term for _raw, term in _raw_terms(span)}
            out.append((str(int(total)), source))

    for group in groups:
        scale = _AMOUNT_SCALES[group.group(2).casefold().rstrip("s")]
        if chain:
            gap = text[chain[-1].end():group.start()]
            last_scale = _AMOUNT_SCALES[
                chain[-1].group(2).casefold().rstrip("s")]
            if not re.fullmatch(r"\s+(?:and\s+)?", gap) \
                    or scale >= last_scale:
                flush_chain()
                chain = []
        chain.append(group)
    flush_chain()
    # P34-EXTRACT-RAG: a grouped Indian mobile number is the
    # bare ten digits (+91/0 trunk and 5-5 grouping are
    # presentation).
    for match in _PHONE_RE.finditer(text):
        digits = "".join(g for g in match.groups() if g)
        source = {term for _raw, term in _raw_terms(match.group(0))}
        out.append((digits, source))
    # P34-EXTRACT-RAG: period phrases are one piece of
    # evidence (fortnight/14 days, p.a./per annum).
    for canonical, pattern in _PERIOD_RES:
        for match in pattern.finditer(text):
            source = {term for _raw, term
                      in _raw_terms(match.group(0))}
            out.append((canonical, source))
    # P35-EXTRACT-RAG: spoken years are the digit year
    # (twenty twenty-six/2026); a plain amount (twenty five)
    # never matches the year shape.
    for match in _SPOKEN_YEAR_RE.finditer(text):
        century = _YEAR_CENTURIES[match.group(1).casefold()]
        rest = re.split(r"[ -]+", match.group(2).casefold())
        if rest == ["hundred"]:
            remainder = 0
        elif rest[0] in ("oh", "zero"):
            remainder = int(_CARDINALS[rest[1]])
        else:
            remainder = sum(int(_CARDINALS[word]) for word in rest)
        source = {term for _raw, term
                  in _raw_terms(match.group(0))}
        out.append((str(century * 100 + remainder), source))
    # P35-EXTRACT-RAG: an STD landline is its subscriber
    # number with the area code stated (011-4155 1234 /
    # 41551234); the national form rides beside it. The
    # separator right after the STD code keeps a grouped
    # mobile (098765 43210) out of this shape.
    for match in _LANDLINE_RE.finditer(text):
        std = match.group(1)
        subscriber = re.sub(r"\D", "", match.group(2))
        if len(std) + len(subscriber) != 10 \
                or not 6 <= len(subscriber) <= 8:
            continue
        source = {term for _raw, term
                  in _raw_terms(match.group(0))}
        out.append((subscriber, source))
        out.append((std + subscriber, source))
    # P35-EXTRACT-RAG: frequency phrases (twice a day / two
    # times daily) — the unit canonical and the bare count
    # both ride, so "thrice" meets "three times daily"
    # while twice-a-day never meets three-times-daily.
    for match in _FREQUENCY_RE.finditer(text):
        count_word = re.split(r"\s+", match.group(1).casefold())[0]
        count = int(count_word) if count_word.isdigit() \
            else _FREQUENCY_COUNTS[count_word]
        unit = match.group(2) or match.group(3)
        source = {term for _raw, term
                  in _raw_terms(match.group(0))}
        if unit:
            unit_code = _FREQUENCY_UNITS[unit.casefold()]
            out.append((f"freq{count}{unit_code}", source))
            if count == 1:
                # Once a day is daily (the period canonical).
                out.append(({
                    "d": "period1d", "w": "period7d",
                    "mo": "period1mo", "y": "period1y",
                }[unit_code], source))
        out.append((f"freq{count}x", source))
    # P35-EXTRACT-RAG: 9 at night / 9 in the evening is
    # 21:00, stated half-day like a meridiem.
    for match in _NIGHT_TIME_RE.finditer(text):
        hour_word = match.group(1).casefold()
        hour = int(hour_word) if hour_word.isdigit() \
            else int(_CARDINALS[hour_word])
        if not 1 <= hour <= 12:
            continue
        minute = int(match.group(2) or 0)
        if minute > 59:
            continue
        phrase = match.group(3).casefold()
        if "morning" in phrase:
            hour24 = hour % 12
        elif "afternoon" in phrase:
            hour24 = hour % 12 + 12
        else:  # at night / in the evening; 12 at night is 0
            hour24 = hour % 12 + 12 if hour != 12 else 0
        source = {term for _raw, term
                  in _raw_terms(match.group(0))}
        out.append((f"time{hour24:02d}{minute:02d}", source))
    # P36-EXTRACT-RAG: durations (half an hour / 30 minutes)
    # and military clock times (0930 hrs / 9:30 am), and
    # spoken half-amounts (one and a half lakh / 150000).
    for match in _DURATION_RE.finditer(text):
        if _MILITARY_TIME_RE.fullmatch(match.group(0).strip()):
            continue  # 0930 hrs is a clock time, not 930 hours
        fraction = (match.group(1) or match.group(2) or "")\
            .casefold()
        if fraction:
            minutes = {"half": 30, "quarter": 15}.get(
                fraction, 45)
        elif match.group(6):
            minutes = 60 if match.group(7).casefold() == "hour" \
                else 1
        else:
            coeff_word = match.group(3).casefold()
            coeff = float(coeff_word) if coeff_word[0].isdigit() \
                else float(int(_CARDINALS[coeff_word]))
            if match.group(4):
                coeff += 0.5
            unit = match.group(5).casefold()
            minutes = coeff * (60 if unit.startswith(
                ("hour", "hr")) else 1)
        if minutes == int(minutes) and minutes > 0:
            source = {term for _raw, term
                      in _raw_terms(match.group(0))}
            out.append((f"dur{int(minutes)}m", source))
    for match in _MILITARY_TIME_RE.finditer(text):
        source = {term for _raw, term
                  in _raw_terms(match.group(0))}
        out.append((
            f"time{match.group(1)}{match.group(2)}", source))
    for match in _HALF_AMOUNT_RE.finditer(text):
        coeff_word = match.group(1).casefold()
        coeff = float(coeff_word) if coeff_word.isdigit() \
            else float(int(_CARDINALS[coeff_word]))
        scale = _AMOUNT_SCALES[
            match.group(2).casefold().rstrip("s")]
        value = (coeff + 0.5) * scale
        if value == int(value) and value > 0:
            source = {term for _raw, term
                      in _raw_terms(match.group(0))}
            out.append((str(int(value)), source))
    # P34-EXTRACT-RAG: spoken clock times (quarter to four,
    # half past three). Without a meridiem the phrase is
    # genuinely ambiguous, so both canonicals ride; with one
    # (pm / in the afternoon) only the stated half-day does.
    if "past" in lowered or " to " in lowered:
        offsets = {"half": 30, "quarter": 15, "five": 5,
                   "ten": 10, "twenty": 20, "twenty-five": 25,
                   "twenty five": 25}
        for match in _SPOKEN_TIME_RE.finditer(text):
            offset = offsets[match.group(1).casefold()]
            hour_word = match.group(3).casefold()
            # P35-EXTRACT-RAG: noon/midnight state the
            # half-day themselves (quarter past noon).
            if hour_word in ("noon", "midnight"):
                hour = 12 if hour_word == "noon" else 0
                bases = [hour]
                source = {term for _raw, term
                          in _raw_terms(match.group(0))}
                minutes = (hour * 60 + (
                    offset
                    if match.group(2).casefold() == "past"
                    else -offset)) % (24 * 60)
                out.append((
                    f"time{minutes // 60:02d}{minutes % 60:02d}",
                    source))
                continue
            hour = int(hour_word) if hour_word.isdigit() \
                else int(_CARDINALS[hour_word])
            if not 1 <= hour <= 12:
                continue
            meridiem = (match.group(4) or "").casefold()
            afternoon = meridiem.startswith("p") or \
                "afternoon" in meridiem or "evening" in meridiem
            morning = meridiem.startswith("a") or \
                "morning" in meridiem
            bases = []
            if afternoon:
                bases = [hour % 12 + 12]
            elif morning:
                bases = [hour % 12]
            else:
                bases = [hour % 12, hour % 12 + 12]
            source = {term for _raw, term
                      in _raw_terms(match.group(0))}
            for base in bases:
                minutes = base * 60 + (
                    offset if match.group(2).casefold() == "past"
                    else -offset)
                minutes %= 24 * 60
                out.append((
                    f"time{minutes // 60:02d}{minutes % 60:02d}",
                    source))
    if ":" in text or "am" in lowered or "pm" in lowered \
            or "noon" in lowered or "midnight" in lowered:
        for match in _TIME_RE.finditer(text):
            if match.group(9):
                hour, minute = (12, 0) if match.group(
                    9).casefold() == "noon" else (0, 0)
            elif match.group(1) is not None or \
                    match.group(4) is not None:
                hour = int(match.group(1) or match.group(4))
                minute = int(match.group(2) or match.group(5))
                meridiem = match.group(3)
                if meridiem:
                    if not 1 <= hour <= 12:
                        continue
                    hour = hour % 12 + (
                        12 if meridiem.casefold() == "p" else 0)
                elif hour == 24 and minute == 0:
                    hour = 0
                elif hour > 23:
                    continue
            else:
                hour = int(match.group(6))
                minute = int(match.group(7) or 0)
                if not 1 <= hour <= 12:
                    continue
                hour = hour % 12 + (
                    12 if match.group(8).casefold() == "p" else 0)
            if minute > 59:
                continue
            source = {term for _raw, term
                      in _raw_terms(match.group(0))}
            out.append((f"time{hour:02d}{minute:02d}", source))
    # P38-EXTRACT-RAG: calendar dates (see _DATE_MONTHS).
    if any(ch.isdigit() for ch in text):
        def emit_date(year, month, day, span):
            source = {term for _raw, term in _raw_terms(span)}
            for canonical in _date_canonical_tokens(
                    year, month, day):
                out.append((canonical, source))

        for match in _ISO_DATE_RE.finditer(text):
            emit_date(int(match.group(1)), int(match.group(2)),
                      int(match.group(3)), match.group(0))
        for match in _NUMERIC_DATE_RE.finditer(text):
            first, second = int(match.group(1)), int(match.group(3))
            if second > 12 and first <= 12:
                month, day = first, second
            else:
                day, month = first, second
            emit_date(int(match.group(4)), month, day,
                      match.group(0))
        for pattern in _WRITTEN_DATE_RES[:2]:
            for found in pattern.finditer(text):
                if pattern is _WRITTEN_DATE_RES[0]:
                    emit_date(
                        int(found.group(3)),
                        _DATE_MONTHS[found.group(2).casefold()],
                        int(found.group(1)), found.group(0))
                else:
                    emit_date(
                        int(found.group(3)),
                        _DATE_MONTHS[found.group(1).casefold()],
                        int(found.group(2)), found.group(0))
        # Year-less spellings only when no full date already
        # covers the span (16/12 inside 16/12/2026 is the
        # full date's month-day, already emitted).
        full_spans = [m.span() for pattern in (
            _ISO_DATE_RE, _NUMERIC_DATE_RE, *_WRITTEN_DATE_RES[:2])
            for m in pattern.finditer(text)]

        def covered(span):
            return any(span[0] >= start and span[1] <= end
                       for start, end in full_spans)

        for match in _NUMERIC_MD_RE.finditer(text):
            if covered(match.span()):
                continue
            first, second = int(match.group(1)), int(match.group(2))
            if second > 12 and first <= 12:
                month, day = first, second
            else:
                day, month = first, second
            emit_date(None, month, day, match.group(0))
        for pattern in _WRITTEN_DATE_RES[2:]:
            for found in pattern.finditer(text):
                if covered(found.span()):
                    continue
                if pattern is _WRITTEN_DATE_RES[2]:
                    emit_date(
                        None,
                        _DATE_MONTHS[found.group(2).casefold()],
                        int(found.group(1)), found.group(0))
                else:
                    emit_date(
                        None,
                        _DATE_MONTHS[found.group(1).casefold()],
                        int(found.group(2)), found.group(0))
    return out


def _english_number(value: int) -> str:
    """105 -> 'one hundred five' (prefilter spelling)."""
    ones = (  # noqa: SIM905 — a word list reads as words
            "zero one two three four five six seven eight nine "
            "ten eleven twelve thirteen fourteen fifteen sixteen "
            "seventeen eighteen nineteen").split()  # noqa: SIM905
    tens = ("", "", "twenty", "thirty", "forty", "fifty",
            "sixty", "seventy", "eighty", "ninety")

    def under_thousand(number: int) -> str:
        parts = []
        if number >= 100:
            parts.append(f"{ones[number // 100]} hundred")
            number %= 100
        if number >= 20:
            parts.append(tens[number // 10] + (
                f" {ones[number % 10]}" if number % 10 else ""))
        elif number:
            parts.append(ones[number])
        return " ".join(parts)

    parts = []
    for scale, name in ((1_000_000_000, "billion"),
                        (1_000_000, "million"),
                        (1_000, "thousand")):
        if value >= scale:
            parts.append(f"{under_thousand(value // scale)} {name}")
            value %= scale
    if value:
        parts.append(under_thousand(value))
    return " ".join(parts) or "zero"


def _digit_phrase_forms(term: str) -> list[str]:  # noqa: PLR0912, PLR0915 — one branch per spelling family
    """Phrase spellings of a digit term for the prefilter:
    105 -> one hundred five; 500000 -> 5 lakh / five lakh."""
    if not term.isdigit() or term.startswith("0"):
        return []
    value = int(term)
    forms = []
    if 100 <= value < 1_000_000_000_000:
        english = _english_number(value)
        forms.append(english)
        if " hundred " in english:
            forms.append(english.replace(
                " hundred ", " hundred and ", 1))
    for scale, name in ((10_000_000, "crore"), (100_000, "lakh")):
        if value >= scale and value % scale == 0 \
                and value // scale < 1000:
            quotient = value // scale
            forms.append(f"{quotient} {name}")
            forms.append(f"{_english_number(quotient)} {name}")
        elif value >= scale // 10 and value % (scale // 10) == 0 \
                and value < scale * 100:
            forms.append(f"{value / scale:g} {name}")
    # P34-EXTRACT-RAG: digit-scale spellings (1 billion,
    # 1.5 million), the k spelling (5k, 1.5k), the compound
    # Indian spelling (1 lakh 50 thousand) and grouped phone
    # spellings of a ten-digit mobile number.
    for scale, name in ((1_000, "thousand"), (1_000_000, "million"),
                        (1_000_000_000, "billion"),
                        (1_000_000_000_000, "trillion")):
        if value >= scale and value % scale == 0 \
                and value // scale < 1000:
            forms.append(f"{value // scale} {name}")
        elif value >= scale // 10 and value % (scale // 10) == 0 \
                and value < scale * 100:
            forms.append(f"{value / scale:g} {name}")
    if value >= 1_000 and value % 100 == 0 and value < 10_000_000:
        forms.append(f"{value / 1_000:g}k")
    if value >= 100_000 and value % 1_000 == 0:
        remainder = value
        parts = []
        for scale, name in ((10_000_000, "crore"),
                            (100_000, "lakh"), (1_000, "thousand")):
            if remainder >= scale:
                parts.append(f"{remainder // scale} {name}")
                remainder %= scale
        if len(parts) >= 2 and remainder == 0:
            forms.append(" ".join(parts))
    if len(term) == 10 and term[0] in "6789":
        forms += [f"{term[:5]} {term[5:]}",
                  f"{term[:5]}-{term[5:]}",
                  f"+91 {term[:5]} {term[5:]}",
                  f"+91-{term[:5]}-{term[5:]}",
                  f"0{term[:5]} {term[5:]}",
                  # P36-EXTRACT-RAG: glued trunk/country code.
                  f"0{term}", f"+91{term}"]
    # P35-EXTRACT-RAG: spoken-year spellings of a year-shaped
    # digit term (2026 -> twenty twenty-six), grouped
    # subscriber spellings of a 6-8 digit landline number,
    # and STD spellings of a national landline number.
    if 1000 <= value <= 2099:
        century, remainder = value // 100, value % 100
        century_word = _english_number(century)
        if remainder == 0:
            forms.append(f"{century_word} hundred")
        elif remainder < 10:
            forms.append(
                f"{century_word} oh {_english_number(remainder)}")
        else:
            rest = _english_number(remainder)
            forms.append(f"{century_word} {rest}")
            forms.append(f"{century_word} {rest.replace(' ', '-')}")
    if 6 <= len(term) <= 8:
        split = len(term) // 2
        forms += [f"{term[:split]} {term[split:]}",
                  f"{term[:split]}-{term[split:]}"]
        if len(term) == 7:
            forms += [f"{term[:3]} {term[3:]}",
                      f"{term[:4]} {term[4:]}"]
    # P36-EXTRACT-RAG: spoken half-amount spelling
    # (150000 -> one and a half lakh).
    for scale, name in ((1_000, "thousand"),
                        (100_000, "lakh"),
                        (1_000_000, "million"),
                        (10_000_000, "crore")):
        quotient = value / scale
        if quotient == int(quotient) + 0.5 \
                and 1 <= int(quotient) <= 20:
            forms.append(
                f"{_english_number(int(quotient))} "
                f"and a half {name}")
    if len(term) == 10 and term[0] not in "6789":
        for std_len in (2, 3, 4):
            std, subscriber = term[:std_len], term[std_len:]
            forms += [f"0{std} {subscriber}",
                      f"0{std}-{subscriber}",
                      f"+91 {std} {subscriber}"]
    return forms


def _time_prefilter_forms(term: str) -> list[str]:
    """Clock spellings of a timeHHMM canonical for the prefilter."""
    match = re.fullmatch(r"time(\d{2})(\d{2})", term)
    if not match:
        return []
    hour, minute = int(match.group(1)), int(match.group(2))
    hour12 = hour % 12 or 12
    meridiem = "pm" if hour >= 12 else "am"
    forms = [f"{hour:02d}:{minute:02d}", f"{hour}:{minute:02d}",
             f"{hour12}:{minute:02d} {meridiem}",
             f"{hour12}:{minute:02d} {meridiem.upper()}",
             f"{hour12}:{minute:02d}{meridiem}"]
    if minute == 0:
        forms += [f"{hour12} {meridiem}",
                  f"{hour12} {meridiem.upper()}",
                  f"{hour12}{meridiem}"]
    # P34-EXTRACT-RAG: dotted and spoken spellings (3.30 pm,
    # half past three, quarter to four).
    forms.append(f"{hour12}.{minute:02d} {meridiem}")
    hour_words = ("twelve", "one", "two", "three", "four", "five",
                  "six", "seven", "eight", "nine", "ten",
                  "eleven", "twelve")
    spoken = {5: "five past", 10: "ten past", 15: "quarter past",
              20: "twenty past", 25: "twenty-five past",
              30: "half past"}
    if minute in spoken:
        forms.append(f"{spoken[minute]} {hour_words[hour12]}")
        forms.append(
            f"{spoken[minute].capitalize()} {hour_words[hour12]}")
    to_spoken = {35: "twenty-five to", 40: "twenty to",
                 45: "quarter to", 50: "ten to", 55: "five to"}
    if minute in to_spoken:
        next_hour = hour12 % 12 + 1
        forms.append(f"{to_spoken[minute]} {hour_words[next_hour]}")
        forms.append(
            f"{to_spoken[minute].capitalize()} "
            f"{hour_words[next_hour]}")
    if (hour, minute) == (12, 0):
        forms.append("noon")
    if (hour, minute) == (0, 0):
        forms += ["midnight", "24:00"]
    # P35-EXTRACT-RAG: night/evening and noon/midnight
    # spoken spellings (9 at night, quarter past noon).
    if minute == 0 and hour >= 17:
        forms += [f"{hour12} at night",
                  f"{hour12} in the evening"]
    # P36-EXTRACT-RAG: military spellings (0930 hrs).
    forms += [f"{hour:02d}{minute:02d} hrs",
              f"{hour:02d}{minute:02d} hours"]
    forms += {
        (12, 15): ["quarter past noon"],
        (12, 30): ["half past noon"],
        (11, 45): ["quarter to noon"],
        (0, 15): ["quarter past midnight"],
        (0, 30): ["half past midnight"],
        (23, 45): ["quarter to midnight"],
    }.get((hour, minute), [])
    return forms


def tokenize(text: str) -> list[str]:  # noqa: PLR0912 — one branch per token family
    """Case-folded Unicode word tokens, stopwords removed.

    Spaceless-script runs (CJK, Thai, Lao, Khmer, Myanmar, Yi,
    Javanese, Balinese) expand to character/cluster n-grams so
    substring word search works without a dictionary segmenter;
    camelCase identifiers also emit their parts (whole kept),
    and separator compounds emit their joined form (parts kept,
    P29-EXTRACT-RAG)."""
    return _tokenize(text, _prepare(text) if text else "")


def _tokenize(text: str, prepared: str) -> list[str]:  # noqa: PLR0912 — one branch per token family
    """tokenize with ``_prepare(text)`` already computed (FIX24).

    The raw-terms, compounds and space-compounds passes each
    prepared the identical text; they now share one preparation.
    Gates and the hyphen/phrase passes still read the original
    text, exactly as before.
    """
    tokens: list[str] = []
    for raw, term in _raw_terms(text, prepared):
        tokens.extend(_expand_token(term))
        for variant in _variant_group(raw, term):
            if variant != term:
                tokens.append(variant)
        if raw != term:  # only cased/accented tokens can be camelCase
            for part in _camel_parts(raw):
                if part != term:
                    tokens.append(part)
    for joined, _parts in _compounds(text, prepared):
        tokens.append(joined)
    # P32-EXTRACT-RAG: known space compounds emit their joined
    # form beside the parts (web site -> website), so either
    # spelling meets either document spelling.
    for joined, _parts in _space_compounds(text, prepared):
        tokens.append(joined)
    # P31-EXTRACT-RAG: a word broken across lines by PDF/print
    # hyphenation (exam-\nple) is one word; the fragments above
    # stay searchable, and the joined form is emitted beside
    # them. A capital continuation is a compound split across
    # lines (New-\nYork), not hyphenation, and does not join.
    if "-\n" in text or "- \n" in text or "\u00ad\n" in text:
        for match in re.finditer(
                r"([^\W_]{2,})[-\u00ad][ \t]*\n[ \t]*"
                r"([^\W_]{2,})", text):
            head, tail = match.group(1), match.group(2)
            if not tail[0].islower() or not head[-1].isalpha():
                continue
            joined = _fold_token(head + tail)
            if joined and joined not in _STOPWORDS:
                tokens.append(joined)
    # P33-EXTRACT-RAG: amount/clock-time canonicals ride beside
    # the phrase terms (five lakh -> 500000, 3 pm -> time1500).
    seen_tokens = set(tokens)
    for canonical, _source in _phrase_canonicals(text):
        if canonical not in seen_tokens:
            tokens.append(canonical)
            seen_tokens.add(canonical)
    return [t for t in tokens if t and t not in _STOPWORDS]


def count_words(text: str) -> int:
    """Word count that does not call a Thai/CJK article one word.

    Whitespace tokens of spaced scripts count 1 each, exactly as
    ``len(text.split())`` always did. A spaceless/CJK run counts
    roughly one word per two clusters/characters (a Thai or CJK
    word averages about two syllables/characters), and Tibetan
    counts its tsheg-separated syllables the same way. This is an
    estimate for reading time and extraction thresholds — stated
    as such, never a claim of dictionary segmentation.
    """
    total = 0
    for token in (text or "").split():
        units = 0
        other = False
        run: list[str] = []
        for ch in token:
            cls = _char_class(ch)
            if cls == "spaceless":
                run.append(ch)
                continue
            if run:
                units += len(_clusters("".join(run)))
                run = []
            if cls == "cjk":
                units += 1
            elif "\u0f00" <= ch <= "\u0fff":  # Tibetan: tsheg syllables
                if ch == "\u0f0b":
                    units += 1
            elif ch.isalnum():
                other = True
        if run:
            units += len(_clusters("".join(run)))
        if units:
            total += max(1, (units + 1) // 2) + (1 if other else 0)
        else:
            total += 1
    return total


# Abbreviations whose period does not end a sentence (P21-EXTRACT).
_SENTENCE_ABBREVS = frozenset({
    "dr", "mr", "mrs", "ms", "prof", "sr", "jr", "st", "vs", "etc",
    "approx", "fig", "no", "vol", "pp", "ed", "al", "jan", "feb",
    "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov",
    "dec", "e.g", "i.e", "u.s", "u.k", "d.c",
})
# P26-EXTRACT-RAG: sentence terminators beyond [.!?]. CJK 。！？
# need no following space (there is none); Hindi danda ।/॥,
# Armenian ։, Ethiopic ።, Myanmar ။ and Khmer ។ end sentences in
# spaced text and require the space, like a period. Without these,
# a Hindi or Japanese article was one giant "sentence" for
# sentence-mode chunking and citation quotes.
_SENTENCE_END_RE = re.compile(
    r"[.!?]+[\"')\]]*\s+"
    r"|[\u3002\uff01\uff1f]+[\"'\u300d\u300f\uff09)]*\s*"
    r"|[\u0964\u0965\u0589\u1362\u104b\u17d4]+[\"')\]]*\s+")


def split_sentences(text: str) -> list[str]:
    """Sentences of *text*, abbreviation-aware.

    A naive ``(?<=[.!?])\\s+`` split turns "Dr. Smith" and
    "Washington D.C. He" into fragments, which then chunk and quote
    as if they were sentences. A period after a known abbreviation,
    a single-letter initial, or a dotted acronym does not split.
    CJK and danda terminators split too (P26).
    """
    text = (text or "").strip()
    if not text:
        return []
    sentences, start = [], 0
    for match in _SENTENCE_END_RE.finditer(text):
        # P24-EXTRACT-RAG: only the last word before the boundary
        # is consulted; slicing from `start` made abbreviation-
        # dense text ("Dr. Dr. Dr. ..." — start never advances)
        # quadratic: 80k chars took ~16 s in chunking/quotes.
        before = text[max(start, match.start() - 64):match.start()]
        word = before.rsplit(None, 1)[-1].strip("\"'([{") if before.split() else ""
        lowered = word.casefold().rstrip(".")
        if match.group(0).startswith(".") and (
                lowered in _SENTENCE_ABBREVS
                or (len(word) == 1 and word.isalpha())
                or re.fullmatch(r"(?:[A-Za-z]\.)+", word)):
            continue
        sentences.append(text[start:match.end()].strip())
        start = match.end()
    tail = text[start:].strip()
    if tail:
        sentences.append(tail)
    return [s for s in sentences if s]


def _coverage_query(query: str) -> dict[str, Any]:
    """The query side of coverage, computed once (FIX24-SPEED).

    ``best_quote`` scores every sentence of a chunk against one query;
    the old shape re-tokenized the query and rebuilt its compounds,
    variant groups and phrase canonicals for every sentence (seven
    ``_prepare`` passes per sentence). Every field here is exactly
    what ``query_term_coverage`` computed inline; the per-text half
    below consumes them unchanged.
    """
    prepared = _prepare(query) if query else ""
    query_tokens = list(dict.fromkeys(_tokenize(query, prepared)))
    # P29-EXTRACT-RAG: a compound and its parts are one piece of
    # evidence, not three terms — "well-known" against a
    # "wellknown" chunk (or the reverse) is fully covered, while
    # counting parts+joined graded it 1/3.
    compounds = _compounds(query, prepared)
    # P32-EXTRACT-RAG: space compounds are the same evidence
    # shape (well known against a wellknown chunk).
    compounds = compounds + [
        (joined, [p for p in parts if p not in _STOPWORDS])
        for joined, parts in _space_compounds(query, prepared)]
    # P30/P31-EXTRACT-RAG: variant spellings (digraph, inflection,
    # ordinal) are one piece of evidence, not extra terms —
    # "mueller report" against a "Müller report" chunk is fully
    # covered, and "purple widgets" against a teal-widgets chunk
    # is still only half covered (the widget variant must not
    # inflate either side of the fraction).
    raw_terms = _raw_terms(query, prepared)
    groups = [_variant_group(raw, term) for raw, term in raw_terms]
    # P33-EXTRACT-RAG: an amount/clock-time phrase is one piece
    # of evidence — its canonical in the text covers the phrase
    # terms, and the canonical itself is not an extra term.
    canonicals = _phrase_canonicals(query)
    return {
        "query_tokens": query_tokens,
        "terms": set(query_tokens),
        "compounds": compounds,
        "joined_forms": {joined for joined, parts in compounds if parts},
        "raw_terms": raw_terms,
        "groups": groups,
        "variant_only": (set().union(*groups) - {
            term for _raw, term in raw_terms} if groups else set()),
        "canonicals": canonicals,
        "canonical_tokens": {canonical for canonical, _s in canonicals},
    }


def _coverage_of(prepared: dict[str, Any], text: str) -> float:
    """Coverage of one *text* against a ``_coverage_query`` prep."""
    terms = prepared["terms"]
    if not terms:
        return 1.0
    if not text:
        return 0.0
    present = set(tokenize(text))
    covered = terms & present
    compounds = prepared["compounds"]
    joined_forms = prepared["joined_forms"]
    for joined, parts in compounds:
        if joined in present:
            covered.update(part for part in parts if part in terms)
    raw_terms = prepared["raw_terms"]
    groups = prepared["groups"]
    for (_raw, term), group in zip(raw_terms, groups, strict=True):
        if group & present:
            covered.add(term)
    covered_source: set[str] = set()
    for canonical, source in prepared["canonicals"]:
        if canonical in present:
            covered_source.update(source)
    covered.update(covered_source & terms)
    effective = (terms - joined_forms - prepared["variant_only"]
                 - prepared["canonical_tokens"])
    if not effective:
        effective = terms - prepared["variant_only"] or terms
    if len(effective) > 1 and "".join(
            t for t in prepared["query_tokens"]
            if t in effective) in present:
        covered.update(effective)
    score = len(covered & effective) / len(effective)
    if groups and any(len(group) > 1 for group in groups):
        group_score = sum(
            1 for (_raw, term), group in zip(
                raw_terms, groups, strict=True)
            if group & present or term in covered_source) / len(groups)
        # The group fraction is the honest one when variants are
        # in play; the compound score above can still win for a
        # joined-compound match the groups cannot see.
        score = max(min(score, group_score)
                    if not joined_forms & present else score,
                    group_score)
    return score


def query_term_coverage(query: str, text: str) -> float:
    """Fraction of the query's distinct content terms present in *text*.

    OPT-4 (D-OPT4-5): the keyword-overlap floor for a "strong" grade.
    The hybrid score's keyword component is BM25 max-normalised per
    call, so ANY single-term match scores ``kw_norm = 1.0`` and maxes
    the 0.4 keyword component — a query sharing one generic term with
    an unrelated document ("zebra-striped quantum widgets" vs teal
    widgets: only "widgets" matches) still clears the "strong" bar.
    Coverage asks the stricter question: how much of the query does
    the top evidence actually cover? Terms are the same ``tokenize``
    content terms BM25 uses. A query with no content terms
    (stopwords-only) has nothing to evidence: returns 1.0 so the
    caller grades it by score alone (the floor is skipped, not
    failed). An empty text covers 0.0.
    """
    return _coverage_of(_coverage_query(query), text)


# OPT-4 (D-OPT4-5): "strong" requires the top evidence to cover a
# STRICT majority of the query's content terms. Measured on the H2
# fixture (probe-grade.py): zebra 0.25, zebra/purple widgets,
# photosynthesis carbon, foxes in winter 0.50 -> weak; teal widgets
# revenue 0.67, teal widgets / photosynthesis / red foxes 1.00 ->
# strong. >= 0.5 was rejected: it leaves "purple widgets" grading
# strong on a teal-widgets document (the exact H2 miscalibration).
GRADE_MIN_COVERAGE = 0.5


def bm25_scores(
    query: str,
    documents: list[str],
    tokenized: list[list[str] | None] | None = None,
) -> list[float]:
    """Standard BM25 scores, one per document, in input order.

    IDF is computed from the candidate corpus itself (``log(1 +
    (N - df + 0.5) / (df + 0.5))``), so scores are comparable within a
    retrieval call but not across calls — which is all reranking needs.

    P4-G3: ``tokenized`` optionally supplies pre-tokenized documents
    (aligned with ``documents``; a None entry is tokenized here) so a
    caller scoring the same pool through several signals tokenizes
    each document once. Scores are identical either way.
    """
    query_terms = tokenize(query)
    if not query_terms or not documents:
        return [0.0] * len(documents)
    if tokenized is None:
        tokenized = [tokenize(d) for d in documents]
    else:
        tokenized = [
            toks if toks is not None else tokenize(d)
            for toks, d in zip(tokenized, documents, strict=True)
        ]
    n = len(documents)
    doc_lens = [len(t) for t in tokenized]
    avg_len = sum(doc_lens) / n if n else 0.0
    # P12-PERF: only query terms are ever scored, so df/tf count only
    # those instead of the full vocabulary of every document. The
    # counts (and therefore the scores) are identical; measured ~2x
    # faster at pool sizes 500-2,000 on realistic-vocabulary text.
    wanted = set(query_terms)
    df: dict[str, int] = dict.fromkeys(wanted, 0)
    tfs: list[dict[str, int]] = []
    for toks in tokenized:
        tf: dict[str, int] = {}
        for t in toks:
            if t in wanted:
                tf[t] = tf.get(t, 0) + 1
        for term in tf:
            df[term] += 1
        tfs.append(tf)
    idf = {term: math.log(1.0 + (n - df[term] + 0.5) / (df[term] + 0.5))
           for term in wanted}
    scores: list[float] = []
    for tf, doc_len in zip(tfs, doc_lens):
        norm = 1.0 - BM25_B + BM25_B * (doc_len / avg_len) if avg_len else 1.0
        total = 0.0
        for term in dict.fromkeys(query_terms):
            f = tf.get(term)
            if not f:
                continue
            total += idf[term] * (f * (BM25_K1 + 1.0)) / (f + BM25_K1 * norm)
        scores.append(total)
    return scores


def _candidate_key(c: dict[str, Any]) -> str:
    if c.get("id"):
        return str(c["id"])
    return f"{c.get('file_id', '')}:{c.get('chunk_index', '')}"


def rrf_fuse(
    vector_ranked: list[dict[str, Any]],
    keyword_ranked: list[dict[str, Any]],
    k: int = RRF_K,
) -> list[dict[str, Any]]:
    """Reciprocal Rank Fusion of two rankings.

    Each candidate gets ``sum(1 / (k + rank))`` over the rankings it
    appears in (rank is 1-based). The merged candidate keeps the
    ``vector_score``/``keyword_score`` of whichever ranking supplied
    it, and ``source`` records whether it came from one or both.
    """
    fused: dict[str, dict[str, Any]] = {}
    for ranked, source in ((vector_ranked, "vector"), (keyword_ranked, "keyword")):
        seen: set[str] = set()
        for rank, cand in enumerate(ranked, start=1):
            key = _candidate_key(cand)
            if key in seen:
                # P21-EXTRACT: the same chunk listed twice in one
                # ranking (pool overlap) must not earn RRF twice.
                continue
            seen.add(key)
            entry = fused.setdefault(key, dict(cand))
            entry["score"] = entry.get("score", 0.0) + 1.0 / (k + rank)
            prev = entry.get("source")
            entry["source"] = source if prev is None or prev == source else "both"
    out = sorted(fused.values(), key=lambda c: c["score"], reverse=True)
    return out


def rerank(
    query: str,
    candidates: list[dict[str, Any]],
    tokenized: list[list[str] | None] | None = None,
    citations: bool = True,
    citation_limit: int | None = None,
) -> list[dict[str, Any]]:
    """Rerank fused candidates by a vector + BM25 blend.

    ``vector_score`` is an L2 distance, converted to a similarity
    (``1 / (1 + distance)``) which is already bounded in (0, 1], so it
    is used raw — min-max normalising it would turn any small distance
    gap into a full 0-to-1 gap and let the vector side always win.
    BM25 is unbounded, so it is normalised by the max BM25 in the set.
    The blend is 0.6 vector / 0.4 keyword: semantic closeness leads,
    exact-term evidence breaks ties and rescues literal matches.
    Returns candidates in final order, each with ``score`` (the
    blend), ``keyword_score`` and a ``citation``.
    """
    if not candidates:
        return []
    texts = [c.get("text", "") for c in candidates]
    kw = bm25_scores(query, texts, tokenized=tokenized)
    # P30-EXTRACT-RAG: a distance is a finite non-negative
    # number; a corrupt -1 crashed the rerank outright and a
    # NaN silently poisoned every score it touched.
    vec_sim = [
        (1.0 / (1.0 + c["vector_score"]))
        if isinstance(c.get("vector_score"), (int, float))
        and not isinstance(c.get("vector_score"), bool)
        and math.isfinite(c["vector_score"])
        and c["vector_score"] >= 0 else None
        for c in candidates
    ]
    kw_max = max(kw) if kw else 0.0
    kw_n = [(s / kw_max) if kw_max > 0 else 0.0 for s in kw]
    vec_n = [s if s is not None else 0.0 for s in vec_sim]
    out = []
    for cand, kw_s, vec_s, kw_norm, vec_norm in zip(
        candidates, kw, vec_sim, kw_n, vec_n
    ):
        merged = dict(cand)
        merged["keyword_score"] = kw_s
        merged["vector_score"] = vec_s
        merged["score"] = (
            RERANK_VECTOR_WEIGHT * vec_norm + RERANK_KEYWORD_WEIGHT * kw_norm
        )
        out.append(merged)
    out.sort(key=lambda c: c["score"], reverse=True)
    # P4-G3: memory recall reads only the blend score; building a
    # citation dict (excerpt slice) for every fused candidate is
    # wasted work there. RAG keeps citations (the default).
    # FIX24-SPEED: citations are built after the sort, and only for
    # the first ``citation_limit`` rows when the caller will slice
    # to top_k anyway (hybrid_rank) — best_quote per candidate was
    # the dominant cost of a 100-candidate rerank whose caller kept
    # five. Score/order are untouched (citation never fed either);
    # rows past the limit simply carry no citation, and direct
    # rerank callers (no limit) get citations on every row as before.
    if citations:
        limit = len(out) if citation_limit is None else max(
            0, citation_limit)
        for merged in out[:limit]:
            merged["citation"] = make_citation(merged, query=query)
    return out


def _folded_term_hits(query: str, text: str) -> list[int]:
    """Origin offsets of query terms in *text*, accent-folded.

    P23-RAG-EXTRACT: search the folded text (accents stripped the
    way BM25 folds them), mapping each folded char back to its
    origin, so "resume" finds "résumé" (composed or decomposed).
    """
    folded_chars: list[str] = []
    origins: list[int] = []
    for i, ch in enumerate(text):
        if "\u0300" <= ch <= "\u036f" or ch in ("\u200c", "\u200d"):
            continue  # decomposed accent / joiner; base letter folded
        for folded_ch in _fold_token(ch):
            folded_chars.append(folded_ch)
            origins.append(i)
    folded = "".join(folded_chars)
    hits = []
    for term in tokenize(query):
        at = folded.find(term)
        if at >= 0:
            hits.append(origins[at])
    return hits


def best_quote(query: str, text: str) -> str:
    """Verbatim sentence of *text* covering the most query terms.

    P8-MEM-1 quote-backed citations: the quote is always an exact
    substring of the chunk (never paraphrased); ties keep the first
    sentence; no coverage falls back to the first sentence.
    P21-EXTRACT: abbreviation-aware sentences, and a sentence longer
    than the quote cap is windowed around the evidence term instead
    of truncated to its first 500 chars (which could cut the very
    words the citation is meant to prove).
    """
    sentences = split_sentences(text or "")
    if not sentences:
        return (text or "")[:200]
    best, best_cov = sentences[0], -1.0
    # FIX24-SPEED: prepare the query once for all sentences (the
    # per-sentence query_term_coverage rebuilt it every time), and
    # stop at full coverage — ties keep the first sentence, and no
    # later sentence can beat 1.0, so the winner is already final.
    prepared = _coverage_query(query) if query else None
    for sentence in sentences:
        cov = _coverage_of(prepared, sentence) if prepared else 0.0
        if cov > best_cov:
            best, best_cov = sentence, cov
            if best_cov >= 1.0:
                break
    if len(best) <= 500:
        return best
    hits = _folded_term_hits(query, best)
    if not hits:
        return best[:500]
    centre = min(hits)
    start = max(0, centre - 200)
    if start:
        space = best.find(" ", start, centre)
        if space >= 0:
            start = space + 1
    end = min(len(best), start + 500)
    if end < len(best):
        space = best.rfind(" ", centre, end)
        if space > centre:
            end = space
    return best[start:end]


def make_citation(candidate: dict[str, Any],
                  query: str = "") -> dict[str, Any]:
    """Provenance for one retrieved chunk: what to cite, where it came from."""
    text = candidate.get("text", "")
    if not isinstance(text, str):
        text = ""
    # P28-EXTRACT-RAG: offsets are provenance only when they form a
    # real span; None / reversed / negative spans from a stale
    # metadata row claimed a position that does not exist.
    char_start = candidate.get("char_start", -1)
    char_end = candidate.get("char_end", -1)
    # P29-EXTRACT-RAG: bool is an int subclass (True claimed
    # offset 1), and an honest span is exactly the chunk text
    # (rag.py claims verbatim slices) — a span far longer than
    # the chunk cannot be its position in the source.
    if not (isinstance(char_start, int)
            and not isinstance(char_start, bool)
            and isinstance(char_end, int)
            and not isinstance(char_end, bool)
            and 0 <= char_start <= char_end
            and char_end - char_start <= len(text)):
        char_start, char_end = -1, -1
    chunk_index = candidate.get("chunk_index")
    # P30-EXTRACT-RAG: only a real non-negative integer index
    # is provenance; a float/string/dict from a stale row
    # claimed a position that cannot be addressed.
    if not isinstance(chunk_index, int) \
            or isinstance(chunk_index, bool) or chunk_index < 0:
        chunk_index = None

    def _text_field(key: str, default: str = "") -> str:
        value = candidate.get(key)
        return value if isinstance(value, str) else default

    return {
        "file_id": _text_field("file_id"),
        "filename": _text_field("filename"),
        "chunk_index": chunk_index,
        "excerpt": text[:200],
        "quote": best_quote(query, text),
        "section_title": _text_field("section_title"),
        "char_start": char_start,
        "char_end": char_end,
        "source": _text_field("source", "vector"),
    }


def hybrid_rank(  # noqa: PLR0913, PLR0917 — pipeline signature; new args are keyword-only in practice
    query: str,
    vector_candidates: list[dict[str, Any]],
    keyword_candidates: list[dict[str, Any]],
    top_k: int = 5,
    tokenized_by_key: dict[str, list[str]] | None = None,
    citations: bool = True,
) -> list[dict[str, Any]]:
    """Full pipeline: fuse the two rankings, rerank, take top_k.

    ``vector_candidates`` must be in vector-rank order and carry
    ``vector_score`` (L2 distance); ``keyword_candidates`` are the
    same chunk pool (their order is ignored — BM25 is recomputed).
    Candidates missing from one side are still eligible via the other.
    """
    if top_k <= 0 or not query:
        return []
    # Keyword side: rank by BM25, keeping only candidates with a
    # non-zero score, so zero-match chunks do not dilute the fusion.
    # FIX24-SPEED: when the caller did not supply tokenizations,
    # tokenize the keyword pool once here and share it with the
    # rerank pass — bm25_scores tokenized every keyword chunk, then
    # rerank tokenized the fused chunks (the same texts) again.
    # Reuse is keyed by candidate key AND verified against the
    # fused row's exact text, so a duplicate key carrying different
    # text can never borrow another chunk's tokens; vector-only
    # rows get None and tokenize in rerank exactly as before.
    shared: dict[str, tuple[Any, list[str]]] = {}
    if not tokenize(query):
        # Stopwords-only query: both BM25 passes early-return zero
        # scores without tokenizing a single chunk — keep it that
        # way instead of tokenizing the pool for nothing.
        kw_tokenized = [None] * len(keyword_candidates)
    elif tokenized_by_key is not None:
        kw_tokenized = [tokenized_by_key.get(_candidate_key(c))
                        for c in keyword_candidates]
    else:
        kw_tokenized = []
        for cand in keyword_candidates:
            toks = tokenize(cand.get("text", ""))
            kw_tokenized.append(toks)
            shared[_candidate_key(cand)] = (cand.get("text", ""), toks)
    kw_scores = bm25_scores(
        query, [c.get("text", "") for c in keyword_candidates],
        tokenized=kw_tokenized)
    kw_ranked = [
        c for c, s in sorted(
            zip(keyword_candidates, kw_scores), key=lambda p: p[1], reverse=True
        ) if s > 0
    ]
    fused = rrf_fuse(vector_candidates, kw_ranked)
    if not shared and tokenized_by_key is None:
        fused_tokenized = [None] * len(fused)
    elif tokenized_by_key is not None:
        fused_tokenized = [tokenized_by_key.get(_candidate_key(c))
                           for c in fused]
    else:
        fused_tokenized = [
            shared[_candidate_key(c)][1]
            if _candidate_key(c) in shared
            and shared[_candidate_key(c)][0] == c.get("text", "")
            else None
            for c in fused
        ]
    return rerank(
        query, fused, tokenized=fused_tokenized, citations=citations,
        citation_limit=top_k)[:top_k]
