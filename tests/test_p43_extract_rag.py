"""P43-EXTRACT-RAG: renamed places continued (MP/Gujarat/
Rajasthan/UP/Goa old names, Leningrad/Stalingrad/Batavia/
Kampuchea/Byzantium/Edo/Canton), food transliterations,
Indian everyday acronyms (HSRP/RAC/UAN/ESIC/CGHS/BPL/EWS/
OBC/GSTIN/NOC/CKYC/NPA/KCC/MGNREGA/PDS/PHC/CHC/IPD/NICU/
EEG/USG/CBC/LFT/KFT/TSH) and joined/spaced compounds;
scholarly/DC metadata identity (arXiv/patent/report/
dissertation/coverage/relation/source/author institution),
image-map area links in markdown, <menu> list structure,
checkbox/radio value + unlabelled state, structured
course/product/restaurant fields; exam/unit/chapter/item/
subject/set/version/class/period/lecture/episode/page/
slide/rule/article/section/clause/para/week/month and
bank-statement chunk context; citation folding for the
new families (normalized, never exact).

Failing-first probes on base 155e4657: saugor/hoshangabad/
bhilsa/amdavad/bhaunagar/junagarh/kotah/ulwar/bhurtpore/
lakhnao/akbarabad/bareli/muttra/dharmshala/aijal/
pataliputra/tatanagar/kataka/bhuvaneswar/orugallu/indur/
tirupathi/rajamahendravaram/madhurai/davanagere/udipi/
dharwar/bagalkote/panjim/madgaon/mapuca/karikal/
leningrad/stalingrad/batavia/kampuchea/byzantium/edo/
canton/katmandu/thimpu scored with the place term
unmatched; chhole/daal/gobhi/mooli/pao/missal/pohe/
uppuma/kheema/kabab/pakoda/bhajiya/rabdi/faluda/chhas/
sharbat unmatched; hsrp/rac/gnwl/uan/esic/esi/cghs/bpl/
apl/ews/obc/gstin/llpin/noc/ckyc/npa/kcc/mgnrega/nrega/
pds/anm/phc/chc/ipd/nicu/picu/hdu/eeg/usg/cbc/lft/kft/
rft/tsh covered only partly; handwash/facewash/bodywash/
dishwash/headphone/dustbin/dumbbell/shuttlecock/suitcase/
bandaid/saucepan/buttermilk/jaljeera/sugarcane/watermelon/
muskmelon/pineapple/beetroot/wheatgrass/xray did not meet
their spaced spellings. arXiv/patent/report/dissertation/
coverage/relation/source/author-institution metadata was
dropped; image-map areas stated in links only, never in
markdown (P42 leftover); a <menu> lost its list structure
(P42 leftover); a checkbox/radio's published value and an
unlabelled checked state vanished (P42 leftover). A Course
dropped its credential and time required, a Product its
pattern/country/release date, a Restaurant its Yes
reservations/email/geo. Exam/unit/chapter/item/subject/
set/version/class/period/lecture/episode/page/slide/rule/
article/section/clause/para/week/month lists and a bank
statement split mid-entry, orphaning the continuation.
"""
import re

from backend.hybrid_retrieval import (
    bm25_scores,
    keyword_where_document,
    query_term_coverage,
)
from backend.rag import chunk_text, validate_citations
from backend.web_extract import extract_html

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


# --- search: renamed places, continued ---------------------------------------

