"""P33-EXTRACT-RAG: Indian amount phrases (lakh/crore), compound
ordinals/cardinals, clock times, weekday/unit aliases, mislabelled
content-type dispatch, invalid-date metadata honesty, nested-table
and SVG/area/img-title extraction, nested-list chunk context,
citation currency/date/number presentation folding.

Failing-first probes on base 97e3c65b: "one lakh"/"2.5 crore"/
"five lakh" scored BM25 0 against their digit forms (and back),
"twenty-first" never met "21st" (the P32 leftover), "one hundred
five" never met 105, "3 pm" never met "15:00", Monday/kmph/m²/
e.g./v2/0.5-half scored 0 against their other spellings. A page
served as text/plain or octet-stream extracted as raw HTML tags
or an unsupported-type error; CSV/JSON under text/plain stayed
raw text; an SVG document was refused as a non-feed. An invalid
article:published_time ("2026-13-45", "not-a-date") was handed
out as the published date and poisoned a valid JSON-LD fallback;
a garbage <time datetime> rendered "(garbage)" in the text. A
nested table inside a mixed-content cell vanished from the
markdown RAG chunks, a table inside a list item glued onto the
item text, SVG <text> chart labels and image-map <area> links
were dropped, and an img title was lost when alt was empty.
Chunking an oversized nested list orphaned sub-items from their
parent item. Citation validation refused ₹/Rs/rupees, grouped
digits (1,00,000/100000), Dec/December and fifty-percent/50%
presentation variants while correctly refusing $500/₹600.
"""
import re

from backend.hybrid_retrieval import (
    bm25_scores,
    keyword_where_document,
    query_term_coverage,
)
from backend.rag import chunk_text, validate_citations
from backend.web_extract import _dispatch, extract_html

BODY = " ".join(
    ["The monsoon arrived over the hills and the river rose "
     "slowly through the green valley towns."] * 3)


def _score(query, doc):
    return bm25_scores(query, [doc, "unrelated zebra quantum"])[0]


def _prefetched(query, doc):
    clause = keyword_where_document(query)
    if clause is None:
        return False
    for part in clause.get("$or", [clause]):
        if "$contains" in part and part["$contains"] in doc:
            return True
        if "$regex" in part and re.search(part["$regex"], doc):
            return True
    return False


def _pairs(pairs):
    for query, doc in pairs:
        assert _score(query, doc) > 0, (query, doc)
        assert _prefetched(query, doc), (query, doc)


def _page(head="", body=None, title="T"):
    return extract_html(
        f"<html><head><title>{title}</title>{head}</head>"
        f"<body><article>{body or '<p>' + BODY + '</p>'}"
        "</article></body></html>",
        "https://example.com/a/page")


# --- search: Indian amounts and number phrases ------------------------

def test_lakh_crore_amounts_meet_digits():
    _pairs([
        ("one lakh rupees", "100000 rupees paid"),
        ("100000 rupees", "one lakh rupees paid"),
        ("2 lakh", "200000 rupees"),
        ("five lakh people", "500000 people gathered"),
        ("500000 people", "five lakh people gathered"),
        ("1.5 lakh", "150000 rupees"),
        ("150000 rupees", "1.5 lakh rupees"),
        ("2.5 crore", "25000000 rupees"),
        ("25000000", "2.5 crore budget"),
        ("half lakh", "50000 rupees"),
        ("Rs 500", "₹500 paid"),
        ("rupees", "Rs 500 paid"),
    ])
    # Coverage: the amount phrase is one piece of evidence.
    assert query_term_coverage(
        "five lakh rupees", "500000 rupees paid") == 1.0
    # A different amount is not the same evidence.
    assert _score("five lakh", "600000 rupees") == 0


