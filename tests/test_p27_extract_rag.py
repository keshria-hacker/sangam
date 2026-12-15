"""P27-EXTRACT-RAG: marked-script prefilter, shells, decoding, dedupe.

Failing-first fixtures from probing the Phase 26 tree (base 3f3b5b2d):

* The recorded Phase 26 leftover: the $contains prefilter cannot
  spell document forms that insert marks between letters, so a
  vocalised Arabic (كِتَابٌ) or Hebrew (שָׁלוֹם) chunk was never
  prefetched for the unmarked query a user types when any other
  chunk matched literally — BM25 scored it, the pool never saw it.
  The same applied to tatweel (كتــاب), alef/ta-marbuta spellings
  (أحمد, المدرسة), Indic nukta/ZWJ spellings (क़ानून, क्‍षत्रिय) and
  two-folded-letter words with no fragment window (được, náïvé).
* Hebrew final forms (שלום vs שלומ) and Persian/Arabic codepoint
  variants (کتاب vs كتاب) did not fold at all (BM25 0 both ways);
  Arabic presentation forms (ﻛﺘﺎﺏ, ﷲ) were invisible; a soft
  hyphen / zero-width space inside a Latin word (PDF extraction)
  split it in two; circled/subscript digits (①, CO₂) never folded.
* Article/Person/Organization/Movie/Music/Podcast/ItemList/
  Service/Dataset/RealEstate/Discussion JSON-LD shells were
  refused js_only despite publishing their content; JobPosting
  salary, Product rating and Event offers/location were dropped.
* Decoding: spaces around charset= defeated meta/XML sniffing;
  WHATWG labels windows-31j / gb2312 / x-mac-cyrillic decoded as
  cp1252 soup; a UTF-16 body without BOM (or declared utf-16 over
  a UTF-8 body) came in as NUL/CJK soup; utf-7 was honoured.
* Dedupe: a percent-encoded UTF-8 path and the same path raw did
  not dedupe; /a/b and /a-b (likewise /guide.html and
  /guide-html) shared one slug, so the second import silently
  returned the first page.
* Citation char offsets were claimed from a 120-char prefix match
  even when the chunk did not appear verbatim at that offset.

Search/extraction correctness for text already stored — not UI
i18n (held). SSRF/robots paths untouched; no JS rendering faked.
"""
from __future__ import annotations

import json
import re

from backend.hybrid_retrieval import (
    bm25_scores,
    keyword_where_document,
    query_term_coverage,
    tokenize,
)
from backend.ingest_url import (
    charset_from_content_type,
    decode_body,
    normalize_url,
    slug_from_url,
)
from backend.web_extract import ExtractError, extract_html

URL = "https://example.com/page"


def _clause_matches(clause, doc: str) -> bool:
    """Chroma where_document semantics for the clause shapes we
    emit ($contains / $regex under $or), evaluated locally."""
    if clause is None:
        return False
    if "$contains" in clause:
        return clause["$contains"] in doc
    if "$regex" in clause:
        return re.search(clause["$regex"], doc) is not None
    return any(_clause_matches(sub, doc) for sub in clause.get("$or", []))


def _prefetched(query: str, doc: str) -> bool:
    return _clause_matches(keyword_where_document(query), doc)


def _shell(obj: dict) -> str:
    head = (f"<script type='application/ld+json'>"
            f"{json.dumps(obj, ensure_ascii=False)}</script>")
    return (f"<html><head><title>T</title>{head}</head><body>"
            "<div id='root'></div><script src='/app.js'></script>"
            "</body></html>")


# ------------------------------------------- marked-script prefilter

def test_unmarked_query_prefetches_vocalised_arabic():
    doc = "كِتَابٌ جَدِيدٌ على الطاولة في المكتبة"
    assert bm25_scores("كتاب", [doc, "أخرى"])[0] > 0
    assert _prefetched("كتاب", doc)
    # Tatweel-stretched and alef/ta-marbuta spellings too.
    assert _prefetched("كتاب", "كتــاب جديد على الطاولة")
    assert _prefetched("احمد", "أحمد جاء إلى المدرسة اليوم")
    assert _prefetched("المدرسه", "المدرسة كبيرة وجميلة جدا")
    assert _prefetched("مدرسه", "مدرسة القرية قريبة")


