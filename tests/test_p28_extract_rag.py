"""P28-EXTRACT-RAG: ligature/soft-hyphen prefilter, sibling folds,
structured shells, decoding/dedupe/citation honesty, true-total caps.

Failing-first fixtures from probing the Phase 27 tree (0243ff00):

* The recorded Phase 27 leftovers: a ligature-only spelling
  (``ﷲ`` for "الله", ``oﬃce`` for "office") and a soft-hyphen
  inserted Latin word (``hel­lo`` for "hello") scored in BM25 but
  were never prefetched when another chunk matched literally.
* Sibling folds that did not exist: mathematical alphanumeric
  letters (𝐡𝐞𝐥𝐥𝐨) and circled letters (Ⓗⓔⓛⓛⓞ) tokenised to
  nothing/unfolded (BM25 0); circled digits past ⓪ (⓶) and
  parenthesised digits (⑴) did not fold; multi-letter folds
  (ß->ss in "straße", æ->ae in "æon") and two-accent words with a
  fragment window that misses (dvořák, łódź) were not prefetched.
* Structured shells refused js_only despite publishing content:
  AudioObject, Place/TouristAttraction, SportsEvent and other
  Event subtypes, GovernmentOrganization/SportsTeam, Drug/
  MedicalCondition, FinancialProduct, WebPage kin and any other
  named type with a published description. An Event with a list
  of locations dropped every location after the first name.
* Decoding: BOM-less UTF-16 in a non-Latin script (Hindi high
  bytes are not NUL) and BOM-less UTF-32 came in as soup; a
  windows-1252 declaration over a UTF-8 body produced mojibake.
  Dedupe sorted duplicate query parameters, so ?a=1&a=2 and
  ?a=2&a=1 (different pages where first value wins) collided.
* Caps stated without true totals or not at all: lists (50),
  list items (200), table columns (50) and cell text (2,000),
  code blocks (no true length), Markdown-document links/images,
  feed summary/content truncation, JSON sanitising, ItemList
  items past 50, and the 100,000-char text cap (no full length).
* Citation offsets passed through unvalidated (None / reversed
  spans claimed as provenance).

Search/extraction correctness for text already stored — not UI
i18n (held). SSRF/robots untouched; no JS rendering faked.
"""
from __future__ import annotations

import json
import re

from backend.hybrid_retrieval import (
    best_quote,
    bm25_scores,
    keyword_where_document,
    make_citation,
    tokenize,
)
from backend.ingest_url import decode_body, normalize_url, slug_from_url
from backend.web_extract import (
    ExtractError,
    extract_csv_document,
    extract_feed,
    extract_html,
    extract_json_document,
    extract_markdown_document,
)

URL = "https://example.com/page"


def _clause_matches(clause, doc: str) -> bool:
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


# -------------------------------------- ligature / soft-hyphen prefilter

def test_ligature_only_spelling_prefetched():
    doc = "ﷲ أكبر في كل مكان"
    assert bm25_scores("الله", [doc, "أخرى"])[0] > 0
    assert _prefetched("الله", doc)
    assert _prefetched("محمد", "ﷴ رسول")
    assert _prefetched("لا", "ﻻ إله")
    # Latin ligatures from PDF extraction.
    assert _prefetched("office", "the oﬃce is open today")
    assert _prefetched("file", "the ﬁle is ready now")
    assert _prefetched("street", "the ﬅreet is quiet")
    assert _prefetched("fi", "ﬁ")
    # A different word is not prefetched by the ligature clause.
    assert not _prefetched("office", "the kitchen is open today")


def test_soft_hyphen_inserted_word_prefetched():
    for doc in ("hel\u00adlo world today", "h\u00adello world",
                "hell\u00ado world", "hel\u200blo world",
                "hel\u2060lo world"):
        assert bm25_scores("hello", [doc, "other"])[0] > 0
        assert _prefetched("hello", doc), doc
    assert not _prefetched("hello", "hell o world today")
    assert not _prefetched("hello", "goodbye world today")