def test_renamed_place_aliases_continued():
    _pairs([
        ("sagar town lake", "saugor town lake"),
        ("saugor town lake", "sagar town lake"),
        ("hoshangabad river bank", "narmadapuram river bank"),
        ("vidisha town river", "bhilsa town river"),
        ("ahmedabad river front", "amdavad river front"),
        ("bhavnagar port town", "bhaunagar port town"),
        ("junagadh fort hill", "junagarh fort hill"),
        ("kota coaching city", "kotah coaching city"),
        ("alwar fort town", "ulwar fort town"),
        ("bharatpur bird sanctuary", "bhurtpore bird sanctuary"),
        ("lucknow nawab city", "lakhnao nawab city"),
        ("agra taj mahal", "akbarabad taj mahal"),
        ("bareilly market town", "bareli market town"),
        ("mathura temple town", "muttra temple town"),
        ("dharamshala hill town", "dharmshala hill town"),
        ("aizawl hill town", "aijal hill town"),
        ("patna river bank", "pataliputra river bank"),
        ("jamshedpur steel city", "tatanagar steel city"),
        ("cuttack silver city", "kataka silver city"),
        ("bhubaneswar temple city", "bhuvaneswar temple city"),
        ("warangal fort town", "orugallu fort town"),
        ("nizamabad town market", "indur town market"),
        ("tirupati temple town", "tirupathi temple town"),
        ("rajahmundry river town", "rajamahendravaram river town"),
        ("madurai temple city", "madhurai temple city"),
        ("davangere town market", "davanagere town market"),
        ("udupi temple town", "udipi temple town"),
        ("dharwad town market", "dharwar town market"),
        ("bagalkot town market", "bagalkote town market"),
        ("panaji river town", "panjim river town"),
        ("margao market town", "madgaon market town"),
        ("mapusa market town", "mapuca market town"),
        ("karaikal port town", "karikal port town"),
        ("stalingrad battle history", "volgograd battle history"),
        ("batavia port city", "jakarta port city"),
        ("kampuchea temple ruins", "cambodia temple ruins"),
        ("byzantium city walls", "istanbul city walls"),
        ("edo castle town", "tokyo castle town"),
        ("canton fair trade", "guangzhou fair trade"),
        ("kathmandu valley temple", "katmandu valley temple"),
        ("thimphu dzong town", "thimpu dzong town"),
    ])


# --- search: food transliterations and compounds -----------------------------

def test_food_transliterations_and_compounds():
    _pairs([
        ("chhole bhature plate", "chole bhature plate"),
        ("dal makhani bowl", "daal makhani bowl"),
        ("gobhi paratha plate", "gobi paratha plate"),
        ("mooli paratha plate", "muli paratha plate"),
        ("pav bhaji plate", "pao bhaji plate"),
        ("misal pav plate", "missal pav plate"),
        ("poha plate breakfast", "pohe plate breakfast"),
        ("upma plate breakfast", "uppuma plate breakfast"),
        ("keema pav plate", "kheema pav plate"),
        ("seekh kebab plate", "seekh kabab plate"),
        ("pakora plate chutney", "pakoda plate chutney"),
        ("bhajiya plate chutney", "bhajia plate chutney"),
        ("rabri bowl sweet", "rabdi bowl sweet"),
        ("falooda glass sweet", "faluda glass sweet"),
        ("chaas glass salted", "chhas glass salted"),
        ("sharbat glass rose", "sherbet glass rose"),
        ("handwash bottle liquid", "hand wash bottle liquid"),
        ("facewash tube gel", "face wash tube gel"),
        ("bodywash bottle gel", "body wash bottle gel"),
        ("dishwash bar soap", "dish wash bar soap"),
        ("headphone band cushion", "head phone band cushion"),
        ("dustbin pedal lid", "dust bin pedal lid"),
        ("dumbbell set pair", "dumb bell set pair"),
        ("shuttlecock pack tube", "shuttle cock pack tube"),
        ("suitcase trolley wheels", "suit case trolley wheels"),
        ("bandaid strip pack", "band aid strip pack"),
        ("saucepan lid handle", "sauce pan lid handle"),
        ("buttermilk glass salted", "butter milk glass salted"),
        ("jaljeera glass drink", "jal jeera glass drink"),
        ("sugarcane juice glass", "sugar cane juice glass"),
        ("watermelon juice glass", "water melon juice glass"),
        ("muskmelon juice glass", "musk melon juice glass"),
        ("pineapple juice glass", "pine apple juice glass"),
        ("beetroot juice glass", "beet root juice glass"),
        ("wheatgrass juice glass", "wheat grass juice glass"),
        ("xray report chest", "x ray report chest"),
    ])


# --- search: Indian everyday acronyms ----------------------------------------

