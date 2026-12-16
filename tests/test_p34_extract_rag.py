"""P34-EXTRACT-RAG: spoken clock times, k-amounts, compound
digit/word Indian amounts, phone grouping, period phrases,
Indian acronym expansions, mojibake search, HTML-fragment
dispatch, metadata language/date-conflict honesty, media glue,
CSV header honesty, markdown setext/reference links, short
structured shells, table-caption chunk context, citation
date/fraction/k presentation folding.

Failing-first probes on base 552c7cc7: "quarter to four" scored
BM25 0 against 3:45 and "half past three" covered only 1/3 of
3:30 (the hour word alone, so 3:45 scored the same); "5k"/"1.5k"
never met 5000/1500 (an earlier 10k pass was the word rupees);
"1 lakh 50 thousand"/"2 crore 50 lakh" never met their digits;
"+91 98765 43210" never met the bare number; fortnight/14 days,
annual/yearly, daily/per day, quarterly/three months and
p.a./per annum scored 0; GST/EMI/UPI and the other Indian
acronyms never met their expansions, aadhar never met Aadhaar,
km/hr and m/s never met their spelled forms, litres never met
"5 L", favourite/enrolment/fulfilment/whisky missed their
American spellings, and a double-encoded "cafÃ©" chunk was
unfindable by "café". An HTML fragment served as text/plain (or
octet-stream) extracted as raw tags; lang="xx-invalid-!!" was
handed out as the language and a modified date earlier than the
published date was handed out without a word; adjacent
video/audio glued into one markdown link run; a ragged CSV's
warning claimed rows were "trimmed to the header width" when
the grid actually widened, and duplicate/blank headers passed
silently; a setext markdown title was not a title and reference
links were not links; a short FAQ shell (published Q&A under
the 8-word floor) was refused js_only; a table caption chunked
alone, orphaned from its table. Citation quotes differing only
in date spelling (16/12/2026 vs 16 Dec 2026), fraction glyph
(½ vs half) or k-amount (5k vs 5000) were refused.
"""
import re

from backend.hybrid_retrieval import (
    bm25_scores,
    keyword_where_document,
    query_term_coverage,
)
from backend.rag import chunk_text, validate_citations
from backend.web_extract import (
    _dispatch,
    extract_csv_document,
    extract_html,
    extract_markdown_document,
)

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


def _page(head="", body=None, title="T", html_attrs=""):
    return extract_html(
        f"<html{html_attrs}><head><title>{title}</title>{head}"
        f"</head><body>{body or '<article><p>' + BODY + '</p></article>'}"
        "</body></html>",
        "https://example.com/a/page")


# --- search: spoken clock times ---------------------------------------

def test_spoken_times_meet_clock_times():
    _pairs([
        ("quarter to four", "3:45 train"),
        ("3:45 train", "quarter to four"),
        ("five to four", "3:55 train"),
        ("ten to five", "4:50 class"),
        ("half past three", "3:30 meeting"),
        ("3:30 meeting", "half past three"),
        ("quarter past three", "15:15 meeting"),
        ("twenty-five past three", "3:25 meeting"),
        ("twenty past three pm", "15:20 meeting"),
        ("half past three in the afternoon", "15:30 meeting"),
    ])
    assert query_term_coverage(
        "half past three", "3:30 meeting") == 1.0
    assert query_term_coverage(
        "quarter to four train", "3:45 train") == 1.0
    # The right minute outranks the wrong one (the hour word
    # alone used to make 3:45 score like 3:30).
    assert _score("half past three", "3:30 meeting") > \
        _score("half past three", "3:45 meeting")


# --- search: k-amounts and compound Indian amounts --------------------

def test_k_amounts_meet_digits():
    _pairs([
        ("5k", "5000 items"),
        ("5000", "5k items"),
        ("1.5k", "1500 items"),
        ("1500", "1.5k items"),
        ("2.5k salary", "2500 salary"),
        ("₹5k", "5000 rupees"),
        ("10k", "10000"),
        ("100 crore", "1 billion rupees"),
        ("1 billion", "100 crore rupees"),
        ("1500000", "1.5 million people"),
    ])
    assert _score("5k", "6000 items") == 0
    # 5kg is a weight, not five thousand.
    assert _score("5k", "5kg bag") == 0