def test_multi_letter_and_two_accent_folds_prefetched():
    assert _prefetched("strasse", "die straße ist lang")
    assert _prefetched("aeon", "the æon passed slowly")
    assert _prefetched("dvorak", "dvořák composed music")
    assert _prefetched("lodz", "łódź is a city")
    assert _prefetched("oeuvre", "the œuvre is complete")


def test_math_and_circled_letters_fold_and_prefetch():
    for doc in ("𝐡𝐞𝐥𝐥𝐨 world today", "Ⓗⓔⓛⓛⓞ world today",
                "ⓗⓔⓛⓛⓞ world today"):
        assert tokenize(doc)[0] == "hello", doc
        assert bm25_scores("hello", [doc, "other"])[0] > 0
        assert _prefetched("hello", doc), doc
    assert tokenize("⒜⒝⒞") == ["abc"]
    assert _prefetched("abc", "⒜⒝⒞ items listed")


def test_enclosed_digits_fold_and_prefetch():
    # P32: the cardinal word rides beside the digit.
    assert tokenize("⑴ item") == ["1", "one", "item"]
    assert bm25_scores("2026", ["⓶⓪⓶⓺ report", "other"])[0] > 0
    assert _prefetched("2026", "⓶⓪⓶⓺ report")
    assert _prefetched("6", "⓺ items")  # double-circled six


def test_prefilter_clause_cap_still_bounded():
    clause = keyword_where_document(
        " ".join(f"term{i}alpha" for i in range(40)))
    assert clause is not None
    assert len(clause.get("$or", [clause])) <= 320


# ------------------------------------------------------- structured shells

def _shell_ok(obj):
    result = extract_html(_shell(obj), URL)
    assert "structured data" in " ".join(result["warnings"])
    return result


def test_more_structured_shell_types_extract():
    cases = [
        ({"@type": "AudioObject", "name": "Episode One",
          "description": "A long discussion about monsoon farming "
                         "and seeds for small farmers everywhere",
          "duration": "PT30M", "contentUrl": "https://x/a.mp3"},
         "30 min"),
        ({"@type": "ImageObject", "name": "Sunset over fields",
          "description": "Golden light over green paddy fields near "
                         "the river at dusk in winter",
          "author": {"name": "Asha"}}, "Asha"),
        ({"@type": "TouristAttraction", "name": "Old Fort",
          "description": "Historic fort on the hill with museums "
                         "gardens and views over the old city",
          "address": "1 Hill Road Delhi"}, "1 Hill Road"),
        ({"@type": "SportsEvent", "name": "City Marathon",
          "description": "Annual marathon through the city centre "
                         "for runners of all ages and abilities",
          "startDate": "2026-02-01",
          "location": {"name": "Stadium"}}, "2026-02-01"),
        ({"@type": "GovernmentOrganization", "name": "City Council",
          "description": "Municipal body responsible for roads water "
                         "sanitation and local services here",
          "address": "Town Hall"}, "Town Hall"),
        ({"@type": "SportsTeam", "name": "City Strikers",
          "description": "Football club founded long ago playing home "
                         "matches at the central stadium ground",
          "sport": "Football"}, "Football"),
        ({"@type": "MedicalCondition", "name": "Anaemia",
          "description": "Low haemoglobin causing tiredness weakness "
                         "and pale skin especially in children"},
         "haemoglobin"),
        ({"@type": "Drug", "name": "Paracetamol",
          "description": "Medicine used to reduce fever and relieve "
                         "mild to moderate pain in adults",
          "activeIngredient": "paracetamol"}, "paracetamol"),
        ({"@type": "FinancialProduct", "name": "Savings Account",
          "description": "A savings account with monthly interest no "
                         "minimum balance and free digital banking",
          "provider": {"name": "Bank"}}, "Bank"),
        ({"@type": "EducationalOccupationalProgram",
          "name": "Data Diploma",
          "description": "One year diploma in data analysis with "
                         "projects mentoring and placement support",
          "provider": {"name": "Institute"}}, "Institute"),
        ({"@type": "Grant", "name": "Research Grant",
          "description": "Funding for small research teams working "
                         "on clean water in rural districts",
          "funder": {"name": "Trust"}}, "Trust"),
    ]
    for obj, needle in cases:
        result = _shell_ok(obj)
        assert obj["name"] in result["markdown"], obj["@type"]
        assert needle in result["markdown"], obj["@type"]


