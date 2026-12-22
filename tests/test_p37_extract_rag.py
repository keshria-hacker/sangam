"""P37-EXTRACT-RAG: period adverbs (every day/daily), glued
rs/litre, degree/country acronyms, address shortenings,
compass/pincode/cannot compounds, kWh, cubic units, serial/
reference-number phrases; markdown autolinks and reference
link/image titles, lettered/roman ordered lists, datalist
options and input constraints, structured rating scale and
dropped published fields, headed code-fence chunk context,
charset label aliases; citation folding for the new families.

Failing-first probes on base 4ca884ad: "every day" scored BM25
0 against "daily" (and every week/month/year, hourly);
"500rs"/"rs500"/"2l" never met rupees/litres; btech/usa/inst/
extn/blk/flr/etc/paisa/kwh scored 0 against their spellings;
southwest/pincode/cannot never met the spaced forms. A
markdown autolink <https://...> vanished entirely; a
reference image lost its alt and was not an image; link
titles were dropped. An <ol type='A'> rendered "1." "2." — a
different label than published. Datalist options and input
required/min/max/help were dropped. ClaimReview stated
"Rating: 2" with the /5 scale dropped. A headed code fence's
continuation chunk lost the fence and its language.
"""
import re

from backend.hybrid_retrieval import (
    bm25_scores,
    keyword_where_document,
    query_term_coverage,
)
from backend.ingest_url import decode_body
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
        # Every query term is met, not only a shared word
        # ("institute campus" scoring via "campus" alone
        # would hide the inst gap).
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


# --- search: period adverbs ----------------------------------------------

def test_every_period_meets_adverb():
    _pairs([
        ("every day dose", "daily dose"),
        ("daily dose", "every day dose"),
        ("each day dose", "daily dose"),
        ("every week dose", "weekly dose"),
        ("weekly dose", "every week dose"),
        ("every month rent", "monthly rent"),
        ("monthly rent", "every month rent"),
        ("every year report", "annual report"),
        ("annually report", "every year report"),
        ("every quarter report", "quarterly report"),
        ("every hour bus", "hourly bus"),
        ("hourly bus", "every hour bus"),
        ("per hour rate", "hourly rate"),
    ])
    assert query_term_coverage("every day dose", "daily dose") == 1.0
    # A different period is a different fact.
    assert _score("every day", "weekly") == 0
    assert _score("hourly", "daily") == 0


# --- search: glued rs / litre, decimal-duration prefilter -----------------

def test_glued_rs_and_litre():
    _pairs([
        ("500rs fee", "500 rupees fee"),
        ("500 rupees fee", "500rs fee"),
        ("rs500 fee", "500 rupees fee"),
        ("500 rupees fee", "rs500 fee"),
        ("Rs.500 fee", "500 rupees fee"),
        ("2l milk", "2 litres milk"),
        ("2 litres milk", "2l milk"),
        ("5L water", "5 litres water"),
    ])


def test_decimal_duration_prefilter():
    _pairs([
        ("1.5 hours journey", "90 minutes journey"),
        ("90 minutes journey", "1.5 hours journey"),
        ("2.5 hours film", "150 minutes film"),
        ("150 minutes film", "2.5 hours film"),
    ])


# --- search: acronyms and shortenings -------------------------------------

def test_degree_and_country_acronyms():
    _pairs([
        ("bachelor of technology degree", "B.Tech degree"),
        ("B.Tech degree", "bachelor of technology degree"),
        ("btech degree", "bachelor of technology degree"),
        ("master of technology degree", "M.Tech degree"),
        ("bachelor of science degree", "B.Sc degree"),
        ("master of science degree", "M.Sc degree"),
        ("bachelor of commerce degree", "B.Com degree"),
        ("master of business administration", "MBA course"),
        ("bachelor of medicine degree", "MBBS degree"),
        ("united states trip", "USA trip"),
        ("USA trip", "united states trip"),
        ("united kingdom trip", "UK trip"),
        ("united arab emirates trip", "UAE trip"),
    ])