def test_indian_everyday_acronyms():
    _pairs([
        ("hsrp plate booking",
         "high security registration plate booking"),
        ("rac ticket status",
         "reservation against cancellation ticket status"),
        ("gnwl ticket status", "general waiting list ticket status"),
        ("uan number login", "universal account number login"),
        ("esic hospital card",
         "employees state insurance corporation hospital card"),
        ("esi hospital card", "employees state insurance hospital card"),
        ("cghs card hospital",
         "central government health scheme card hospital"),
        ("bpl card list", "below poverty line card list"),
        ("apl card list", "above poverty line card list"),
        ("ews certificate income",
         "economically weaker section certificate income"),
        ("obc certificate caste",
         "other backward classes certificate caste"),
        ("gstin number search",
         "goods and services tax identification number search"),
        ("llpin number firm",
         "limited liability partnership identification number firm"),
        ("noc certificate bank",
         "no objection certificate bank loan"),
        ("no objection certificate bank", "noc bank loan"),
        ("ckyc number bank",
         "central know your customer number bank"),
        ("npa account bank", "non performing asset account bank"),
        ("kcc loan farmer", "kisan credit card loan farmer"),
        ("mgnrega job card",
         "mahatma gandhi national rural employment guarantee "
         "act job card"),
        ("nrega job card",
         "national rural employment guarantee act job card"),
        ("pds ration shop", "public distribution system ration shop"),
        ("anm nurse health", "auxiliary nurse midwife health centre"),
        ("phc health centre", "primary health centre village"),
        ("chc health centre", "community health centre town"),
        ("ipd ward hospital", "inpatient department ward hospital"),
        ("nicu bed hospital",
         "neonatal intensive care unit bed hospital"),
        ("picu bed hospital",
         "paediatric intensive care unit bed hospital"),
        ("hdu bed hospital", "high dependency unit bed hospital"),
        ("eeg report brain", "electroencephalogram report brain"),
        ("usg report pregnancy", "ultrasonography report pregnancy"),
        ("cbc report blood", "complete blood count report blood"),
        ("lft report liver", "liver function test report liver"),
        ("kft report kidney", "kidney function test report kidney"),
        ("rft report kidney", "renal function test report kidney"),
        ("tsh report thyroid",
         "thyroid stimulating hormone report thyroid"),
        ("pmjay card hospital",
         "pradhan mantri jan arogya yojana card hospital"),
    ])


# --- extraction: metadata identity -------------------------------------------

def test_scholarly_and_dc_metadata_identity():
    result = _page(head=(
        "<meta name='citation_arxiv_id' content='2601.12345'>"
        "<meta name='citation_patent_number' content='IN123456'>"
        "<meta name='citation_technical_report_number' "
        "content='TR-42'>"
        "<meta name='citation_dissertation_name' "
        "content='Monsoon Thesis'>"
        "<meta name='citation_dissertation_institution' "
        "content='Rain University'>"
        "<meta name='citation_author_institution' "
        "content='Rain Institute'>"
        "<meta name='citation_author_institution' "
        "content='River Laboratory'>"
        "<meta name='dc.coverage' content='Western Ghats'>"
        "<meta name='dc.relation' content='Rain Series'>"
        "<meta name='dc.source' content='Field Notes'>"))
    metadata = result["metadata"]
    assert metadata["arxiv_id"] == "2601.12345", metadata
    assert metadata["patent_number"] == "IN123456", metadata
    assert metadata["technical_report_number"] == "TR-42", metadata
    assert metadata["dissertation"] == "Monsoon Thesis", metadata
    assert metadata["dissertation_institution"] == \
        "Rain University", metadata
    assert metadata["author_institution"] == \
        "Rain Institute, River Laboratory", metadata
    assert metadata["coverage"] == "Western Ghats", metadata
    assert metadata["relation"] == "Rain Series", metadata
    assert metadata["source"] == "Field Notes", metadata
    # Empty when the page publishes none, like doi/journal.
    plain = _page()["metadata"]
    for key in ("arxiv_id", "patent_number",
                "technical_report_number", "dissertation",
                "dissertation_institution", "author_institution",
                "coverage", "relation", "source"):
        assert plain[key] == "", (key, plain)


# --- extraction: map areas, menu, form state ---------------------------------

def test_image_map_areas_and_menu_structure():
    result = _page(body=(
        f"<article><p>{BODY}</p>"
        "<img src='/map.png' alt='India map' usemap='#m'>"
        "<map name='m'>"
        "<area href='/kerala' alt='Kerala rainfall'>"
        "<area href='/assam' alt='Assam rainfall'>"
        "<area href='javascript:alert(1)' alt='Bad area'>"
        "</map>"
        "<menu><li>Overview</li><li>Rainfall data</li>"
        "<li><a href='/chart'>Chart</a></li></menu>"
        "</article>"))
    markdown = result["markdown"]
    # Area links state in markdown beside the map image,
    # not only in the links list (P42 leftover).
    assert "[Kerala rainfall](https://example.com/kerala)" \
        in markdown, markdown
    assert "[Assam rainfall](https://example.com/assam)" \
        in markdown, markdown
    assert "javascript:" not in markdown, markdown
    # A menu is a list; its structure is stated.
    assert "- Overview" in markdown, markdown
    assert "- Rainfall data" in markdown, markdown
    lists = result["lists"]
    assert any(
        [item["text"] for item in entry["items"]] ==
        ["Overview", "Rainfall data", "Chart"]
        for entry in lists), lists


