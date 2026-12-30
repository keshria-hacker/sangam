"""
voice/langdetect.py — small local language detector over transcript text
(SG-0684, D-VOICE2-3).

Content-based only: the transcript's words are scored against stopword
lists (plus a few distinctive character markers) for en/fr/de/es/it/pt/nl.
A language is returned only when it has at least 3 distinct stopword
hits and at least a 0.6 share of the total score; otherwise the result is
``language: None`` — "unknown" is reported, never guessed.

This is a heuristic, and it says so: short or ambiguous text, text in a
language outside the seven lists, and code-switched text all come back
unknown. It never reads the filename, MIME type, or any file metadata —
a French transcript in a file named ``audio-en.wav`` still detects ``fr``.
Where the STT engine itself reports a language (faster-whisper
``info.language``, OpenAI verbose-JSON ``language``) the engine's answer
wins; this detector is the fallback for engines that do not report one.
"""
from __future__ import annotations

import re

# Distinctive function words per language. Lists are deliberately
# stopword-only (never content words): a transcript scores on grammar,
# not on topic.
_STOPWORDS: dict[str, frozenset[str]] = {
    "en": frozenset("""
        the and of to in is you that it was for on are as with his they at be
        this have from or one had by but not what all were we when your can
        said there use an each which she do how their if will up other about
        out many then them these so some her would make like him into time
        has look two more go see no way could people my than first been call
        who its now find long down day did get come made may part
        """.split()),
    "fr": frozenset("""
        le la les de des du un une et est dans que qui pour pas plus avec ce
        il sur se ne au aux en on sont par je tu nous vous ils mon ma mes son
        sa ses comme mais ou donc tout tous cette ces aussi bien faire peut
        chez entre sans sous quand alors encore jamais toujours
        """.split()),
    "de": frozenset("""
        der die das und ist von zu den mit sich des auf ein eine als auch es an
        werden aus er hat dass sie nach wird bei einer um am sind noch wie
        einem einen so zum haben nur oder aber vor bis mehr durch man sein
        war ich du wir mein kein schon wenn dann sehr hier war
        """.split()),
    "es": frozenset("""
        el la los las de que y en un una es del se por para con no su al lo
        como pero sus le ya o este porque esta entre cuando muy sin sobre
        hasta hay donde quien desde todo nos durante uno les ni contra eso
        ante ellos esto antes algunos otro otras otra tanto esa estos mucho
        quienes nada muchos cual poco ella estar estas algunas algo nosotros
        """.split()),
    "it": frozenset("""
        il lo la i gli le di che e un una uno per con non da in su sono come
        anche ma o se si questo questa questi queste quello tutto tutti molto
        bene fare essere avere io tu noi voi loro mio mia miei suo sua suoi
        quando dove senza dopo prima tra fra ancora sempre mai
        """.split()),
    "pt": frozenset("""
        o a os as de que e em do da dos das um uma para com por se mais como
        ao ele seu sua seus suas ou mas foi ao esta este isto isso muito bem
        fazer pode ser ter eu tu ele meu minha meus quando onde porque sem
        depois antes entre ainda sempre nunca
        """.split()),
    "nl": frozenset("""
        de het een van ik te dat die in hij niet is op aan met als voor heeft
        er maar om hem dan zou of wat mijn dit zo door over ze zich bij ook
        tot je mij uit daar haar naar heb hoe hebben deze u want nog zal me
        zij nu geen onder ja toch al waren veel doen toen moet ben zonder
        """.split()),
}

# Characters that (in practice) only occur in one of the seven languages.
# Small bonus, never decisive on its own.
_MARKERS: dict[str, tuple[str, ...]] = {
    "de": ("ß", "ä", "ö", "ü"),
    "es": ("ñ", "¿", "¡"),
    "pt": ("ã", "õ"),
    "fr": ("ç",),
}

_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)

MIN_DISTINCT_HITS = 3
MIN_CONFIDENCE = 0.55


def detect_language(text: str) -> dict:
    """Detect the language of ``text``.

    Scoring is inverse-frequency weighted: a word shared by several
    languages (``la`` in fr/es/it) counts ``1 / n_languages`` for each
    of them, while a word unique to one language counts fully — so
    closely related languages are separated by their distinctive
    function words, not by their shared ones. Returns
    ``{language: <code> | None, confidence: float,
    method: "stopwords"}``. ``confidence`` is the winning language's
    share of the total stopword score; it is 0.0 when nothing matches.
    A language is returned only on at least 3 distinct stopword hits
    and a confidence of at least 0.55 — otherwise ``language`` is None
    ("unknown", never guessed).
    """
    words = _WORD_RE.findall((text or "").lower())
    if not words:
        return {"language": None, "confidence": 0.0, "method": "stopwords"}
    # Inverse-frequency weight per word: 1 / (languages containing it).
    langs_of: dict[str, list[str]] = {}
    for word in set(words):
        langs_of[word] = [lang for lang, stops in _STOPWORDS.items() if word in stops]
    scores: dict[str, float] = {lang: 0.0 for lang in _STOPWORDS}
    distinct: dict[str, set[str]] = {lang: set() for lang in _STOPWORDS}
    for word in words:
        langs = langs_of[word]
        if not langs:
            continue
        weight = 1.0 / len(langs)
        for lang in langs:
            scores[lang] += weight
            distinct[lang].add(word)
    lowered = (text or "").lower()
    for lang, markers in _MARKERS.items():
        if any(m in lowered for m in markers):
            scores[lang] = scores.get(lang, 0.0) + 1.5
    total = sum(scores.values())
    if total <= 0:
        return {"language": None, "confidence": 0.0, "method": "stopwords"}
    best = max(scores, key=lambda lang: scores[lang])
    confidence = round(scores[best] / total, 3)
    if len(distinct.get(best, set())) < MIN_DISTINCT_HITS or confidence < MIN_CONFIDENCE:
        return {"language": None, "confidence": confidence, "method": "stopwords"}
    return {"language": best, "confidence": confidence, "method": "stopwords"}