def test_marked_query_prefetches_unmarked_arabic_and_vice_versa():
    assert _prefetched("كِتَابٌ", "كتاب جديد على الطاولة")
    assert _prefetched("كتاب", "كِتَابٌ جَدِيدٌ")
    # A different word must not be prefetched by the regex clause.
    assert not _prefetched("كتاب", "قلم جديد على الطاولة")


def test_unmarked_query_prefetches_niqqud_hebrew():
    doc = "שָׁלוֹם עולם טוב ויפה"
    assert bm25_scores("שלום", [doc, "אחר"])[0] > 0
    assert _prefetched("שלום", doc)
    assert _prefetched("שָׁלוֹם", "שלום עולם טוב")
    assert not _prefetched("שלום", "בוקר טוב לכולם")


def test_hebrew_final_forms_fold_both_ways():
    # שלומ (regular מ typed at word end) is the same word as שלום.
    assert tokenize("שלום") == tokenize("שלומ")
    assert bm25_scores("שלומ", ["שלום עולם טוב", "אחר"])[0] > 0
    assert bm25_scores("שלום", ["שלומ עולם טוב", "אחר"])[0] > 0
    assert _prefetched("שלומ", "שלום עולם")
    assert _prefetched("שלום", "שָׁלוֹם עולם")


def test_persian_arabic_codepoint_variants_fold():
    # Persian ک/ی and Arabic ك/ي are the same letters.
    assert bm25_scores("كتاب", ["کتاب جدید روی میز است", "دیگر"])[0] > 0
    assert bm25_scores("کتاب", ["كتاب جديد على الطاولة", "أخرى"])[0] > 0
    assert _prefetched("كتاب", "کتاب جدید روی میز")
    assert _prefetched("کتاب", "كِتَابٌ جَدِيدٌ")


def test_arabic_presentation_forms_fold():
    # Old PDFs store ﻛﺘﺎﺏ / ﷲ presentation forms.
    assert bm25_scores("كتاب", ["ﻛﺘﺎﺏ جديد على الطاولة", "أخرى"])[0] > 0
    assert bm25_scores("الله", ["ﷲ أكبر من كل شيء", "أخرى"])[0] > 0
    assert _prefetched("كتاب", "ﻛﺘﺎﺏ جديد")


def test_indic_nukta_and_joiner_forms_prefetched():
    assert _prefetched("कानून", "क़ानून नया है और लागू है")
    assert _prefetched("क्षत्रिय", "क्‍षत्रिय आया था कल")
    assert _prefetched("क़ानून", "कानून नया है")


def test_two_folded_letter_words_prefetched():
    # P26 leftover: được / náïvé score in BM25 but no $contains
    # variant or fragment window could spell them.
    assert _prefetched("duoc", "được rồi bạn ơi")
    assert _prefetched("naive", "a náïvé approach to it")
    assert not _prefetched("duoc", "duong di xa lam")


def test_soft_hyphen_and_zwsp_inside_word_join():
    for doc in ("hel\u00adlo world today", "hel\u200blo world today",
                "hel\u2060lo world today"):
        assert bm25_scores("hello", [doc, "other text"])[0] > 0
        assert query_term_coverage("hello", doc) == 1.0
    # Thai ZWSP is a word separator: words stay findable either way.
    assert bm25_scores("ปัญญา", ["ปัญญา\u200bประดิษฐ์คืออะไร", "อื่น"])[0] > 0


def test_circled_and_subscript_digits_fold():
    assert bm25_scores("1", ["① first item here", "other"])[0] > 0
    assert bm25_scores("co2", ["CO₂ levels rose today", "other"])[0] > 0
    assert _prefetched("co2", "CO₂ levels rose")


