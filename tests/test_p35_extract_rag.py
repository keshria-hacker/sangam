"""P35-EXTRACT-RAG: spoken years, STD landlines, frequency
phrases, night/noon spoken times, abbreviation/unit spellings,
published form controls, metadata plain-text honesty,
structured-shell fields, cap-warning coexistence, mojibake
stated in extraction, list-intro/blockquote/tiny-unit chunk
context, inline HTML in markdown, citation folding for the
new families.

Failing-first probes on base 9b7756df: "twenty twenty-six"
scored BM25 0 against 2026 (and the digit query never
prefetched the spoken form); "011-4155 1234" never met the
bare subscriber number; "twice a day" never met "two times
daily"; "9 at night" and "quarter past noon" scored 0;
bldg/hwy/ok/hrs/yrs/sq m/i.e./a/c/w-o and a bare "%" scored
0. A form inside an article extracted nothing at all (label,
select options and textarea default are published content;
password/hidden values must stay out). A JSON-LD description
was handed out with raw HTML in metadata while the markdown
stripped it, a two-author structured line glued the names
("Asha Bala"), microdata author+date glued, and Person
worksFor / Organization url / JobPosting location
requirements / HowTo step names were dropped. The markdown
truncation warning (with its true total) was suppressed
whenever another warning contained the word "truncated". A
list intro chunked alone, a long blockquote's continuation
chunks lost the ">" marker, and a tiny claim paragraph
chunked alone before an oversized paragraph. Inline HTML in
a markdown document stayed verbatim and its links were not
links.
"""
import re

from backend.hybrid_retrieval import (
    bm25_scores,
    keyword_where_document,
    query_term_coverage,
)
from backend.rag import chunk_text, validate_citations
from backend.web_extract import extract_html, extract_markdown_document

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
        f"<html><head><title>{title}</title>{head}</head><body>"
        f"{body or '<article><p>' + BODY + '</p></article>'}"
        "</body></html>",
        "https://example.com/a/page")


def _shell(obj_json):
    return _page(
        head=f"<script type='application/ld+json'>{obj_json}</script>",
        body="<div id='root'></div>")


# --- search: spoken years ----------------------------------------------

def test_spoken_years_meet_digits():
    _pairs([
        ("twenty twenty-six", "year 2026 report"),
        ("2026", "twenty twenty-six report"),
        ("nineteen ninety-nine", "1999 year"),
        ("1999", "nineteen ninety-nine year"),
        ("twenty oh five", "2005 batch"),
        ("2005", "twenty oh five batch"),
        ("twenty ten", "2010 census"),
        ("nineteen hundred", "1900 census"),
        ("1900", "nineteen hundred census"),
    ])
    assert query_term_coverage(
        "twenty twenty-six report", "2026 report") == 1.0
    # "Twenty twenty" is the spoken 2020; a plain amount
    # (twenty five people) is not a year.
    assert _score("twenty twenty", "2020 year") > 0
    assert _score("twenty five", "2025") == 0


# --- search: STD landlines ---------------------------------------------

def test_std_landlines_meet_subscriber():
    _pairs([
        ("011-4155 1234", "call 41551234 delhi"),
        ("41551234", "call 011 4155 1234"),
        ("+91 11 4155 1234", "011-41551234 office"),
        ("022 4890 1234", "48901234 mumbai"),
        ("080-4719-1234", "47191234 bengaluru"),
        ("47191234", "080 4719 1234"),
    ])
    assert _score("011-4155 1234", "call 41551235 delhi") == 0


# --- search: frequency phrases ------------------------------------------

def test_frequency_phrases_meet():
    _pairs([
        ("twice a day", "two times daily dose"),
        ("two times a day", "twice daily dose"),
        ("thrice", "three times daily"),
        ("once a day", "daily dose"),
        ("twice a week", "two times weekly class"),
        ("every other day", "alternate days dose"),
        ("alternate days", "every two days dose"),
        ("once a month", "monthly payment"),
    ])
    assert query_term_coverage(
        "twice a day dose", "two times daily dose") == 1.0
    assert _score("twice a day", "three times daily") == 0


# --- search: night / noon / midnight spoken times ------------------------

def test_night_noon_midnight_times_meet():
    _pairs([
        ("9 at night", "21:00 meeting"),
        ("21:00", "9 at night meeting"),
        ("quarter past noon", "12:15 lunch"),
        ("half past midnight", "00:30 train"),
        ("quarter to midnight", "23:45 train"),
        ("9 in the evening", "21:00 show"),
    ])
    assert _score("9 at night", "09:00 meeting") == 0


