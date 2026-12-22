"""P38-EXTRACT-RAG: numeric/written date canonicals in search
(citation folding already knew dates since P34; BM25 did not),
renamed-city and festival aliases, unit-plural shortenings,
glued watt/volt, finance acronyms, form-field phrases and
space compounds; optgroup labels, <output>, del/ins dates,
markdown image titles and structured dropped fields (a
cancelled event read as happening); headed blockquote/table
and setext chunk context; citation folding for the new
families (normalized, never exact).

Failing-first probes on base b960da7f: "16 December 2026"
covered only 0.75 against "16/12/2026" (the date itself was
unmatched); bangalore/bengaluru, deepavali/diwali, gms/cms/
mtrs/mths/kms/mls/ltrs, 60w/220v (220v prefetched nothing),
itr/tds/pf/sip/bhk/veg, ph no/email id, online/on line
scored or covered incompletely. An optgroup's state labels
and an <output> total vanished; a ClaimReview-style scale
sibling: EventCancelled was dropped so a cancelled event
read as on; Apartment bedrooms, Job skills, Recipe fat/
carbs, Product colour/weight were dropped. A headed
blockquote's continuation chunk opened mid-line ("30 over
the hills") with no heading and no quote marker.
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


# --- search: date canonicals ----------------------------------------------

def test_numeric_and_written_dates_meet():
    _pairs([
        ("16 December 2026 meeting", "meeting on 16/12/2026"),
        ("16/12/2026 meeting", "meeting on 16 December 2026"),
        ("December 16 2026 meeting", "16/12/2026 meeting"),
        ("16-12-2026 meeting", "16 December 2026 meeting"),
        ("2026-12-16 meeting", "16 December 2026 meeting"),
        ("16 December 2026 meeting", "2026-12-16 meeting"),
        ("16.12.2026 meeting", "16 Dec 2026 meeting"),
        ("16th December 2026 meeting", "16/12/2026 meeting"),
        ("16-Dec-2026 meeting", "16 December 2026 meeting"),
        ("16 December meeting", "16/12 meeting"),
        ("16/12 meeting", "16 December meeting"),
    ])
    # A different date is a different fact; an impossible date
    # is not a date at all (31 February never meets 28 Feb).
    assert _score("16 December 2026", "17/12/2026") == 0 or \
        query_term_coverage("16 December 2026", "17/12/2026") < 1.0
    assert query_term_coverage(
        "31 February 2026 meeting", "28/02/2026 meeting") < 1.0


# --- search: renamed cities / festivals / titles ---------------------------

def test_renamed_city_and_festival_aliases():
    _pairs([
        ("bangalore office", "bengaluru office"),
        ("bengaluru office", "bangalore office"),
        ("bombay port", "mumbai port"),
        ("mumbai port", "bombay port"),
        ("madras court", "chennai court"),
        ("calcutta metro", "kolkata metro"),
        ("banaras ghat", "varanasi ghat"),
        ("allahabad station", "prayagraj station"),
        ("poona station", "pune station"),
        ("deepavali festival", "diwali festival"),
        ("diwali festival", "deepavali festival"),
        ("dussehra festival", "dasara festival"),
        ("shri ram temple", "sri ram temple"),
        ("smt sita devi", "shrimati sita devi"),
        ("adv sharma office", "advocate sharma office"),
        ("engr sharma office", "engineer sharma office"),
        ("veg thali", "vegetarian thali"),
        ("vegetarian thali", "veg thali"),
        ("agri loan", "agriculture loan"),
        ("birth certificate copy", "birth cert copy"),
    ])


# --- search: unit plurals, glued watt/volt, speed phrases ------------------

def test_unit_plural_shortenings_and_glued_electric():
    _pairs([
        ("500 gms sugar", "500 grams sugar"),
        ("500 grams sugar", "500 gms sugar"),
        ("10 cms ribbon", "10 centimetres ribbon"),
        ("2 mtrs cloth", "2 metres cloth"),
        ("6 mths course", "6 months course"),
        ("5 kms road", "5 kilometres road"),
        ("500 mls milk", "500 millilitres milk"),
        ("2 ltrs milk", "2 litres milk"),
        ("60w bulb", "60 watt bulb"),
        ("60 watt bulb", "60w bulb"),
        ("220v supply", "220 volts supply"),
        ("220 volts supply", "220v supply"),
        ("kmph speed limit", "kilometres per hour speed limit"),
        ("kilometres per hour speed", "km/h speed"),
        ("mbps broadband speed", "megabits per second broadband speed"),
        ("megabits per second speed", "mbps speed"),
    ])


# --- search: finance acronyms and form phrases -----------------------------

def test_finance_acronyms_and_form_phrases():
    _pairs([
        ("itr filing last date", "income tax return filing last date"),
        ("income tax return filing", "itr filing"),
        ("tds deduction certificate", "tax deducted at source certificate"),
        ("pf account balance", "provident fund account balance"),
        ("epf account balance", "employees provident fund account balance"),
        ("nps account opening", "national pension system account opening"),
        ("sip investment plan", "systematic investment plan investment"),
        ("2 bhk flat rent", "2 bedroom hall kitchen flat rent"),
        ("pan card copy", "permanent account number card copy"),
        ("ph no 98765", "phone number 98765"),
        ("mob no 98765", "mobile number 98765"),
        ("tel no 4155", "telephone number 4155"),
        ("email id required", "email address required"),
        ("email address required", "email id required"),
        ("pin 411001 address", "pincode 411001 address"),
        ("std 10 exam", "class 10 exam"),
        ("class 10 exam", "std 10 exam"),
        ("hall ticket download", "admit card download"),
        ("admit card download", "hall ticket download"),
    ])


def test_space_compound_siblings():
    _pairs([
        ("online payment", "on line payment"),
        ("on line payment", "online payment"),
        ("takeaway food", "take away food"),
        ("antivirus software", "anti virus software"),
        ("microfinance loan", "micro finance loan"),
        ("upto 500 rupees", "up to 500 rupees"),
        ("payslip download", "pay slip download"),
        ("marksheet download", "mark sheet download"),
        ("autorickshaw fare", "auto rickshaw fare"),
    ])


# --- extraction: optgroup, output, del/ins ---------------------------------

def test_optgroup_labels_and_output_total():
    result = _page(body=(
        f"<article><p>{BODY}</p><form>"
        "<label>City <select name='city'>"
        "<optgroup label='Maharashtra'><option>Pune</option>"
        "<option>Mumbai</option></optgroup>"
        "<optgroup label='Karnataka'><option>Bengaluru</option>"
        "</optgroup></select></label>"
        "<label>Total <output name='total'>500 rupees</output>"
        "</label></form></article>"))
    markdown = result["markdown"]
    assert "Maharashtra" in markdown
    assert "Karnataka" in markdown
    assert "Pune" in markdown and "Bengaluru" in markdown
    assert "500 rupees" in markdown


def test_del_ins_dates_stated():
    result = _page(body=(
        f"<article><p>{BODY}</p>"
        "<p>Price <del datetime='2026-12-01'>500 rupees</del> "
        "<ins datetime='2026-12-10'>400 rupees</ins> now.</p>"
        "</article>"))
    markdown = result["markdown"]
    assert "500 rupees" in markdown and "400 rupees" in markdown
    assert "2026-12-01" in markdown
    assert "2026-12-10" in markdown


def test_markdown_image_title_kept():
    result = extract_markdown_document(
        f"# Guide\n\n{BODY}\n\n"
        "![Sales chart](https://example.com/c.png \"Chart Title\")\n\n"
        "![Hill photo][hp]\n\n"
        "[hp]: https://example.com/hill.jpg 'Hill Title'\n",
        "https://example.com/doc.md")
    images = {image["url"]: image for image in result["images"]}
    assert images["https://example.com/c.png"]["caption"] == \
        "Chart Title"
    assert images["https://example.com/hill.jpg"]["caption"] == \
        "Hill Title"


# --- extraction: structured honesty ----------------------------------------

def test_cancelled_event_and_offer_dates_stated():
    result = _shell(
        '{"@type":"Event","name":"Monsoon Fest",'
        '"startDate":"2026-12-20T18:00",'
        '"eventStatus":"https://schema.org/EventCancelled",'
        '"eventAttendanceMode":'
        '"https://schema.org/OnlineEventAttendanceMode",'
        '"location":{"@type":"VirtualLocation",'
        '"url":"https://example.com/live"},'
        '"offers":{"@type":"Offer","price":500,'
        '"priceCurrency":"INR",'
        '"availability":"https://schema.org/InStock",'
        '"validFrom":"2026-12-01",'
        '"priceValidUntil":"2026-12-19"}}')
    markdown = result["markdown"]
    assert "Cancelled" in markdown or "cancelled" in markdown
    assert "Online" in markdown
    assert "2026-12-19" in markdown


def test_product_job_recipe_course_apartment_fields():
    product = _shell(
        '{"@type":"Product","name":"Rain Jacket",'
        '"brand":{"@type":"Brand","name":"HillCo"},'
        '"color":"Blue","material":"Nylon",'
        '"weight":{"@type":"QuantitativeValue","value":500,'
        '"unitText":"g"},'
        '"offers":{"@type":"Offer","price":1499,'
        '"priceCurrency":"INR",'
        '"availability":"https://schema.org/OutOfStock",'
        '"shippingDetails":{"@type":"OfferShippingDetails",'
        '"shippingRate":{"@type":"MonetaryAmount","value":49,'
        '"currency":"INR"}}},'
        '"review":{"@type":"Review",'
        '"author":{"@type":"Person","name":"Ravi"},'
        '"reviewRating":{"@type":"Rating","ratingValue":5,'
        '"bestRating":5},"reviewBody":"Kept me dry"}}')
    markdown = product["markdown"]
    assert "Blue" in markdown and "Nylon" in markdown
    assert "500 g" in markdown
    assert "49" in markdown  # shipping rate
    assert "5 / 5" in markdown or "5/5" in markdown

    job = _shell(
        '{"@type":"JobPosting","title":"Data Analyst",'
        '"hiringOrganization":{"@type":"Organization",'
        '"name":"Weather Co"},"datePosted":"2026-12-01",'
        '"experienceRequirements":"2 years",'
        '"educationRequirements":"Bachelor degree",'
        '"skills":"SQL, Python"}')
    markdown = job["markdown"]
    assert "2 years" in markdown
    assert "Bachelor degree" in markdown
    assert "SQL, Python" in markdown

    recipe = _shell(
        '{"@type":"Recipe","name":"Dosa",'
        '"recipeIngredient":["rice"],'
        '"recipeInstructions":[{"@type":"HowToStep",'
        '"text":"Spread"}],'
        '"nutrition":{"@type":"NutritionInformation",'
        '"calories":"250 kcal","fatContent":"5 g",'
        '"carbohydrateContent":"40 g","fiberContent":"3 g",'
        '"sugarContent":"2 g","sodiumContent":"300 mg"},'
        '"author":{"@type":"Person","name":"Asha Rao"},'
        '"datePublished":"2026-06-01",'
        '"aggregateRating":{"@type":"AggregateRating",'
        '"ratingValue":4.8,"ratingCount":50},'
        '"keywords":"dosa, breakfast"}')
    markdown = recipe["markdown"]
    for fact in ("5 g", "40 g", "3 g", "2 g", "300 mg",
                 "Asha Rao", "2026-06-01", "4.8",
                 "dosa, breakfast"):
        assert fact in markdown, fact

    course = _shell(
        '{"@type":"Course","name":"Data Basics",'
        '"description":"Learn data",'
        '"provider":{"@type":"Organization",'
        '"name":"Open School"},'
        '"hasCourseInstance":{"@type":"CourseInstance",'
        '"courseMode":"online","startDate":"2026-07-01",'
        '"courseWorkload":"PT40H"},'
        '"educationalLevel":"Beginner","inLanguage":"en",'
        '"teaches":"SQL basics"}')
    markdown = course["markdown"]
    assert "Beginner" in markdown
    assert "SQL basics" in markdown
    assert "40" in markdown  # workload hours

    apartment = _shell(
        '{"@type":"Apartment","name":"2BHK in Pune",'
        '"numberOfBedrooms":2,"numberOfBathroomsTotal":2,'
        '"floorSize":{"@type":"QuantitativeValue","value":900,'
        '"unitText":"sq ft"},'
        '"address":{"@type":"PostalAddress",'
        '"addressLocality":"Pune"},"petsAllowed":true,'
        '"amenityFeature":['
        '{"@type":"LocationFeatureSpecification","name":"Lift"},'
        '{"@type":"LocationFeatureSpecification",'
        '"name":"Parking"}]}')
    markdown = apartment["markdown"]
    assert "Bedrooms: 2" in markdown
    assert "Lift" in markdown and "Parking" in markdown
    assert "Pets" in markdown


def test_video_software_localbusiness_fields():
    video = _shell(
        '{"@type":"VideoObject","name":"Monsoon video",'
        '"description":"Rain","uploadDate":"2026-06-01",'
        '"duration":"PT5M",'
        '"contentUrl":"https://example.com/v.mp4",'
        '"author":{"@type":"Person","name":"Asha Rao"},'
        '"interactionStatistic":{'
        '"@type":"InteractionCounter",'
        '"interactionType":"https://schema.org/WatchAction",'
        '"userInteractionCount":10000}}')
    assert "Asha Rao" in video["markdown"]
    assert "10000" in video["markdown"]

    software = _shell(
        '{"@type":"SoftwareApplication","name":"RainApp",'
        '"operatingSystem":"Android",'
        '"applicationCategory":"WeatherApplication",'
        '"softwareVersion":"2.1",'
        '"downloadUrl":"https://example.com/app.apk",'
        '"fileSize":"15 MB",'
        '"offers":{"@type":"Offer","price":0,'
        '"priceCurrency":"INR"}}')
    assert "https://example.com/app.apk" in software["markdown"]
    assert "15 MB" in software["markdown"]

    biz = _shell(
        '{"@type":"Restaurant","name":"Dosa House",'
        '"servesCuisine":"South Indian","priceRange":"₹₹",'
        '"openingHours":"Mo-Su 08:00-22:00",'
        '"telephone":"+91-9876543210",'
        '"address":{"@type":"PostalAddress",'
        '"streetAddress":"MG Road","addressLocality":"Pune",'
        '"postalCode":"411001"},'
        '"menu":"https://example.com/menu",'
        '"acceptsReservations":"True"}')
    assert "https://example.com/menu" in biz["markdown"]
    assert "eservation" in biz["markdown"]


# --- chunk context -----------------------------------------------------------

def test_headed_blockquote_chunks_keep_context():
    text = "# Quote\n\n" + "\n".join(
        f"> Rainfall line {i} over the green hills and valleys"
        for i in range(60))
    chunks = chunk_text(text)
    assert len(chunks) >= 2
    for chunk in chunks:
        assert "# Quote" in chunk, chunk[:200]
        for line in chunk.splitlines():
            if line.strip() and not line.startswith("#"):
                assert line.lstrip().startswith(">"), chunk[:300]


def test_headed_table_and_setext_chunks_keep_heading():
    table = "# Fees\n\n| Course | Fee |\n|---|---|\n" + "\n".join(
        f"| Course number {i} name | {50000 + i} rupees |"
        for i in range(60))
    chunks = chunk_text(table)
    assert len(chunks) >= 2
    for chunk in chunks:
        assert "# Fees" in chunk, chunk[:200]
        assert "| Course | Fee |" in chunk

    # One oversized setext-headed unit (the ATX sibling shape
    # P32 repeats); multi-paragraph section continuation
    # still relies on section_title metadata (P32 record).
    setext = "Main Heading\n============\n" + "\n".join(
        f"Paragraph {i} about monsoon rainfall over hills."
        for i in range(60))
    chunks = chunk_text(setext)
    assert len(chunks) >= 2
    for chunk in chunks:
        assert "Main Heading" in chunk, chunk[:200]


# --- citation folding ---------------------------------------------------------

def test_citation_folding_new_families():
    cases = [
        ("meeting on 16 December 2026", "meeting on 16-12-2026"),
        ("meeting on 16 December 2026", "meeting on 16-Dec-2026"),
        ("office in bangalore city", "office in bengaluru city"),
        ("diwali festival holiday", "deepavali festival holiday"),
        ("sugar 500 grams packet", "sugar 500 gms packet"),
        ("bulb 60 watt fitted", "bulb 60w fitted"),
        ("income tax return filing", "itr filing due"),
        ("provident fund account", "pf account balance"),
        ("phone number required here", "ph no required here"),
        ("online payment done today", "on line payment done today"),
        ("admit card download link", "hall ticket download link"),
        ("vegetarian thali served hot", "veg thali served hot"),
    ]
    for quote, source in cases:
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert result["valid"], (quote, source, result)
        assert result["citations"][0]["match"] == "normalized", (
            quote, source)
    # A different date / city still proves nothing.
    for quote, source in (
            ("meeting on 16 December 2026",
             "meeting on 17-12-2026"),
            ("office in bangalore city",
             "office in chennai city")):
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert not result["valid"], (quote, source)