def test_prefilter_clause_budget_still_bounded():
    clause = keyword_where_document(
        "كتاب שלום कानून duoc naive cafe resume hello world "
        "zebra quantum widgets photosynthesis")
    count = 0

    def walk(node):
        nonlocal count
        if "$contains" in node or "$regex" in node:
            count += 1
        for sub in node.get("$or", []):
            walk(sub)

    walk(clause)
    assert count <= 320


# ------------------------------------------------ structured shells

def test_article_shell_publishes_headline_and_facts():
    result = extract_html(_shell({
        "@type": "NewsArticle", "headline": "Big Story Here",
        "description": "A long description of the big story that "
                       "happened today in the city centre area.",
        "author": {"@type": "Person", "name": "Jane Doe"},
        "datePublished": "2026-12-01",
        "publisher": {"@type": "Organization", "name": "Daily News"},
    }), URL)
    assert "Big Story Here" in result["markdown"]
    assert "Jane Doe" in result["markdown"]
    assert "2026-12-01" in result["markdown"]


def test_person_and_organization_shells():
    person = extract_html(_shell({
        "@type": "Person", "name": "Jane Doe",
        "jobTitle": "Professor of Physics",
        "description": "Jane Doe researches quantum optics and "
                       "teaches at the university in the city.",
        "affiliation": {"@type": "Organization",
                        "name": "City University"},
    }), URL)
    assert "Professor of Physics" in person["markdown"]
    org = extract_html(_shell({
        "@type": "Organization", "name": "Acme Widgets",
        "description": "Acme makes widgets for homes and offices "
                       "across the country since nineteen ninety.",
        "address": {"@type": "PostalAddress",
                    "addressLocality": "Pune"},
        "telephone": "+91-12345",
    }), URL)
    assert "Pune" in org["markdown"]
    assert "+91-12345" in org["markdown"]


def test_movie_music_podcast_shells():
    movie = extract_html(_shell({
        "@type": "Movie", "name": "The Long Film",
        "description": "A director returns home after twenty years "
                       "to face the family he left behind.",
        "director": {"@type": "Person", "name": "A Director"},
        "duration": "PT2H5M", "datePublished": "2025-01-01",
    }), URL)
    assert "2 h 5 min" in movie["markdown"]
    album = extract_html(_shell({
        "@type": "MusicAlbum", "name": "Songs of Rain",
        "description": "Twelve songs recorded during the monsoon "
                       "season in a small studio by the river.",
        "byArtist": {"@type": "MusicGroup", "name": "The Band"},
    }), URL)
    assert "The Band" in album["markdown"]
    episode = extract_html(_shell({
        "@type": "PodcastEpisode", "name": "Episode 12: Rivers",
        "description": "We talk about rivers, dams and the villages "
                       "that depend on them every single day.",
        "duration": "PT45M", "datePublished": "2026-11-01",
    }), URL)
    assert "45 min" in episode["markdown"]


def test_itemlist_service_dataset_realestate_discussion_shells():
    listing = extract_html(_shell({
        "@type": "ItemList", "name": "Top Widgets",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Widget One"},
            {"@type": "ListItem", "position": 2, "name": "Widget Two"},
            {"@type": "ListItem", "position": 3,
             "item": {"@type": "Product", "name": "Widget Three"}},
        ],
    }), URL)
    assert "Widget One" in listing["markdown"]
    assert "Widget Three" in listing["markdown"]
    service = extract_html(_shell({
        "@type": "Service", "name": "Home Cleaning",
        "description": "Deep home cleaning service with trained "
                       "staff, eco products and same day booking.",
        "provider": {"@type": "Organization", "name": "CleanCo"},
        "areaServed": "Pune",
    }), URL)
    assert "CleanCo" in service["markdown"]
    dataset = extract_html(_shell({
        "@type": "Dataset", "name": "Rainfall Records",
        "description": "Daily rainfall records for every district "
                       "from 1950 to 2025 in CSV format files.",
        "creator": {"@type": "Organization", "name": "Weather Office"},
    }), URL)
    assert "Weather Office" in dataset["markdown"]
    flat = extract_html(_shell({
        "@type": "RealEstateListing", "name": "3BHK Flat in Pune",
        "description": "Bright three bedroom flat near the station "
                       "with balcony, parking and lift access.",
        "offers": {"@type": "Offer", "price": "8500000",
                   "priceCurrency": "INR"},
    }), URL)
    assert "8500000" in flat["markdown"]
    post = extract_html(_shell({
        "@type": "DiscussionForumPosting",
        "headline": "How to fix a leaking tap?",
        "articleBody": "My kitchen tap has been leaking for a week "
                       "and the washer seems worn out completely now.",
        "author": {"@type": "Person", "name": "Bob"},
    }), URL)
    assert "leaking" in post["markdown"]