def test_generic_named_type_with_description_extracts_name_only_refused():
    result = _shell_ok({
        "@type": "SomeFutureThing", "name": "New Thing",
        "description": "A published description with enough detail "
                       "for a reader to understand this thing"})
    assert "New Thing" in result["markdown"]
    # Name alone is a label, not content — still refused.
    try:
        extract_html(_shell({"@type": "SomeFutureThing",
                             "name": "New Thing"}), URL)
    except ExtractError as exc:
        assert exc.kind == "js_only"
    else:  # pragma: no cover
        raise AssertionError("name-only shell must stay refused")
    # Site chrome types never become page content.
    try:
        extract_html(_shell({
            "@type": "WebSite", "name": "Example Site",
            "description": "A generic site description that appears "
                           "on every page of this website"}), URL)
    except ExtractError as exc:
        assert exc.kind == "js_only"
    else:  # pragma: no cover
        raise AssertionError("WebSite chrome must stay refused")


def test_event_location_list_keeps_every_location():
    result = _shell_ok({
        "@type": "Event", "name": "Meetup",
        "description": "Monthly meetup for builders designers and "
                       "writers to share work and learn together",
        "startDate": "2026-03-01",
        "location": [{"name": "Hall A", "address": "1 Road"},
                     {"@type": "VirtualLocation",
                      "url": "https://x/meet"}]})
    assert "Hall A" in result["markdown"]
    assert "https://x/meet" in result["markdown"]


def test_itemlist_cap_states_true_total():
    result = _shell_ok({
        "@type": "ItemList", "name": "Top", "numberOfItems": 80,
        "itemListElement": [
            {"@type": "ListItem", "position": i,
             "name": f"Item number {i} here"} for i in range(1, 81)]})
    assert "50 of 80" in result["markdown"]


# ---------------------------------------------------------- decoding/dedupe

def test_bomless_utf16_nonlatin_and_utf32_decode():
    hindi = "नमस्ते दुनिया यह परीक्षण है और यह लंबा पाठ है"
    assert decode_body(hindi.encode("utf-16-le")) == hindi
    assert decode_body(hindi.encode("utf-16-be")) == hindi
    english = "Hello world this is a longer test document here"
    assert decode_body(english.encode("utf-32-le")) == english
    assert decode_body(hindi.encode("utf-32-le")) == hindi
    # A lying utf-8 declaration over UTF-16 bytes is NUL soup if
    # honoured; the NUL pattern wins.
    assert decode_body(hindi.encode("utf-16-le"), "utf-8") == hindi


def test_single_byte_declaration_over_utf8_body_is_mojibake():
    text = "café résumé naïve façade — “quoted”"
    assert decode_body(text.encode("utf-8"), "windows-1252") == text
    # Genuine windows-1252 bytes are not valid UTF-8 and stay cp1252.
    assert decode_body(text.encode("cp1252"), "windows-1252") == text


def test_duplicate_query_param_order_is_not_deduped_away():
    assert normalize_url("https://example.com/?a=1&a=2") != \
        normalize_url("https://example.com/?a=2&a=1")
    assert slug_from_url("https://example.com/?a=1&a=2") != \
        slug_from_url("https://example.com/?a=2&a=1")
    # Distinct keys still sort (reordered share links dedupe).
    assert normalize_url("https://example.com/?b=2&a=1") == \
        normalize_url("https://example.com/?a=1&b=2")


# ------------------------------------------------------------ citation honesty

def test_citation_offsets_validated():
    base = {"file_id": "f", "filename": "x.txt", "chunk_index": 0,
            "text": "hello world"}
    assert make_citation({**base, "char_start": None,
                          "char_end": None})["char_start"] == -1
    reversed_cit = make_citation({**base, "char_start": 50,
                                  "char_end": 10})
    assert (reversed_cit["char_start"],
            reversed_cit["char_end"]) == (-1, -1)
    good = make_citation({**base, "char_start": 5, "char_end": 16})
    assert (good["char_start"], good["char_end"]) == (5, 16)