# --- search: abbreviations and unit spellings ----------------------------

def test_abbreviations_and_units_meet():
    _pairs([
        ("bldg", "building office"),
        ("hwy", "highway toll"),
        ("ok", "okay done"),
        ("okay", "ok done"),
        ("hrs", "2 hours wait"),
        ("yrs", "5 years old"),
        ("mos", "6 months old"),
        ("mins", "30 minutes wait"),
        ("sq m", "500 square metres area"),
        ("square metres", "500 sq m area"),
        ("sq km", "10 square kilometres district"),
        ("i.e.", "that is apples"),
        ("viz", "namely apples"),
        ("a/c number", "account number"),
        ("account number", "a/c number"),
        ("without milk", "tea w/o milk"),
        ("percent increase", "% increase reported"),
    ])


# --- extraction: published form controls ---------------------------------

def test_article_form_controls_are_published_content():
    result = _page(body=(
        f"<article><p>{BODY}</p><form>"
        "<label>City <select name='city'><option>Pune</option>"
        "<option selected>Mumbai</option></select></label>"
        "<label>Note <textarea>Published note text</textarea></label>"
        "<label>Name <input type='text' value='Asha Rao'></label>"
        "<input type='hidden' value='hidden-token-value'>"
        "<label>Password <input type='password' "
        "value='secret-password-value'></label>"
        "<button>Submit now</button></form></article>"))
    md = result["markdown"]
    assert "City" in md and "Pune" in md and "Mumbai" in md
    assert "Published note text" in md
    assert "Asha Rao" in md
    # Hidden/password values and button chrome never surface.
    assert "hidden-token-value" not in md
    assert "secret-password-value" not in md
    assert "Submit now" not in md


def test_chrome_form_stays_out():
    result = _page(body=(
        "<nav><form><label>Search site "
        "<input type='search' value='monsoon'></label>"
        "<select><option>All sections</option></select>"
        "</form></nav>"
        f"<article><p>{BODY}</p></article>"))
    assert "Search site" not in result["markdown"]
    assert "All sections" not in result["markdown"]


# --- extraction: metadata plain-text honesty -----------------------------

def test_metadata_description_is_plain_text():
    result = _shell(
        '{"@type":"Product","name":"Kettle",'
        '"description":"<p>Steel <b>kettle</b> &amp; lid.</p>",'
        '"offers":{"price":"999","priceCurrency":"INR"}}')
    assert result["metadata"]["description"] == "Steel kettle & lid."
    result = _page(head=(
        "<meta name='description' "
        "content='Rain &amp; river &lt;report&gt; summary.'>"))
    assert "<report>" not in result["metadata"]["description"]


def test_structured_author_list_does_not_glue():
    result = _shell(
        '{"@type":"Article","headline":"Head",'
        '"description":"Desc text here.",'
        '"author":[{"name":"Asha Rao"},{"name":"Bala Rao"}],'
        '"datePublished":"2026-12-16"}')
    assert "Asha Rao, Bala Rao" in result["markdown"]
    assert "Asha Rao Bala Rao" not in result["markdown"]


def test_microdata_fields_do_not_glue():
    result = _page(body=(
        "<article itemscope itemtype='https://schema.org/Article'>"
        f"<h1 itemprop='headline'>Micro Head</h1><p>{BODY}</p>"
        "<span itemprop='author'>Asha Rao</span>"
        "<time itemprop='datePublished' "
        "datetime='2026-12-16'>16 Dec</time></article>"))
    assert "Asha Rao16 Dec" not in result["markdown"]
    assert "Asha Rao" in result["markdown"]


def test_structured_shell_fields_not_dropped():
    person = _shell(
        '{"@type":"Person","name":"Asha Rao","jobTitle":"Teacher",'
        '"worksFor":{"name":"Valley School"},'
        '"description":"Teaches maths."}')
    assert "Valley School" in person["markdown"]
    org = _shell(
        '{"@type":"Organization","name":"Valley Trust",'
        '"description":"We run schools in the valley.",'
        '"url":"https://trust.example","email":"hi@trust.example"}')
    assert "https://trust.example" in org["markdown"]
    job = _shell(
        '{"@type":"JobPosting","title":"Teacher",'
        '"description":"Teach maths in the valley school.",'
        '"jobLocationType":"TELECOMMUTE",'
        '"applicantLocationRequirements":{"name":"India"}}')
    assert "India" in job["markdown"]
    howto = _shell(
        '{"@type":"HowTo","name":"Make tea","step":['
        '{"@type":"HowToStep","name":"Boil the water",'
        '"text":"Use a kettle."}]}')
    assert "Boil the water" in howto["markdown"]