def test_job_salary_product_rating_event_offers_kept():
    job = extract_html(_shell({
        "@type": "JobPosting", "title": "Engineer",
        "description": "Build things with a small team in Pune "
                       "office every day of the week.",
        "hiringOrganization": {"@type": "Organization", "name": "Acme"},
        "baseSalary": {"@type": "MonetaryAmount", "currency": "INR",
                       "value": {"@type": "QuantitativeValue",
                                 "minValue": 800000,
                                 "maxValue": 1200000,
                                 "unitText": "YEAR"}},
        "jobLocationType": "TELECOMMUTE",
    }), URL)
    assert "800000" in job["markdown"]
    assert "1200000" in job["markdown"]
    product = extract_html(_shell({
        "@type": "Product", "name": "Widget",
        "description": "A sturdy widget for home use with two year "
                       "warranty and free delivery included.",
        "aggregateRating": {"@type": "AggregateRating",
                            "ratingValue": "4.6", "reviewCount": "128"},
        "offers": {"@type": "Offer", "price": "499",
                   "priceCurrency": "INR"},
    }), URL)
    assert "4.6" in product["markdown"]
    assert "128" in product["markdown"]
    event = extract_html(_shell({
        "@type": "Event", "name": "Music Night",
        "description": "An evening of live music under the stars "
                       "with local bands and food stalls.",
        "startDate": "2026-12-20T19:00",
        "location": {"@type": "VirtualLocation",
                     "url": "https://example.com/live"},
        "offers": {"@type": "Offer", "price": "299",
                   "priceCurrency": "INR"},
    }), URL)
    assert "299" in event["markdown"]
    assert "example.com/live" in event["markdown"]


def test_name_only_shell_still_refused():
    try:
        extract_html(_shell({"@type": "Person", "name": "Jane Doe"}), URL)
    except ExtractError:
        return
    raise AssertionError("name-only shell must not count as content")


# ------------------------------------------------------------- decoding

def test_charset_sniff_tolerates_spaces():
    body = (b"<html><head><meta charset = 'shift_jis'></head><body>"
            + "こんにちは世界".encode("shift_jis") + b"</body>")
    assert "こんにちは世界" in decode_body(body)
    xml = (b"<?xml version='1.0' encoding = 'shift_jis'?><x>"
           + "こんにちは".encode("shift_jis") + b"</x>")
    assert "こんにちは" in decode_body(xml)
    assert charset_from_content_type(
        "text/html; charset = windows-1252") == "windows-1252"


def test_whatwg_charset_labels():
    assert "こんにちは" in decode_body(
        "こんにちは".encode("cp932"), "windows-31j")
    assert decode_body("镕".encode("gbk"), "gb2312") == "镕"
    assert decode_body(
        "Привет мир".encode("mac_cyrillic"), "x-mac-cyrillic"
    ) == "Привет мир"
    # utf-7 is a replacement encoding in browsers: never honoured.
    assert decode_body(b"hello +AOk- world", "utf-7") == \
        "hello +AOk- world"