def test_checkbox_radio_value_and_unlabelled_state():
    result = _page(body=(
        f"<article><p>{BODY}</p><form>"
        "<label><input type='checkbox' value='Vegetarian' "
        "checked> Meal preference</label>"
        "<label><input type='radio' name='berth' "
        "value='Lower' checked> Berth</label>"
        "<label><input type='radio' name='berth' "
        "value='Upper'> Berth</label>"
        "<input type='checkbox' value='Window seat' checked>"
        "<input type='radio' value='Aisle seat'>"
        "<input type='checkbox' checked>"
        "</form></article>"))
    markdown = result["markdown"]
    # The published option value is the choice; checked
    # alone did not say which berth was chosen.
    assert "Vegetarian" in markdown, markdown
    assert "Lower" in markdown, markdown
    assert "Upper" in markdown, markdown
    # No label is invented, but the stated value/state
    # of an unlabelled control is not dropped either.
    assert "Window seat" in markdown, markdown
    assert "Aisle seat" in markdown, markdown
    assert markdown.count("checked") >= 3, markdown


# --- extraction: structured fields -------------------------------------------

def test_course_product_restaurant_fields():
    course = _shell(
        '{"@type":"Course","name":"Monsoon Science",'
        '"provider":{"@type":"Organization",'
        '"name":"Rain University"},'
        '"occupationalCredentialAwarded":"Certificate",'
        '"timeRequired":"P6W","educationalLevel":"Beginner"}')
    markdown = course["markdown"]
    assert "Certificate" in markdown, markdown
    assert "6" in markdown and "week" in markdown.lower(), markdown

    product = _shell(
        '{"@type":"Product","name":"Rain Jacket",'
        '"brand":"Acme","pattern":"Checked",'
        '"countryOfOrigin":"India",'
        '"releaseDate":"2025-02-01",'
        '"productionDate":"2025-01-01",'
        '"isAccessoryOrSparePartFor":"Rain Kit"}')
    markdown = product["markdown"]
    for fact in ("Checked", "India", "2025-02-01",
                 "2025-01-01", "Rain Kit"):
        assert fact in markdown, (fact, markdown)

    restaurant = _shell(
        '{"@type":"Restaurant","name":"Rain Cafe",'
        '"servesCuisine":"South Indian",'
        '"acceptsReservations":"Yes",'
        '"email":"cafe@example.com",'
        '"geo":{"@type":"GeoCoordinates","latitude":18.52,'
        '"longitude":73.85}}')
    markdown = restaurant["markdown"]
    assert "Reservations: accepted" in markdown, markdown
    assert "cafe@example.com" in markdown, markdown
    assert "18.52" in markdown and "73.85" in markdown, markdown


def test_js_shell_and_private_shells_stay_refused():
    # No JS rendering is faked: an empty mount with no
    # published structured content still refuses, and a
    # private order shell is not page content (P28 record).
    for body, head in (
            ("<div id='root'></div>", ""),
            ("<div id='root'></div>",
             "<script type='application/ld+json'>"
             '{"@type":"Order","orderNumber":"ORD99",'
             '"orderStatus":"https://schema.org/OrderDelivered"}'
             "</script>")):
        try:
            _page(head=head, body=body)
        except Exception as error:  # ExtractError refusal
            assert "JavaScript" in str(error) or \
                "No readable text" in str(error), error
        else:
            raise AssertionError("shell was not refused")


# --- chunk context -------------------------------------------------------------

def _entry_chunks(heading, lines, first_re):
    chunks = chunk_text(f"# {heading}\n\n" + "\n".join(lines))
    assert len(chunks) >= 2, heading
    for chunk in chunks:
        body = [line for line in chunk.splitlines()
                if line.strip() and not line.startswith("#")]
        assert body and re.match(first_re, body[0]), \
            (heading, chunk[:300])