# --- extraction: cap warnings coexist, mojibake stated -------------------

def test_markdown_truncation_total_stated_beside_other_caps():
    body = ("<article><p>" + BODY + "</p>"
            + "".join(f"<pre>code {i} " + "x" * 25_000 + "</pre>"
                      for i in range(6)) + "</article>")
    result = _page(body=body)
    assert result["truncated"] is True
    joined = " ".join(result["warnings"])
    assert "code blocks are truncated" in joined
    assert "full text is" in joined


def test_double_encoded_page_text_is_stated_not_rewritten():
    result = _page(body=(
        "<article><p>Le cafÃ© du village sert le meilleur "
        "cafÃ© de la vallÃ©e, disent les habitants du "
        "village chaque matin depuis des annÃ©es.</p></article>"))
    assert any("double-encoded" in w for w in result["warnings"])
    # Stated, not silently rewritten.
    assert "cafÃ©" in result["markdown"]


# --- chunk context ---------------------------------------------------------

def test_list_intro_chunks_with_its_list():
    text = ("Shopping list for the week:\n\n"
            + "\n".join(
                f"- Item {i} with several descriptive words"
                for i in range(60)))
    chunks = chunk_text(text, chunk_size=100, overlap=10)
    assert chunks
    assert "Shopping list" in chunks[0]
    assert "- Item 0" in chunks[0]
    assert not any(
        chunk.strip() == "Shopping list for the week:"
        for chunk in chunks)


def test_blockquote_continuation_keeps_marker():
    text = "> " + "quoted wisdom words here " * 80
    chunks = chunk_text(text, chunk_size=100, overlap=10)
    assert len(chunks) > 1
    assert all(chunk.lstrip().startswith(">") for chunk in chunks)


def test_tiny_claim_chunks_with_following_body():
    text = ("The fee is 500 rupees.[^1]\n\n"
            + "Filler sentence words here. " * 80
            + "\n\n[^1]: Source note details.")
    chunks = chunk_text(text, chunk_size=100, overlap=10)
    assert "The fee is 500 rupees" in chunks[0]
    assert "Filler" in chunks[0]
    assert not any(
        chunk.strip() == "The fee is 500 rupees.[^1]"
        for chunk in chunks)


# --- markdown inline HTML ----------------------------------------------------

def test_markdown_inline_html_is_converted():
    result = extract_markdown_document(
        "# Title\n\nInline <strong>bold html</strong> and "
        "<a href='https://example.com/x'>html link</a> and "
        "<em>soft</em> <code>code bit</code>.\n\n"
        "```\n<strong>not html</strong>\n```\n",
        "https://example.com/doc.md")
    md = result["markdown"]
    assert "**bold html**" in md
    assert "[html link](https://example.com/x)" in md
    assert "*soft*" in md
    assert "`code bit`" in md
    # Fenced code stays verbatim.
    assert "<strong>not html</strong>" in md
    urls = {link["url"] for link in result["links"]}
    assert "https://example.com/x" in urls


# --- citation presentation folding -------------------------------------------

def _cite(quote, source):
    chunks = [{"file_id": "s1", "chunk_index": 0, "text": source}]
    return validate_citations(
        [{"quote": quote, "file_id": "s1"}], chunks
    )["citations"][0]["match"]


def test_citation_new_presentation_families():
    assert _cite("in twenty twenty-six year",
                 "in 2026 year report") == "normalized"
    assert _cite("call 011-4155 1234 now",
                 "call 41551234 now please") == "normalized"
    assert _cite("twice a day dose",
                 "two times daily dose") == "normalized"
    assert _cite("at 9 at night sharp",
                 "at 21:00 sharp today") == "normalized"
    assert _cite("okay done today",
                 "ok done today now") == "normalized"
    assert _cite("500 square metres area",
                 "500 sq m area total") == "normalized"
    # Different values still prove nothing.
    assert _cite("in twenty twenty-seven year",
                 "in 2026 year report") == "none"
    assert _cite("call 011-4155 1235 now",
                 "call 41551234 now please") == "none"
    assert _cite("twice a day dose",
                 "three times daily dose") == "none"