def test_utf16_without_bom_and_lying_declaration():
    text = "hello café world this is a plain text document"
    assert decode_body(text.encode("utf-16-le")) == text
    assert decode_body(text.encode("utf-16-be")) == text
    # Declared utf-16 over a UTF-8 body is CJK soup if honoured.
    assert decode_body(text.encode("utf-8"), "utf-16") == text
    assert decode_body(text.encode("utf-8"), "utf-32") == text
    # Real UTF-16 with BOM still decodes as before.
    assert decode_body(text.encode("utf-16")) == text
    # Ordinary cp1252 text has no NUL pattern and is untouched.
    assert decode_body("café — naïve".encode("cp1252")) == "café — naïve"


# --------------------------------------------------------------- dedupe

def test_percent_encoded_utf8_path_dedupes_with_raw():
    encoded = ("https://example.com/"
               "%e0%a4%b9%e0%a4%bf%e0%a4%a8%e0%a5%8d%e0%a4%a6%e0%a5%80")
    raw = "https://example.com/हिन्दी"
    assert normalize_url(encoded) == normalize_url(raw)
    assert slug_from_url(encoded) == slug_from_url(raw)
    # Encoded slash is still data, not a separator.
    assert normalize_url("https://example.com/a%2Fb") != \
        normalize_url("https://example.com/a/b")
    # Invalid UTF-8 percent bytes stay encoded and distinct.
    assert normalize_url("https://example.com/%ff%fe") != \
        normalize_url("https://example.com/%fe%ff")


def test_slug_separator_collisions_get_hash():
    # /a/b and /a-b are different pages; one slug silently
    # returned the first import for the second.
    assert slug_from_url("https://example.com/a/b") != \
        slug_from_url("https://example.com/a-b")
    assert slug_from_url("https://example.com/guide.html") != \
        slug_from_url("https://example.com/guide-html")
    assert slug_from_url("https://example.com/a~b") != \
        slug_from_url("https://example.com/a-b")
    # Historical plain slugs stay byte-for-byte.
    assert slug_from_url("https://example.com/docs/guide") == \
        "example.com-docs-guide.txt"
    assert slug_from_url("https://example.com/guide") == \
        "example.com-guide.txt"
    # Same page still dedupes with itself.
    assert slug_from_url("https://example.com/a-b") == \
        slug_from_url("https://example.com/a-b?utm_source=news")


# --------------------------------------------------- citation honesty

def test_citation_offsets_only_when_verbatim(monkeypatch):
    """index_document must not claim char offsets where the chunk
    does not appear verbatim (prefix match, different rest)."""
    import backend.rag as rag_mod

    captured = {}

    class FakeCollection:
        def get(self, **_kwargs):
            return {"ids": []}

        def delete(self, **_kwargs):
            pass

    monkeypatch.setattr(rag_mod, "_get_collection", FakeCollection)
    import backend.embeddings as emb

    def fake_upsert(collection, ids, documents, metadatas):
        captured["metadatas"] = metadatas
        captured["documents"] = documents

    monkeypatch.setattr(emb, "upsert_embedded", fake_upsert)
    # Repeated opening, different continuation: the second chunk's
    # 120-char prefix matches the first occurrence, but the chunk
    # itself is not verbatim there.
    opening = " ".join(["repeated opening words here"] * 10)
    # One accrual chunk joining both paragraphs with "\n\n" where
    # the source has "\n\n\n\n": its prefix matches at offset 0,
    # but the chunk is not verbatim there (the claimed span would
    # end two characters before the chunk's real tail).
    text = (opening + " alpha ending for the first part.\n\n\n\n"
            + opening + " omega ending for the second part.")
    count = rag_mod.index_document("file1", text, "doc.txt",
                                   chunk_size=200, overlap=5)
    assert count >= 1
    for meta, chunk in zip(captured["metadatas"],
                           captured["documents"], strict=False):
        if meta.get("element_kind") != "text":
            continue
        start, end = meta["char_start"], meta["char_end"]
        if start >= 0:
            assert text[start:end] == chunk
        else:
            assert end == -1