def test_compound_ordinals_and_cardinals_meet():
    _pairs([
        ("twenty-first birthday", "21st birthday"),
        ("21st birthday", "twenty-first birthday"),
        ("22nd", "twenty-second floor"),
        ("thirty-first", "31st day"),
        ("thirtieth", "30th anniversary"),
        ("hundredth", "100th episode"),
        ("one hundred five people", "105 people gathered"),
        ("105 people", "one hundred and five people"),
        ("two thousand twenty six", "2026 report"),
        ("a dozen eggs", "12 eggs"),
        ("dozen bananas", "12 bananas"),
        ("half dozen eggs", "6 eggs"),
    ])


def test_clock_times_meet():
    _pairs([
        ("3 pm meeting", "15:00 meeting"),
        ("15:00 meeting", "3pm meeting"),
        ("9 am class", "09:00 class"),
        ("09:00 class", "9:00 am class"),
        ("12 pm lunch", "12:00 lunch"),
        ("midnight train", "00:00 train"),
        ("noon lunch", "12:00 lunch"),
    ])
    assert query_term_coverage("3 pm meeting", "15:00 meeting") == 1.0
    assert _score("3 pm", "16:00 meeting") == 0


def test_weekday_unit_and_symbol_aliases_meet():
    _pairs([
        ("Monday meeting", "Mon meeting"),
        ("Mon meeting", "Monday meeting"),
        ("Thursday", "Thu class"),
        ("kmph speed", "60 km/h speed"),
        ("km/h", "kmph speed limit"),
        ("square metres flat", "50 m² flat"),
        ("m² flat", "square metres flat"),
        ("cubic metre tank", "2 m³ tank"),
        ("for example apples", "e.g. apples"),
        ("e.g. apples", "for example apples"),
        ("version 2 release", "v2 release"),
        ("v2 release", "version 2 release"),
        ("0.5 litre", "half litre"),
        ("half litre", "0.5 litre bottle"),
        ("0.25 share", "quarter share"),
        ("sceptical", "skeptical view"),
        ("quantity", "qty 5 items"),
        ("3x4 grid", "3×4 grid"),
    ])


# --- dispatch: mislabelled content types ------------------------------

HTML_DOC = (
    "<!DOCTYPE html><html><head><title>Page Title</title></head>"
    f"<body><article><p>{BODY}</p></article></body></html>").encode()


def test_html_served_as_plain_or_generic_is_extracted():
    for content_type in ("text/plain", "application/octet-stream"):
        result = _dispatch(HTML_DOC, content_type,
                           "https://example.com/page")
        assert result["title"] == "Page Title"
        assert "<article>" not in result["markdown"]
        assert "monsoon arrived" in result["markdown"]


def test_csv_and_json_served_as_plain_use_extension_or_shape():
    csv_result = _dispatch(
        b"name,city\nAsha,Pune\nRavi,Goa\n", "text/plain",
        "https://example.com/data.csv")
    assert "| Asha | Pune |" in csv_result["markdown"]
    json_result = _dispatch(
        b'{"title": "Report", "total": 5}', "text/plain",
        "https://example.com/data")
    assert json_result["title"] == "Report"


def test_svg_document_is_read_not_refused_as_feed():
    result = _dispatch(
        b"<svg xmlns='http://www.w3.org/2000/svg'>"
        b"<title>Rainfall chart</title>"
        b"<desc>Monthly rainfall in millimetres</desc>"
        b"<text>January</text><text>February</text></svg>",
        "image/svg+xml", "https://example.com/chart.svg")
    assert "Rainfall chart" in result["markdown"] \
        or result["title"] == "Rainfall chart"
    assert "January" in result["markdown"]


# --- metadata date honesty --------------------------------------------

def test_invalid_published_date_does_not_poison_valid_fallback():
    result = _page(
        head="<meta property='article:published_time' "
             "content='2026-13-45'>"
             "<script type='application/ld+json'>"
             '{"@type":"Article","headline":"H",'
             '"datePublished":"2026-01-02"}</script>')
    assert result["metadata"]["published"] == "2026-01-02"