def test_address_and_everyday_shortenings():
    _pairs([
        ("institute campus", "inst campus"),
        ("inst campus", "institute campus"),
        ("association meeting", "assoc meeting"),
        ("extension colony", "extn colony"),
        ("extn colony", "extension colony"),
        ("block a flats", "blk a flats"),
        ("floor 3 office", "flr 3 office"),
        ("etcetera items", "etc items"),
        ("etc items", "etcetera items"),
        ("paise coin", "paisa coin"),
        ("paisa coin", "paise coin"),
        ("kilowatt hour bill", "kWh bill"),
        ("kWh bill", "kilowatt hour bill"),
        ("cubic metre volume", "cu m volume"),
        ("cu m volume", "cubic metre volume"),
        ("cubic feet volume", "cu ft volume"),
        ("serial number 5", "sl no 5"),
        ("sl no 5", "serial number 5"),
        ("reference number 5", "ref no 5"),
        ("ref no 5", "reference number 5"),
    ])


def test_space_compound_siblings():
    _pairs([
        ("southwest region", "south west region"),
        ("south west region", "southwest region"),
        ("northeast region", "north east region"),
        ("southeast region", "south east region"),
        ("northwest region", "north west region"),
        ("pincode 110001", "pin code 110001"),
        ("pin code 110001", "pincode 110001"),
        ("cannot go", "can not go"),
        ("can not go", "cannot go"),
    ])


# --- extraction: markdown autolinks / reference titles --------------------

def test_markdown_autolinks_survive():
    result = extract_markdown_document(
        f"# Guide\n\n{BODY} Visit <https://example.com/rain> or "
        "mail <help@example.com> today.\n",
        "https://example.com/doc.md")
    assert "https://example.com/rain" in result["markdown"]
    assert "help@example.com" in result["markdown"]
    urls = {link["url"] for link in result["links"]}
    assert "https://example.com/rain" in urls
    assert "mailto:help@example.com" in urls
    # An autolink inside a code fence stays verbatim, not a link.
    fenced = extract_markdown_document(
        f"# Guide\n\n{BODY}\n\n```\n<https://example.com/code>\n```\n",
        "https://example.com/doc.md")
    assert "<https://example.com/code>" in fenced["markdown"]
    assert all("code" not in link["url"]
               for link in fenced["links"])


def test_reference_link_and_image_titles():
    result = extract_markdown_document(
        f"# Guide\n\n{BODY} See [the rainfall guide][rg] and "
        "![hill photo][hp] and [inline](https://example.com/in "
        "\"Inline Title\") today.\n\n"
        "[rg]: https://example.com/rain \"Rain Guide\"\n"
        "[hp]: https://example.com/hill.jpg 'Hill Title'\n",
        "https://example.com/doc.md")
    by_url = {link["url"]: link for link in result["links"]}
    assert by_url["https://example.com/rain"]["title"] == "Rain Guide"
    assert by_url["https://example.com/rain"]["text"] == \
        "the rainfall guide"
    assert by_url["https://example.com/in"]["title"] == "Inline Title"
    images = {image["url"]: image for image in result["images"]}
    assert images["https://example.com/hill.jpg"]["alt"] == "hill photo"


# --- extraction: lettered / roman ordered lists ---------------------------

def test_lettered_and_roman_lists_keep_labels():
    result = _page(body=(
        f"<article><p>{BODY}</p>"
        "<ol type='A'><li>Alpha item</li><li>Beta item</li>"
        "<li>Gamma item</li></ol>"
        "<ol type='i' start='3'><li>Third point</li>"
        "<li>Fourth point</li></ol>"
        "<ol type='I'><li>First chapter</li>"
        "<li>Second chapter</li></ol></article>"))
    markdown = result["markdown"]
    assert "A. Alpha item" in markdown
    assert "B. Beta item" in markdown
    assert "C. Gamma item" in markdown
    assert "iii. Third point" in markdown
    assert "iv. Fourth point" in markdown
    assert "I. First chapter" in markdown
    assert "II. Second chapter" in markdown