def test_compound_indian_amounts_meet_digits():
    _pairs([
        ("1 lakh 50 thousand", "150000 rupees"),
        ("150000", "1 lakh 50 thousand rupees"),
        ("2 crore 50 lakh", "25000000 rupees"),
        ("1 crore 50 lakh 25 thousand", "15025000 rupees"),
        ("one lakh 50 thousand", "150000 rupees"),
        ("1 lakh fifty thousand", "150000 rupees"),
    ])
    assert query_term_coverage(
        "1 lakh 50 thousand rupees", "150000 rupees") == 1.0
    # Ascending scales are malformed, never guessed.
    assert _score("50 thousand 1 lakh", "150000 rupees") == 0 or \
        query_term_coverage(
            "50 thousand 1 lakh", "150000 rupees") < 1.0


# --- search: phone grouping -------------------------------------------

def test_phone_groupings_meet():
    _pairs([
        ("+91 98765 43210", "call 9876543210"),
        ("9876543210", "call +91-98765-43210"),
        ("098765 43210", "9876543210"),
        ("98765-43210", "9876543210"),
        ("9876543210", "98765 43210"),
    ])
    assert _score("+91 98765 43210", "call 9876543211") == 0


# --- search: period phrases -------------------------------------------

def test_period_phrases_meet():
    _pairs([
        ("fortnight", "14 days leave"),
        ("14 days", "fortnight leave"),
        ("two weeks", "fortnight stay"),
        ("annual report", "yearly report"),
        ("yearly", "annual report"),
        ("daily wages", "per day wages"),
        ("per day", "daily wages"),
        ("weekly off", "per week off"),
        ("quarterly report", "every three months report"),
        ("half-yearly exam", "every six months exam"),
        ("p.a. interest", "per annum interest"),
        ("per annum", "12% p.a. rate"),
        ("monthly salary", "per month salary"),
    ])
    assert query_term_coverage(
        "quarterly report", "every three months report") == 1.0


# --- search: acronyms, units, spelling variants ------------------------

def test_indian_acronyms_and_variants_meet():
    _pairs([
        ("GST included", "goods and services tax included"),
        ("goods and services tax", "GST included"),
        ("EMI", "equated monthly instalment due"),
        ("equated monthly installment", "EMI due"),
        ("UPI payment", "unified payments interface payment"),
        ("NEFT transfer", "national electronic funds transfer"),
        ("IFSC code", "indian financial system code"),
        ("PAN card", "permanent account number card"),
        ("OTP", "one time password sent"),
        ("KYC documents", "know your customer documents"),
        ("aadhar card", "Aadhaar card"),
        ("km/hr speed", "60 kmph speed"),
        ("kmph", "60 km/hr speed"),
        ("m/s", "metres per second"),
        ("metres per second", "10 m/s wind"),
        ("wt", "weight 5 kg"),
        ("appt", "appointment tomorrow"),
        ("favourite colour", "favorite color"),
        ("enrolment", "enrollment open"),
        ("fulfilment", "fulfillment centre"),
        ("whisky", "whiskey bottle"),
        ("litres", "5 L bottle"),
        ("etc", "apples et cetera"),
        ("et cetera", "apples etc."),
    ])
    # PAN the cooking word is not the tax card.
    assert _score("permanent account number", "pan fry the fish") == 0


def test_mojibake_chunk_is_findable():
    _pairs([
        ("café menu", "cafÃ© menu items"),
        ("smart quotes", "â€œsmart quotesâ€\x9d here"),
    ])


# --- extraction: HTML fragments under lying labels ---------------------

def test_html_fragment_served_as_plain_or_generic():
    fragment = (
        "<article><h1>Rain Report</h1><p>" + BODY + "</p>"
        "</article>").encode()
    for content_type in ("text/plain", "application/octet-stream"):
        result = _dispatch(fragment, content_type,
                           "https://example.com/page")
        assert "Rain Report" in result["markdown"]
        assert "<article>" not in result["markdown"]
        assert "monsoon arrived" in result["markdown"]
    # Plain text that merely starts with a comparison stays plain.
    plain = _dispatch(
        b"< 5 percent of the valley towns reported heavy rain "
        b"this week, officials said on Monday morning.",
        "text/plain", "https://example.com/notes")
    assert "5 percent" in plain["markdown"]


# --- extraction: metadata honesty --------------------------------------

def test_invalid_language_does_not_poison_valid_fallback():
    result = _page(
        head="<meta name='dc.language' content='en-IN'>",
        html_attrs=" lang='xx-invalid-!!'")
    assert result["metadata"]["language"] == "en-IN"
    result = _page(html_attrs=" lang='en_IN'")
    assert result["metadata"]["language"] == "en-IN"
    result = _page(html_attrs=" lang='hi'")
    assert result["metadata"]["language"] == "hi"