def test_garbage_dates_are_not_handed_out():
    result = _page(
        head="<meta property='article:published_time' "
             "content='not-a-date'>"
             "<meta property='article:modified_time' "
             "content='yesterday-ish'>")
    assert result["metadata"]["published"] == ""
    assert result["metadata"]["modified"] == ""


def test_real_date_shapes_still_kept():
    human = _page(head="<meta property='article:published_time' "
                       "content='16 December 2026'>")
    assert human["metadata"]["published"] == "16 December 2026"
    year = _page(head="<meta name='citation_date' content='2026'>")
    assert year["metadata"]["published"] == "2026"
    epoch = _page(head="<meta property='article:published_time' "
                       "content='1767225600'>")
    # An epoch is converted to a readable date, never handed raw.
    assert epoch["metadata"]["published"].startswith("2026-01-01")


def test_garbage_time_datetime_not_rendered():
    result = _page(body=f"<p>{BODY}</p>"
                        "<time datetime='garbage'>16 Dec</time>")
    assert "(garbage)" not in result["markdown"]
    assert "16 Dec" in result["markdown"]


# --- extraction: nested tables, svg text, area, img title -------------

def test_nested_table_in_mixed_cell_reaches_markdown():
    result = _page(body=f"<p>{BODY}</p><table><tr><td>outer"
                        "<table><tr><td>inner cell</td></tr></table>"
                        "</td><td>second</td></tr></table>")
    assert "inner cell" in result["markdown"]
    assert "outer" in result["markdown"]


def test_table_in_list_item_not_glued():
    result = _page(body=f"<p>{BODY}</p><ul><li>First item"
                        "<table><tr><td>cell one</td></tr></table>"
                        "</li><li>Second</li></ul>")
    assert "itemcell" not in result["markdown"]
    assert "cell one" in result["markdown"]


def test_svg_text_labels_and_area_links_and_img_title():
    result = _page(
        body=f"<p>{BODY}</p>"
             "<svg><title>Rain chart</title>"
             "<text>January</text><text>February</text></svg>"
             "<img src='/map.jpg' alt='Map' usemap='#m'>"
             "<map name='m'><area href='/pune' alt='Pune region'>"
             "</map>"
             "<img src='/river.jpg' alt='' title='River in July'>")
    assert "January" in result["markdown"]
    assert any(link["url"].endswith("/pune")
               and "Pune" in link["text"]
               for link in result["links"])
    assert "River in July" in result["markdown"]


def test_keywords_deduped_case_insensitively():
    result = _page(head="<meta name='keywords' "
                        "content='rain, Rain, monsoon, rain'>")
    assert result["metadata"]["keywords"] == ["rain", "monsoon"]


# --- chunking: nested list context ------------------------------------

def test_nested_list_chunks_keep_parent_with_subitems():
    text = "\n".join(
        f"- Item {i}\n"
        f"  - Sub item {i} detail words"
        for i in range(20))
    chunks = chunk_text(text, chunk_size=60, overlap=10)
    assert len(chunks) > 1
    for chunk in chunks:
        first = chunk.splitlines()[0]
        # No chunk opens with an orphaned sub-item.
        assert not first.startswith("  -"), chunk
    joined = "\n".join(chunks)
    for i in range(20):
        assert f"Sub item {i}" in joined


# --- citations: currency/date/number presentation ---------------------

def test_citation_currency_grouping_month_percent_folding():
    chunks = [{"text": "Paid ₹500 for 1,00,000 people, 50% off, "
                       "on 16 December 2026.",
               "chunk_index": 0}]
    for quote in ("Paid Rs 500", "Paid 500 rupees",
                  "100000 people", "fifty percent off",
                  "16 Dec 2026"):
        result = validate_citations(
            [{"quote": quote, "chunk_index": 0}], chunks)
        assert result["valid"], quote
        assert result["citations"][0]["match"] == "normalized"
    # A different currency or amount still proves nothing.
    for quote in ("Paid $500", "Paid ₹600", "200000 people"):
        result = validate_citations(
            [{"quote": quote, "chunk_index": 0}], chunks)
        assert not result["valid"], quote