# --- extraction: datalist + input constraints -----------------------------

def test_datalist_options_and_input_constraints():
    options = "".join(
        f"<option value='City{i}'></option>" for i in range(60))
    result = _page(body=(
        f"<article><p>{BODY}</p><form>"
        "<label for='city'>City</label>"
        "<input id='city' list='cities' value='Kochi'>"
        f"<datalist id='cities'>{options}</datalist>"
        "<label for='age'>Age</label>"
        "<input id='age' type='number' min='18' max='99' "
        "required value='21'>"
        "<label for='email'>Email</label>"
        "<input id='email' type='email' "
        "placeholder='you@example.com' aria-describedby='eh'>"
        "<p id='eh'>We never share your email address.</p>"
        "</form></article>"))
    markdown = result["markdown"]
    assert "City0" in markdown and "City49" in markdown
    # The option cap states its true total.
    assert "10 more" in markdown or "60" in markdown
    assert "required" in markdown
    assert "18" in markdown and "99" in markdown
    assert "you@example.com" in markdown
    assert "We never share your email address." in markdown


# --- extraction: structured honesty ---------------------------------------

def test_claim_review_rating_scale_and_source():
    result = _shell(
        '{"@type":"ClaimReview",'
        '"claimReviewed":"Rainfall doubled in June",'
        '"author":{"@type":"Organization","name":"Fact Check Team"},'
        '"reviewRating":{"@type":"Rating","ratingValue":2,'
        '"bestRating":5,"worstRating":1,'
        '"alternateName":"Mostly false"},'
        '"itemReviewed":{"@type":"CreativeWork",'
        '"author":{"@type":"Person","name":"Viral Post"},'
        '"datePublished":"2026-06-01"},'
        '"datePublished":"2026-06-05"}')
    markdown = result["markdown"]
    assert "Rating: 2 / 5" in markdown
    assert "Viral Post" in markdown
    assert "2026-06-01" in markdown


def test_structured_dropped_fields_stated():
    article = _shell(
        '{"@type":"NewsArticle","headline":"Monsoon arrives",'
        '"author":{"@type":"Person","name":"Asha Rao"},'
        '"datePublished":"2026-06-01","dateModified":"2026-06-02",'
        '"articleSection":"Weather","keywords":"monsoon, rainfall",'
        '"dateline":"KOCHI",'
        '"publisher":{"@type":"Organization","name":"Daily News"}}')
    assert "2026-06-02" in article["markdown"]
    assert "monsoon, rainfall" in article["markdown"]
    assert "KOCHI" in article["markdown"]

    recipe = _shell(
        '{"@type":"Recipe","name":"Masala Dosa",'
        '"recipeIngredient":["rice batter"],'
        '"recipeInstructions":[{"@type":"HowToStep",'
        '"text":"Spread batter"}],'
        '"nutrition":{"@type":"NutritionInformation",'
        '"calories":"250 kcal","proteinContent":"6 g"},'
        '"recipeCategory":"Breakfast","recipeCuisine":"South Indian",'
        '"suitableForDiet":"https://schema.org/VegetarianDiet"}')
    assert "6 g" in recipe["markdown"]
    assert "Breakfast" in recipe["markdown"]
    assert "South Indian" in recipe["markdown"]
    assert "VegetarianDiet" in recipe["markdown"]

    book = _shell(
        '{"@type":"Book","name":"Monsoon Tales",'
        '"author":{"@type":"Person","name":"Asha Rao"},'
        '"isbn":"9781234567890","numberOfPages":320,'
        '"bookEdition":"Second edition","inLanguage":"en"}')
    assert "Second edition" in book["markdown"]

    course = _shell(
        '{"@type":"Course","name":"Data Basics",'
        '"provider":{"@type":"Organization","name":"Open School"},'
        '"hasCourseInstance":{"@type":"CourseInstance",'
        '"courseMode":"online","startDate":"2026-07-01",'
        '"instructor":{"@type":"Person","name":"Asha Rao"}}}')
    assert "Asha Rao" in course["markdown"]

    person = _shell(
        '{"@type":"Person","name":"Asha Rao",'
        '"jobTitle":"Meteorologist",'
        '"alumniOf":{"@type":"Organization",'
        '"name":"Kochi University"},'
        '"knowsAbout":["monsoon","cyclones"]}')
    assert "Kochi University" in person["markdown"]
    assert "monsoon" in person["markdown"]

    org = _shell(
        '{"@type":"Organization","name":"Weather Co",'
        '"foundingDate":"2010","numberOfEmployees":250,'
        '"slogan":"Rain, measured right"}')
    assert "250" in org["markdown"]
    assert "Rain, measured right" in org["markdown"]

    movie = _shell(
        '{"@type":"Movie","name":"Monsoon Film",'
        '"director":{"@type":"Person","name":"Asha Rao"},'
        '"duration":"PT2H","genre":"Drama"}')
    assert "Drama" in movie["markdown"]

    howto = _shell(
        '{"@type":"HowTo","name":"Make tea",'
        '"step":[{"@type":"HowToStep","name":"Boil",'
        '"text":"Boil water"}],'
        '"estimatedCost":{"@type":"MonetaryAmount",'
        '"currency":"INR","value":50}}')
    assert "50" in howto["markdown"]
    assert "INR" in howto["markdown"]