def test_modified_before_published_is_not_handed_out():
    result = _page(head=(
        "<meta property='article:published_time' "
        "content='2026-12-16'>"
        "<meta property='article:modified_time' "
        "content='2026-01-01'>"))
    assert result["metadata"]["published"] == "2026-12-16"
    assert result["metadata"]["modified"] == ""
    assert any("modified" in w for w in result["warnings"])


def test_adjacent_media_links_do_not_glue():
    result = _page(body=(
        "<article><p>" + BODY + "</p>"
        "<video src='/v.mp4'></video>"
        "<audio src='/a.mp3'></audio></article>"))
    assert "[Video](https://example.com/v.mp4) " \
        "[Audio](https://example.com/a.mp3)" in result["markdown"]


# --- extraction: CSV honesty -------------------------------------------

def test_csv_ragged_warning_says_what_happened():
    result = extract_csv_document(
        "a,b,c\n1,2\n3,4,5,6\n", "https://e.com/d.csv")
    joined = " ".join(result["warnings"])
    assert "trimmed to the header width" not in joined
    assert "widened" in joined or "padded" in joined


def test_csv_duplicate_and_blank_headers_are_stated():
    result = extract_csv_document(
        "name,name,\nAsha,Pune,x\n", "https://e.com/d.csv")
    joined = " ".join(result["warnings"]).lower()
    assert "duplicate" in joined
    assert "blank" in joined


# --- extraction: markdown shapes ---------------------------------------

def test_markdown_setext_title_and_headings():
    result = extract_markdown_document(
        "Rain Report\n===========\n\nBody paragraph here.\n\n"
        "Section One\n-----------\n\nMore text here.\n",
        "https://e.com/doc.md")
    assert result["title"] == "Rain Report"
    assert [(h["level"], h["text"]) for h in result["headings"]] == [
        (1, "Rain Report"), (2, "Section One")]


def test_markdown_reference_links_are_links():
    result = extract_markdown_document(
        "# Title\n\nSee [the report][r1] and [the site].\n\n"
        "[r1]: https://example.com/report \"Report\"\n"
        "[the site]: https://example.com/\n",
        "https://e.com/doc.md")
    urls = {link["url"] for link in result["links"]}
    assert "https://example.com/report" in urls
    assert "https://example.com/" in urls


# --- extraction: short structured shell --------------------------------

def test_short_faq_shell_is_published_content():
    result = _page(
        head=("<script type='application/ld+json'>"
              '{"@type":"FAQPage","mainEntity":[{"@type":'
              '"Question","name":"What is rain?",'
              '"acceptedAnswer":{"@type":"Answer",'
              '"text":"Water falling."}}]}</script>'),
        body="<div id='root'></div><script src='/app.js'></script>")
    assert "What is rain?" in result["markdown"]
    assert "Water falling." in result["markdown"]
    assert any("structured data" in w for w in result["warnings"])


# --- chunk context: caption stays with its table ------------------------

def test_table_caption_chunks_with_its_table():
    text = (
        "Table 1: Rainfall by month in the valley region\n\n"
        "| Month | Rain |\n|---|---|\n"
        + "\n".join(
            f"| Month{i} | {i * 10} mm of rain in valley |"
            for i in range(30)))
    chunks = chunk_text(text, chunk_size=100, overlap=10)
    assert chunks
    assert "Table 1" in chunks[0]
    assert "| Month0 |" in chunks[0]
    assert not any(
        chunk.strip().startswith("Table 1")
        and "| Month" not in chunk for chunk in chunks)


# --- citation presentation folding --------------------------------------

def _cite(quote, source):
    chunks = [{"file_id": "s1", "chunk_index": 0, "text": source}]
    return validate_citations(
        [{"quote": quote, "file_id": "s1"}], chunks
    )["citations"][0]["match"]


def test_citation_date_fraction_and_k_presentation():
    source = ("The report dated 16/12/2026 said half the amount "
              "of 5000 rupees was paid at half past three pm.")
    assert _cite("dated 16 Dec 2026 said", source) == "normalized"
    assert _cite("dated December 16, 2026 said", source) == \
        "normalized"
    assert _cite("dated 2026-12-16 said", source) == "normalized"
    assert _cite("said ½ the amount", source) == "normalized"
    assert _cite("amount of 5k rupees", source) == "normalized"
    assert _cite("paid at 15:30", source) == "normalized"
    # A different date/amount still proves nothing.
    assert _cite("dated 17 Dec 2026 said", source) == "none"
    assert _cite("amount of 6k rupees", source) == "none"
    # A spoken time without meridiem does not prove 15:30.
    assert _cite("paid at half past three",
                 "He paid at 15:30 sharp today.") == "none"