def test_labelled_entry_chunks_keep_entry():
    words = "monsoon rainfall over hills and river valley"
    families = [
        ("Exam", [f"Q{i}. Explain {words} question {i} today"
                  for i in range(1, 60)], r"Q\d+\. "),
        ("Exam", [f"Question {i}: Explain {words} number {i}"
                  for i in range(1, 60)], r"Question \d+: "),
        ("Syllabus", [f"Unit {i}: {words} topics number {i}"
                      for i in range(1, 60)], r"Unit \d+: "),
        ("Book", [f"Chapter {i}: {words} story number {i}"
                  for i in range(1, 60)], r"Chapter \d+: "),
        ("Invoice", [f"Item {i}: {words} quantity {i} price {i}"
                     for i in range(1, 60)], r"Item \d+: "),
        ("Marks", [f"Subject {i}: {words} marks {50 + i % 50}"
                   for i in range(1, 60)], r"Subject \d+: "),
        ("Workout", [f"Set {i}: {words} repetitions {10 + i}"
                     for i in range(1, 60)], r"Set \d+: "),
        ("Changelog",
         [f"Version {i}.0: {words} changes number {i}"
          for i in range(1, 60)], r"Version \d+\.0: "),
        ("Fees", [f"Class {i}: {words} tuition fee {1000 * i}"
                  for i in range(1, 60)], r"Class \d+: "),
        ("Timetable",
         [f"Period {i}: {words} subject number {i} teacher"
          for i in range(1, 60)], r"Period \d+: "),
        ("Lectures", [f"Lecture {i}: {words} topic number {i}"
                      for i in range(1, 60)], r"Lecture \d+: "),
        ("Episodes", [f"Episode {i}: {words} story number {i}"
                      for i in range(1, 60)], r"Episode \d+: "),
        ("Book", [f"Page {i}: {words} text number {i} today"
                  for i in range(1, 60)], r"Page \d+: "),
        ("Slides", [f"Slide {i}: {words} point number {i}"
                    for i in range(1, 60)], r"Slide \d+: "),
        ("Rules", [f"Rule {i}: {words} conduct number {i}"
                   for i in range(1, 60)], r"Rule \d+: "),
        ("Law", [f"Article {i}: {words} provision number {i}"
                 for i in range(1, 60)], r"Article \d+: "),
        ("Act", [f"Section {i}: {words} provision number {i}"
                 for i in range(1, 60)], r"Section \d+: "),
        ("Agreement", [f"Clause {i}: {words} term number {i}"
                       for i in range(1, 60)], r"Clause \d+: "),
        ("Judgment", [f"Para {i}: {words} finding number {i}"
                      for i in range(1, 60)], r"Para \d+: "),
        ("Plan", [f"Week {i}: {words} goal number {i} today"
                  for i in range(1, 60)], r"Week \d+: "),
        ("Plan", [f"Month {i}: {words} goal number {i} today"
                  for i in range(1, 60)], r"Month \d+: "),
        ("Statement",
         [f"01/{(i % 12) + 1:02d}/2026 UPI payment {words} "
          f"amount {100 + i} balance {5000 + i}"
          for i in range(60)], r"\d{2}/\d{2}/2026 "),
    ]
    for heading, lines, first_re in families:
        _entry_chunks(heading, lines, first_re)


# --- citation folding ----------------------------------------------------------

def test_citation_folding_new_families():
    cases = [
        ("town at saugor lake", "town at sagar lake today"),
        ("bank at hoshangabad river",
         "bank at narmadapuram river today"),
        ("steel city jamshedpur works",
         "steel city tatanagar works today"),
        ("walls of byzantium city", "walls of istanbul city today"),
        ("plate of chhole bhature", "plate of chole bhature today"),
        ("bowl of dal makhani", "bowl of daal makhani today"),
        ("glass of sharbat rose", "glass of sherbet rose today"),
        ("high security registration plate",
         "hsrp plate booking today"),
        ("reservation against cancellation ticket",
         "rac ticket status today"),
        ("below poverty line card", "bpl card list today"),
        ("no objection certificate bank",
         "noc bank loan today"),
        ("primary health centre village",
         "phc village today"),
        ("complete blood count report",
         "cbc report blood today"),
        ("handwash bottle liquid", "hand wash bottle liquid today"),
        ("buttermilk glass salted",
         "butter milk glass salted today"),
        ("xray report chest", "x ray report chest today"),
    ]
    for quote, source in cases:
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert result["valid"], (quote, source, result)
        assert result["citations"][0]["match"] == "normalized", (
            quote, source)
    for quote, source in (
            ("town at saugor lake", "town at kannur lake today"),
            ("below poverty line card",
             "below poverty line list today")):
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert not result["valid"], (quote, source)