# --- chunk context: headed code fence -------------------------------------

def test_headed_code_fence_chunks_keep_fence():
    text = "# Code\n\n```python\n" + "\n".join(
        f"print('rainfall line {i} over the hills')"
        for i in range(80)) + "\n```"
    chunks = chunk_text(text)
    assert len(chunks) >= 2
    for chunk in chunks:
        assert "```python" in chunk, chunk[:200]
        assert chunk.rstrip().endswith("```"), chunk[-200:]


# --- charset label aliases --------------------------------------------------

def test_charset_label_aliases():
    assert "中文" in decode_body(
        "中文测试文章内容气园日本".encode("gb18030"), "gb-18030")
    assert "今日" in decode_body(
        "今日は良い天気です日本語の文章".encode("cp932"),
        "windows-932")
    assert "café" in decode_body(
        "café “rain” résumé".encode("mac_roman"), "x-mac-roman")
    # iso-ir-100 is a windows-1252 label in browsers: smart
    # quotes are quotes, not control characters.
    assert "“rain”" in decode_body(
        "café “rain” résumé".encode("cp1252"), "iso-ir-100")


# --- citation folding -------------------------------------------------------

def test_citation_folding_new_families():
    cases = [
        ("daily dose taken", "every day dose taken"),
        ("every week dose taken", "weekly dose taken"),
        ("fee is 500 rupees", "fee is 500rs only"),
        ("milk 2 litres bottle", "milk 2l bottle"),
        ("bachelor of technology degree", "B.Tech degree course"),
        ("united states trip plan", "USA trip plan"),
        ("institute campus gate", "inst campus gate"),
        ("extension colony road", "extn colony road"),
        ("southwest region map", "south west region map"),
        ("pincode 110001 address", "pin code 110001 address"),
        ("can not go today", "cannot go today"),
        ("kilowatt hour bill due", "kWh bill due"),
        ("serial number 5 listed", "sl no 5 listed"),
        ("etcetera items listed", "etc items listed"),
    ]
    for quote, source in cases:
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert result["valid"], (quote, source, result)
        assert result["citations"][0]["match"] == "normalized", (
            quote, source)
    # A different period still proves nothing.
    result = validate_citations(
        [{"quote": "daily dose taken"}],
        [{"text": "weekly dose taken"}])
    assert not result["valid"]
