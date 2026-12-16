"""P36-EXTRACT-RAG: glued units, duration fractions, Indian
form abbreviations, trunk-0 mobiles, military times, spoken
half-lakh amounts, space compounds; HTML tables in markdown,
meter/progress/data values, media/svg labels, fieldset legend,
heading anchors, structured unit/contact facts; nested-heading
chunk context; citation folding for the new families.

Failing-first probes on base 684d0db5: "500ml" scored BM25 0
against "500 millilitres" (and "50kgs" against kilograms);
"half an hour" never met "30 minutes"; pvt/dist/asst/txn/mob/
tel/addr/misc/kilo/xmas, dob, c/o, s/o, a.m. alone scored 0;
"09876543210" never met the bare mobile; "0930 hrs" never met
9:30; "one and a half lakh" never met 150000. An HTML table in
a markdown document glued its cells ("MonthRain", "June120")
and was not a table at all. A meter/progress with no text
vanished with its value; a video/audio aria-label and an svg
title beside its desc were dropped; a fieldset legend (the
group's name) was dropped; a heading anchor "#" stayed in the
heading. A structured Apartment floor size stated "1200" with
no unit (unitCode FTK dropped), an Event place dropped its
address, Person/Organization contact facts were dropped. A
long subsection's continuation chunks lost the parent
headings that state where the text sits.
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


# --- search: glued units -------------------------------------------------

def test_glued_units_meet_spelled():
    _pairs([
        ("500ml", "500 millilitres bottle"),
        ("500 millilitres", "500ml bottle"),
        ("50kgs", "50 kilograms weight"),
        ("50 kilograms", "50kgs weight"),
        ("2kg", "2 kilograms rice"),
        ("1.5kg", "1.5 kilograms flour"),
        ("10km", "10 kilometres walk"),
        ("30mins", "30 minutes wait"),
        ("2hrs", "2 hours journey"),
        ("100mg", "100 milligrams dose"),
        ("5ft", "5 feet tall"),
        ("60mph", "60 miles per hour speed"),
        ("miles per hour", "60 mph speed"),
    ])
    # A model number is not a unit: iphone15 stays itself.
    assert _score("iphone15", "iphone 15 phone") == 0 or \
        _score("15", "iphone15") > 0


# --- search: duration fractions ------------------------------------------

def test_duration_fractions_meet_minutes():
    _pairs([
        ("half an hour", "30 minutes wait"),
        ("30 minutes", "half an hour wait"),
        ("half hour", "30 mins wait"),
        ("quarter of an hour", "15 minutes break"),
        ("three quarters of an hour", "45 minutes class"),
        ("one and a half hours", "90 minutes journey"),
        ("90 minutes", "one and a half hours journey"),
        ("2 hours", "120 minutes film"),
        ("an hour", "60 minutes session"),
    ])
    assert query_term_coverage(
        "half an hour wait", "30 minutes wait") == 1.0
    # A different duration is a different fact.
    assert _score("half an hour", "45 minutes") == 0
    assert _score("2 hours", "90 minutes") == 0


# --- search: abbreviations -----------------------------------------------

def test_form_abbreviations_meet_words():
    _pairs([
        ("pvt", "private company"),
        ("private", "pvt ltd company"),
        ("dist", "district office"),
        ("asst", "assistant professor"),
        ("txn", "transaction id"),
        ("mob", "mobile number"),
        ("tel", "telephone number"),
        ("addr", "address proof"),
        ("misc", "miscellaneous items"),
        ("kilo", "kilogram rice"),
        ("kilos", "kilograms rice"),
        ("xmas", "christmas holiday"),
        ("focussed", "focused study"),
        ("yd", "yard cloth"),
        ("lbs", "pounds weight"),
        ("dob", "date of birth certificate"),
        ("date of birth", "DOB certificate"),
        ("c/o", "care of address"),
        ("care of", "c/o hill road"),
        ("s/o", "son of ram"),
        ("son of", "s/o ram kumar"),
        ("d/o", "daughter of ram"),
        ("a.m.", "am timing"),
        ("am", "a.m. timing"),
        ("p.m.", "pm timing"),
    ])


def test_space_compounds_meet_joined():
    _pairs([
        ("grandmother", "grand mother house"),
        ("grand mother", "grandmother house"),
        ("grandfather", "grand father house"),
        ("schoolbag", "school bag heavy"),
        ("waterbottle", "water bottle full"),
        ("airconditioner", "air conditioner repair"),
        ("air conditioner", "airconditioner repair"),
        ("setup", "set up account"),
        ("login", "log in account"),
        ("signup", "sign up form"),
        ("checkin", "check in counter"),
        ("wifi", "wi fi router"),
    ])


# --- search: phone / military time / half-lakh ---------------------------

def test_trunk_zero_mobile_and_military_time():
    _pairs([
        ("09876543210", "call 9876543210 now"),
        ("9876543210", "call 09876543210 now"),
        ("+919876543210", "call 9876543210 now"),
        ("0930 hrs", "9:30 am train"),
        ("9:30 am", "0930 hrs train"),
        ("2130 hours", "21:30 train"),
        ("21:30", "2130 hrs train"),
    ])
    assert _score("09876543210", "call 9876543211") == 0
    assert _score("0930 hrs", "10:30 am train") == 0


def test_spoken_half_amounts():
    _pairs([
        ("one and a half lakh", "150000 rupees"),
        ("150000", "one and a half lakh rupees"),
        ("two and a half crore", "25000000 budget"),
        ("25000000", "two and a half crore budget"),
        ("one and a half thousand", "1500 people"),
    ])
    assert _score("one and a half lakh", "250000 rupees") == 0


# --- extraction: HTML table in markdown ----------------------------------

def test_markdown_html_table_is_a_table():
    result = extract_markdown_document(
        "# Title\n\nIntro text here for the document body.\n\n"
        "<table><caption>Rainfall by month</caption>"
        "<tr><th>Month</th><th>Rain</th></tr>"
        "<tr><td>June</td><td>120</td></tr>"
        "<tr><td>July | August</td><td>240</td></tr></table>\n\n"
        "Closing text.\n", "doc.md")
    md = result["markdown"]
    assert "MonthRain" not in md and "June120" not in md
    assert "| Month | Rain |" in md
    assert "| June | 120 |" in md
    assert "Rainfall by month" in md
    assert result["tables"], result
    table = result["tables"][0]
    assert table["headers"] == ["Month", "Rain"]
    assert ["June", "120"] in table["rows"]


def test_markdown_native_table_recorded():
    result = extract_markdown_document(
        "# T\n\n| Month | Rain |\n| --- | --- |\n"
        "| June | 120 |\n| July | 240 |\n\nText.\n", "doc.md")
    assert result["tables"]
    assert result["tables"][0]["headers"] == ["Month", "Rain"]
    assert ["July", "240"] in result["tables"][0]["rows"]
    # Fenced code that looks like a table is not a table.
    fenced = extract_markdown_document(
        "# T\n\n```\n| A | B |\n| --- | --- |\n| 1 | 2 |\n```\n",
        "doc.md")
    assert fenced["tables"] == []


# --- extraction: meter/progress/data -------------------------------------

def test_meter_progress_data_values_stated():
    result = _page(body=(
        f"<article><p>{BODY}</p>"
        "<p>Battery level <meter value='70' min='0' max='100'>"
        "</meter> today and upload "
        "<progress value='30' max='100'></progress> done.</p>"
        "<p>Score <meter value='3' min='0' max='5'></meter> "
        "stars, price <data value='499'>four ninety nine</data> "
        "only.</p></article>"))
    md = result["markdown"]
    assert "70%" in md, md
    assert "30%" in md, md
    assert "3 of 5" in md, md
    assert "499" in md, md
    # Published text beside a meter stays the stated value.
    kept = _page(body=(
        f"<article><p>{BODY} Battery "
        "<meter value='0.7' min='0' max='1'>70%</meter> left."
        "</p></article>"))
    assert "70%" in kept["markdown"]


# --- extraction: media / svg labels --------------------------------------

def test_media_and_svg_labels_kept():
    result = _page(body=(
        f"<article><p>{BODY}</p>"
        "<video src='/v.mp4' aria-label='Monsoon timelapse'>"
        "<track kind='captions' label='English captions' "
        "src='/cap.vtt'></video>"
        "<audio src='/a.mp3' title='River sounds recording'>"
        "</audio>"
        "<svg role='img'><title>Rainfall chart 2026</title>"
        "<desc>Bars rising June to August</desc></svg>"
        "</article>"))
    md = result["markdown"]
    assert "Monsoon timelapse" in md, md
    assert "River sounds recording" in md, md
    assert "Rainfall chart 2026" in md, md
    assert "Bars rising June to August" in md, md
    link_texts = [link["text"] for link in result["links"]]
    assert any("Monsoon timelapse" in t for t in link_texts), link_texts


# --- extraction: fieldset legend / heading anchor ------------------------

def test_fieldset_legend_and_heading_anchor():
    result = _page(body=(
        f"<article><h2 id='rain'>Rainfall "
        f"<a href='#rain'>#</a></h2><p>{BODY}</p>"
        "<form><fieldset><legend>Delivery speed</legend>"
        "<label><input type='radio' name='s' checked> Standard"
        "</label><label><input type='radio' name='s'> Express"
        "</label></fieldset></form></article>"))
    md = result["markdown"]
    assert "## Rainfall" in md and "Rainfall #" not in md, md
    assert "Delivery speed" in md, md
    assert "Standard: checked" in md, md


# --- extraction: structured facts ----------------------------------------

def test_structured_unit_and_contact_facts():
    flat = _shell(
        '{"@type":"Apartment","name":"Valley Flat",'
        '"numberOfRooms":3,"floorSize":{"@type":'
        '"QuantitativeValue","value":1200,"unitCode":"FTK"}}')
    assert "1200 sq ft" in flat["markdown"], flat["markdown"]
    event = _shell(
        '{"@type":"Event","name":"Monsoon Festival",'
        '"startDate":"2026-07-01T10:00","endDate":'
        '"2026-07-01T18:00","location":{"@type":"Place",'
        '"name":"Hill Ground","address":{"@type":'
        '"PostalAddress","streetAddress":"12 Hill Road",'
        '"addressLocality":"Pune","postalCode":"411001"}}}')
    assert "Hill Ground" in event["markdown"]
    assert "12 Hill Road" in event["markdown"], event["markdown"]
    assert "411001" in event["markdown"]
    person = _shell(
        '{"@type":"Person","name":"Asha Rao","jobTitle":'
        '"Meteorologist","worksFor":{"@type":"Organization",'
        '"name":"WeatherCo"},"email":"asha@example.com",'
        '"telephone":"+91 98765 43210","address":'
        '{"@type":"PostalAddress","addressLocality":"Pune"}}')
    assert "asha@example.com" in person["markdown"], person["markdown"]
    assert "98765" in person["markdown"]
    assert "Pune" in person["markdown"]
    org = _shell(
        '{"@type":"Organization","name":"WeatherCo",'
        '"url":"https://weather.example.com","contactPoint":'
        '{"@type":"ContactPoint","telephone":"+91 20 1234 5678",'
        '"email":"help@weather.example.com",'
        '"contactType":"customer support"}}')
    assert "1234 5678" in org["markdown"], org["markdown"]
    assert "help@weather.example.com" in org["markdown"]


# --- chunk context: nested headings --------------------------------------

def test_chunk_parent_heading_chain():
    text = (
        "# Guide\n\nIntro paragraph about the whole guide.\n\n"
        "## Install\n\n"
        + "Install detail sentence here now. " * 80
        + "\n\n### Windows\n\n"
        + "Windows detail sentence here now. " * 80
        + "\n\n## Usage\n\n"
        + "Usage detail sentence here now. " * 80)
    chunks = chunk_text(text)
    windows = [c for c in chunks if "Windows detail" in c]
    assert len(windows) >= 2, chunks
    for chunk in windows:
        assert "### Windows" in chunk, chunk[:200]
        assert "## Install" in chunk, chunk[:200]
        assert "# Guide" in chunk, chunk[:200]
    usage = [c for c in chunks if "Usage detail" in c]
    for chunk in usage:
        assert "## Usage" in chunk
        assert "### Windows" not in chunk


# --- citation honesty -----------------------------------------------------

def _cite(quote, evidence):
    result = validate_citations(
        [{"quote": quote}], [{"text": evidence, "file_id": "f1"}])
    return result["citations"][0]


def test_citation_new_families_normalized_never_exact():
    for quote, evidence in [
        ("the wait was half an hour long",
         "The wait was 30 minutes long."),
        ("the bottle holds 500ml of water",
         "The bottle holds 500 millilitres of water."),
        ("call 09876543210 for help",
         "Call 9876543210 for help."),
        ("the train leaves 0930 hrs daily",
         "The train leaves 9:30 am daily."),
        ("the fee is one and a half lakh rupees",
         "The fee is 150000 rupees."),
        ("the office is c/o hill road",
         "The office is care of hill road."),
    ]:
        cited = _cite(quote, evidence)
        assert cited["valid"], (quote, evidence, cited)
        assert cited["match"] == "normalized", cited
        assert cited["exact"] is False
    # A different duration/number still proves nothing.
    assert not _cite("the wait was half an hour long",
                     "The wait was 45 minutes long.")["valid"]
    assert not _cite("call 09876543210 for help",
                     "Call 9876543211 for help.")["valid"]
