"""P39-EXTRACT-RAG: renamed-place continuation, everyday
acronyms/shortenings, logout/rakhi/non-veg spellings;
file-upload fields, download/hreflang link metadata, track
captions in markdown, frontmatter draft/categories and
structured dropped fields (used condition, warranty,
previous start date, book format, course code/credits,
business payment/map, apartment floor/year, release notes);
headed math, definition-list and admonition chunk context;
citation folding for the new families plus citation markers
(normalized, never exact).

Failing-first probes on base 19decf52: gurgaon/gurugram,
baroda/vadodara, cochin/kochi, trivandrum/
thiruvananthapuram, mysore/mysuru, orissa/odisha,
pondicherry/puducherry, vizag/visakhapatnam, hubli/
hubballi, belgaum/belagavi, uttaranchal/uttarakhand and
mrp/cod/bp/opd/icu/bmi/pnr/phd/rbi/isro, hosp/acct/capt,
centigrade/celsius, inr/rupees, lac/lakh, logout/log out,
rakhi/raksha bandhan, non veg/nonvegetarian covered only
partly. A required file-upload field vanished whole; a
download filename and hreflang were dropped from the link
record; caption tracks stated in links, not markdown;
frontmatter draft:true read as published and categories
were dropped. A headed math block's continuation chunk
opened mid-line with no $$ fence, a definition list split
between term and definition, and an admonition's
continuation lost its [!NOTE] kind.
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
        assert query_term_coverage(query, doc) == 1.0, (query, doc)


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


# --- search: renamed places, continued -------------------------------------

def test_renamed_place_aliases_continued():
    _pairs([
        ("gurgaon office", "gurugram office"),
        ("gurugram office", "gurgaon office"),
        ("baroda station", "vadodara station"),
        ("vadodara station", "baroda station"),
        ("cochin port", "kochi port"),
        ("trivandrum airport", "thiruvananthapuram airport"),
        ("thiruvananthapuram airport", "trivandrum airport"),
        ("mysore palace", "mysuru palace"),
        ("orissa coast", "odisha coast"),
        ("odisha coast", "orissa coast"),
        ("pondicherry beach", "puducherry beach"),
        ("vizag port", "visakhapatnam port"),
        ("visakhapatnam port", "vizag port"),
        ("gauhati station", "guwahati station"),
        ("hubli station", "hubballi station"),
        ("belgaum fort", "belagavi fort"),
        ("gulbarga fort", "kalaburagi fort"),
        ("uttaranchal hills", "uttarakhand hills"),
    ])


# --- search: everyday acronyms ----------------------------------------------

def test_everyday_acronyms():
    _pairs([
        ("mrp 500 rupees", "maximum retail price 500 rupees"),
        ("maximum retail price 500", "mrp 500 rupees"),
        ("cod available here", "cash on delivery available here"),
        ("cash on delivery available", "cod available here"),
        ("bp checkup today", "blood pressure checkup today"),
        ("blood pressure checkup", "bp checkup today"),
        ("opd timing morning", "outpatient department timing morning"),
        ("outpatient department timing", "opd timing morning"),
        ("icu bed available", "intensive care unit bed available"),
        ("bmi chart values", "body mass index chart values"),
        ("pnr status check", "passenger name record status check"),
        ("phd thesis submitted",
         "doctor of philosophy thesis submitted"),
        ("doctor of philosophy thesis", "phd thesis submitted"),
        ("rbi circular issued",
         "reserve bank of india circular issued"),
        ("reserve bank of india circular", "rbi circular issued"),
        ("isro launch today",
         "indian space research organisation launch today"),
        ("indian space research organization launch",
         "isro launch today"),
    ])


# --- search: shortenings and spelling families ------------------------------

def test_shortenings_and_spelling_families():
    _pairs([
        ("hosp emergency ward", "hospital emergency ward"),
        ("hospital emergency ward", "hosp emergency ward"),
        ("acct number details", "account number details"),
        ("capt sharma posted", "captain sharma posted"),
        ("celsius temperature today",
         "centigrade temperature today"),
        ("centigrade temperature", "celsius temperature today"),
        ("500 rupees only", "inr 500 only"),
        ("inr 500 only", "500 rupees only"),
        ("lakh rupees prize", "lac rupees prize"),
        ("lac rupees prize", "lakh rupees prize"),
        ("logout button clicked", "log out button clicked"),
        ("log out button", "logout button clicked"),
        ("rakhi festival holiday",
         "raksha bandhan festival holiday"),
        ("raksha bandhan festival", "rakhi festival holiday"),
        ("non veg food served", "nonvegetarian food served"),
        ("nonvegetarian food", "non-veg food served"),
        ("non vegetarian food", "non veg food served"),
    ])


# --- extraction: file upload, link metadata, tracks -------------------------

def test_file_upload_field_stated_without_value():
    result = _page(body=(
        f"<article><p>{BODY}</p><form>"
        "<label>Photo upload <input type='file' name='photo' "
        "accept='image/*' required></label>"
        "<label>Resume <input type='file' name='resume' "
        "accept='.pdf,.docx' multiple></label>"
        "</form></article>"))
    markdown = result["markdown"]
    assert "Photo upload" in markdown
    assert "image/*" in markdown
    assert "required" in markdown
    assert "Resume" in markdown
    assert ".pdf" in markdown


def test_download_and_hreflang_link_metadata():
    result = _page(body=(
        f"<article><p>{BODY}</p>"
        "<p><a href='/guide.pdf' download='monsoon-guide.pdf'>"
        "Download guide</a> "
        "<a href='/hindi' hreflang='hi'>Hindi version</a></p>"
        "</article>"))
    links = {link["url"]: link for link in result["links"]}
    guide = links["https://example.com/guide.pdf"]
    assert guide.get("download") == "monsoon-guide.pdf"
    hindi = links["https://example.com/hindi"]
    assert hindi.get("hreflang") == "hi"


def test_track_captions_in_markdown():
    result = _page(body=(
        f"<article><p>{BODY}</p>"
        "<audio controls src='/rain.mp3'>"
        "<track kind='captions' src='/rain.vtt' srclang='en' "
        "label='English'></audio>"
        "<video controls><source src='/rain.mp4'>"
        "<track kind='subtitles' src='/subs.vtt' srclang='hi' "
        "label='Hindi'></video></article>"))
    markdown = result["markdown"]
    assert "https://example.com/rain.vtt" in markdown
    assert "English" in markdown
    assert "https://example.com/subs.vtt" in markdown
    assert "Hindi" in markdown


def test_frontmatter_draft_and_categories():
    result = extract_markdown_document(
        "---\ntitle: Monsoon Guide\ndraft: true\n"
        "categories: [weather, hills]\ntags: [rain]\n---\n"
        f"# Guide\n\n{BODY}\n",
        "https://example.com/doc.md")
    assert any("draft" in warning.casefold()
               for warning in result["warnings"]), result["warnings"]
    keywords = result["metadata"]["keywords"]
    assert "weather" in keywords and "rain" in keywords, keywords
    # A published document states no draft warning.
    published = extract_markdown_document(
        f"---\ntitle: Guide\ndraft: false\n---\n# Guide\n\n{BODY}\n",
        "https://example.com/doc.md")
    assert not any("draft" in warning.casefold()
                   for warning in published["warnings"])


# --- extraction: structured honesty ------------------------------------------

def test_product_condition_warranty_event_previous_book_format():
    product = _shell(
        '{"@type":"Product","name":"Rain Jacket",'
        '"offers":{"@type":"Offer","price":999,'
        '"priceCurrency":"INR",'
        '"itemCondition":"https://schema.org/UsedCondition",'
        '"warranty":{"@type":"WarrantyPromise",'
        '"durationOfWarranty":{"@type":"QuantitativeValue",'
        '"value":2,"unitText":"years"}}}}')
    markdown = product["markdown"]
    assert "Used" in markdown, markdown
    assert "arranty" in markdown and "2 years" in markdown, markdown

    event = _shell(
        '{"@type":"Event","name":"Monsoon Fest",'
        '"startDate":"2026-12-20",'
        '"previousStartDate":"2026-12-10",'
        '"eventStatus":"https://schema.org/EventPostponed"}')
    markdown = event["markdown"]
    assert "2026-12-10" in markdown, markdown

    book = _shell(
        '{"@type":"Book","name":"Hill Tales",'
        '"author":{"@type":"Person","name":"Asha Rao"},'
        '"isbn":"9781234567890","numberOfPages":320,'
        '"bookFormat":"https://schema.org/Hardcover"}')
    assert "Hardcover" in book["markdown"], book["markdown"]


def test_course_business_apartment_software_fields():
    course = _shell(
        '{"@type":"Course","name":"Data Basics",'
        '"description":"Learn data",'
        '"provider":{"@type":"Organization","name":"Open School"},'
        '"courseCode":"DA101","numberOfCredits":4,'
        '"hasCourseInstance":{"@type":"CourseInstance",'
        '"courseMode":"online"}}')
    markdown = course["markdown"]
    assert "DA101" in markdown, markdown
    assert "redits" in markdown and "4" in markdown, markdown

    biz = _shell(
        '{"@type":"Restaurant","name":"Dosa House",'
        '"telephone":"+91-9876543210",'
        '"address":{"@type":"PostalAddress",'
        '"addressLocality":"Pune"},'
        '"paymentAccepted":"Cash, UPI",'
        '"currenciesAccepted":"INR",'
        '"hasMap":"https://example.com/map",'
        '"foundingDate":"1998"}')
    markdown = biz["markdown"]
    assert "Cash, UPI" in markdown, markdown
    assert "INR" in markdown, markdown
    assert "https://example.com/map" in markdown, markdown
    assert "1998" in markdown, markdown

    apartment = _shell(
        '{"@type":"Apartment","name":"2BHK in Pune",'
        '"numberOfBedrooms":2,"floorLevel":"3",'
        '"yearBuilt":2015}')
    markdown = apartment["markdown"]
    assert "loor" in markdown and "3" in markdown, markdown
    assert "2015" in markdown, markdown

    software = _shell(
        '{"@type":"SoftwareApplication","name":"RainApp",'
        '"operatingSystem":"Android",'
        '"applicationCategory":"WeatherApplication",'
        '"softwareVersion":"2.1",'
        '"releaseNotes":"Fixed rain alerts",'
        '"datePublished":"2026-01-01",'
        '"offers":{"@type":"Offer","price":0,'
        '"priceCurrency":"INR"}}')
    markdown = software["markdown"]
    assert "Fixed rain alerts" in markdown, markdown
    assert "2026-01-01" in markdown, markdown


# --- chunk context ------------------------------------------------------------

def test_headed_math_chunks_keep_fence():
    text = "# Formula\n\n$$\n" + "\n".join(
        f"x_{i} = rainfall_{i} + hills_{i}" for i in range(80)) \
        + "\n$$"
    chunks = chunk_text(text)
    assert len(chunks) >= 2
    for chunk in chunks:
        assert "# Formula" in chunk, chunk[:200]
        assert "$$" in chunk, chunk[:200]
        for line in chunk.splitlines():
            if line.strip() and not line.startswith("#"):
                assert not line.startswith("+"), chunk[:300]


def test_definition_list_chunks_keep_term():
    text = "# Terms\n\n" + "\n".join(
        f"Term {i}\n: Definition {i} about monsoon rainfall hills"
        for i in range(60))
    chunks = chunk_text(text)
    assert len(chunks) >= 2
    for chunk in chunks:
        assert "# Terms" in chunk, chunk[:200]
        lines = [line for line in chunk.splitlines() if line.strip()]
        body = [line for line in lines if not line.startswith("#")]
        assert body and not body[0].startswith(":"), chunk[:300]
        assert not body[0].startswith("monsoon"), chunk[:300]


def test_admonition_chunks_keep_kind():
    text = "# Note\n\n> [!NOTE]\n" + "\n".join(
        f"> Rainfall line {i} over the green hills and valleys"
        for i in range(60))
    chunks = chunk_text(text)
    assert len(chunks) >= 2
    for chunk in chunks:
        assert "# Note" in chunk, chunk[:200]
        assert "[!NOTE]" in chunk, chunk[:300]


# --- citation folding ----------------------------------------------------------

def test_citation_folding_new_families():
    cases = [
        ("office in gurgaon city", "office in gurugram city"),
        ("station at baroda junction",
         "station at vadodara junction"),
        ("maximum retail price 500", "mrp 500 rupees only"),
        ("cash on delivery available", "cod available here today"),
        ("blood pressure checkup today", "bp checkup today morning"),
        ("price 500 rupees only", "price inr 500 only"),
        ("lakh rupees prize won", "lac rupees prize won"),
        ("logout button clicked now", "log out button clicked now"),
        ("rakhi festival holiday",
         "raksha bandhan festival holiday"),
        ("non vegetarian food served", "non-veg food served hot"),
        # A citation marker is presentation, not quoted words.
        ("monsoon arrived over hills [1]",
         "monsoon arrived over hills today"),
        ("monsoon arrived over hills [^1]",
         "monsoon arrived over hills today"),
    ]
    for quote, source in cases:
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert result["valid"], (quote, source, result)
        assert result["citations"][0]["match"] == "normalized", (
            quote, source)
    # A different city / amount still proves nothing.
    for quote, source in (
            ("office in gurgaon city", "office in kochi city"),
            ("maximum retail price 500",
             "maximum retail price 600")):
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert not result["valid"], (quote, source)