def test_best_quote_window_finds_ligature_evidence():
    sentence = ("Filler words here. " * 40
                + "The oﬃce zebraquark record is kept safely. "
                + "More filler follows. " * 40)
    quote = best_quote("office zebraquark", sentence)
    assert "zebraquark" in quote
    assert quote in sentence


# ------------------------------------------------------------------ caps

def _page(body: str) -> str:
    return f"<html><body><main>{body}</main></body></html>"


def test_list_caps_state_true_totals():
    html = _page("".join(
        f"<ul><li>item {i} alpha beta gamma delta epsilon</li></ul>"
        for i in range(60)))
    result = extract_html(html, URL)
    assert len(result["lists"]) == 50
    assert any("60 lists" in w and "50" in w
               for w in result["warnings"]), result["warnings"]
    html = _page("<p>" + "word " * 30 + "</p><ul>" + "".join(
        f"<li>item{i}</li>" for i in range(250)) + "</ul>")
    result = extract_html(html, URL)
    assert any("250" in w and "200" in w
               for w in result["warnings"]), result["warnings"]


def test_table_column_and_cell_caps_state_true_totals():
    html = _page("<p>" + "word " * 30 + "</p><table><tr>"
                 + "".join(f"<th>c{i}</th>" for i in range(60))
                 + "</tr><tr>"
                 + "".join(f"<td>v{i}</td>" for i in range(60))
                 + "</tr></table>")
    result = extract_html(html, URL)
    assert result["tables"][0]["column_count"] == 50
    assert result["tables"][0]["total_columns"] == 60
    assert any("60 columns" in w for w in result["warnings"])
    html = _page("<p>" + "word " * 30 + "</p><table><tr><td>"
                 + "x" * 3000 + "</td></tr></table>")
    result = extract_html(html, URL)
    assert any("3,000" in w and "2,000" in w
               for w in result["warnings"]), result["warnings"]


def test_code_and_text_caps_state_true_totals():
    html = _page("<p>" + "word " * 30 + "</p><pre>"
                 + "x" * 25000 + "</pre>")
    result = extract_html(html, URL)
    assert any("25,000" in w for w in result["warnings"]), \
        result["warnings"]
    result = extract_markdown_document(
        "# T\n\n" + "word " * 30000, "https://example.com/a.md")
    assert result["truncated"] is True
    assert any("150,005" in w or "150,00" in w
               for w in result["warnings"]), result["warnings"]


def test_markdown_document_caps_state_true_totals():
    body = "# T\n\n" + "\n".join(
        f"[l{i}](https://example.com/{i})" for i in range(250)) \
        + "\n\n" + "word " * 30
    result = extract_markdown_document(body, "https://example.com/a.md")
    assert len(result["links"]) == 200
    assert any("250 links" in w for w in result["warnings"])
    body = "\n".join(f"# H{i}" for i in range(250)) \
        + "\n\n" + "word " * 30
    result = extract_markdown_document(body, "https://example.com/a.md")
    assert len(result["headings"]) == 200
    assert any("250 headings" in w for w in result["warnings"])


def test_feed_and_csv_and_json_caps_state_true_totals():
    feed = ("<rss><channel><title>F</title>" + "".join(
        f"<item><title>I{i}</title><description>"
        f"{'word ' * 600}</description></item>" for i in range(3))
        + "</channel></rss>")
    result = extract_feed(feed, "https://example.com/feed")
    assert len(result["entries"][0]["summary"]) == 2000
    assert any("summary" in w.lower() and "2,000" in w
               for w in result["warnings"]), result["warnings"]
    result = extract_csv_document(
        ",".join(f"c{i}" for i in range(60)) + "\n"
        + ",".join("v" for _ in range(60)),
        "https://example.com/a.csv")
    assert any("60 columns" in w for w in result["warnings"])
    result = extract_json_document(
        json.dumps({"title": "T", "items": [1] * 100,
                    "big": "x" * 5000}),
        "https://example.com/a.json")
    assert result["warnings"], "JSON sanitising cap must be stated"
    assert any("100" in w or "5,000" in w
               for w in result["warnings"]), result["warnings"]
