"""P44-EXTRACT-RAG: renamed places continued (Maharashtra/
Gujarat/Rajasthan/Punjab/Haryana/Uttarakhand/Bihar/Bengal/
Assam/Kerala/Tamil old names, Bangladesh renames, Tiflis/
Erivan/Frunze/Stalinabad/Tsaritsyn, Kyiv/Kharkiv/Odesa/Lviv
spellings, Nanjing/Chongqing/Xiamen/Fuzhou/Tianjin/Shenyang
old spellings, Danzig/Breslau/Konigsberg/Reval/Wilno/Cracow/
Praha/Warszawa), food transliterations, Indian everyday
acronyms (IMPS/RTGS/MICR/TCS/HSN/CIN/ROC/MCA/UGC/AICTE/
NAAC/NTA/CUET/CLAT/ICDS/NHM/NHAI/FCI/NABARD/SIDBI/DRDO/
ONGC/BHEL/EPFO/PMAY/APY/IDV/NCB/RRB/IBPS/VPA/NACH/ECS) and
joined/spaced compounds; DC/scholarly metadata identity
(contributor/format/identifier/type, book/series/edition,
abstract/fulltext links stated never fetched, report
institution/patent country), multi-image figures, dl>div
definition structure, disabled fieldset/option/optgroup and
option value/label honesty, checkbox required/disabled
notes, structured job/course/book/dataset/person/
organisation fields; act/scene/part/module/lesson/topic/
exercise/example/figure/table/equation/theorem/appendix/
annexure/exhibit/schedule/paragraph/verse/answer/solution/
order/ticket/case/issue/task/quarter/year/stop/visit/
release/volume/book and DD-Mon-YYYY bank-statement chunk
context; citation folding for the new families (normalized,
never exact).

Failing-first probes on base 55209769: sholapur/nasik/
ahmednagar/broach/cambay/ajmere/jeypore/ferozepore/
jullundur/hissar/sonepat/hardwar/mussorie/chapra/maldah/
srirampur/sibsagar/coorg/kovai/kadalur/ujjayini/gwaliyar/
nimach/chittagong/comilla/barisal/jessore/tiflis/erivan/
frunze/stalinabad/tsaritsyn/kiev/kharkov/odessa/lvov/
nanking/chungking/amoy/foochow/tientsin/mukden/danzig/
breslau/konigsberg/reval/wilno/cracow/praha/warszawa
scored with the place term unmatched; khichri/alu/pyaz/
dhania/amchoor/shira/khir/sondesh/loochi/aviyal/aappam/
pittu/ilish/pulav/kachauri/gujia/tahri unmatched; imps/
rtgs/micr/tcs/hsn/cin/roc/mca/ugc/aicte/naac/nta/cuet/
clat/icds/nhm/nhai/fci/nabard/sidbi/drdo/ongc/bhel/epfo/
pmay/apy/idv/ncb/rrb/ibps/vpa/nach/ecs covered only
partly; earphone/earbud/powerbank/mousepad/webcam/
pendrive/memorycard/simcard/debitcard/creditcard/giftcard/
boardingpass/idcard/rationcard/pressurecooker/
washingmachine/ceilingfan/tablefan/exhaustfan/
waterpurifier/icecream/coldcoffee/peanutbutter/
coconutwater/lunchbox/tiffinbox/storybook/comicbook/
hairfall/weightloss/bloodtest/bloodsugar/heartrate did
not meet their spaced spellings. DC contributor/format/
identifier/type and citation book/series/edition/abstract/
fulltext/report-institution/patent-country metadata was
dropped; a figure's second image stated in the images list
only, never in markdown; a dl>div definition list vanished
whole; a disabled fieldset's controls read as enabled, a
checkbox's required state vanished, and a select's
disabled option/optgroup and published option values read
as plain available choices in the wrong order. A
JobPosting dropped direct-apply/start/incentive/clearance,
a Course its prerequisites/financial aid/instance
location, a Book its editor/genre/abridged/series, a
Dataset its version/identifier/keywords/size/technique/
funder/access, a Person birth/death place and membership,
and an Organisation legal name/parent/founding place/
dissolution/area served (a shell stating only those was
refused whole). Act/module/figure/appendix/answer/ticket
and DD-Mon-YYYY bank lists split mid-entry, orphaning the
continuation.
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
        ("solapur town textile", "sholapur town textile"),
        ("sholapur town textile", "solapur town textile"),
        ("nashik river town", "nasik river town"),
        ("ahilyanagar town fort", "ahmednagar town fort"),
        ("bharuch port river", "broach port river"),
        ("khambhat port gulf", "cambay port gulf"),
        ("ajmer town shrine", "ajmere town shrine"),
        ("jaipur pink city", "jeypore pink city"),
        ("ferozepur town border", "ferozepore town border"),
        ("jalandhar town sports", "jullundur town sports"),
        ("hisar town market", "hissar town market"),
        ("sonipat town market", "sonepat town market"),
        ("haridwar river town", "hardwar river town"),
        ("mussoorie hill town", "mussorie hill town"),
        ("chhapra river town", "chapra river town"),
        ("malda mango town", "maldah mango town"),
        ("serampore river town", "srirampur river town"),
        ("sivasagar tank town", "sibsagar tank town"),
        ("kodagu coffee hills", "coorg coffee hills"),
        ("coimbatore textile city", "kovai textile city"),
        ("cuddalore port town", "kadalur port town"),
        ("ujjain temple town", "ujjayini temple town"),
        ("gwalior fort town", "gwaliyar fort town"),
        ("neemuch town market", "nimach town market"),
        ("chattogram port city", "chittagong port city"),
        ("cumilla town market", "comilla town market"),
        ("barishal river town", "barisal river town"),
        ("jashore town market", "jessore town market"),
        ("tbilisi old town", "tiflis old town"),
        ("yerevan city square", "erivan city square"),
        ("bishkek city square", "frunze city square"),
        ("dushanbe city square", "stalinabad city square"),
        ("volgograd river city", "tsaritsyn river city"),
        ("kyiv river city", "kiev river city"),
        ("kharkiv city square", "kharkov city square"),
        ("odesa port city", "odessa port city"),
        ("lviv old town", "lvov old town"),
        ("nanjing river city", "nanking river city"),
        ("chongqing river city", "chungking river city"),
        ("xiamen port city", "amoy port city"),
        ("fuzhou port city", "foochow port city"),
        ("tianjin port city", "tientsin port city"),
        ("shenyang city square", "mukden city square"),
        ("gdansk port city", "danzig port city"),
        ("wroclaw old town", "breslau old town"),
        ("kaliningrad port city", "konigsberg port city"),
        ("tallinn old town", "reval old town"),
        ("vilnius old town", "wilno old town"),
        ("krakow old town", "cracow old town"),
        ("prague castle town", "praha castle town"),
        ("warsaw river city", "warszawa river city"),
    ])


# --- search: food transliterations and compounds -----------------------------

def test_food_transliterations_and_compounds():
    _pairs([
        ("khichdi bowl ghee", "khichri bowl ghee"),
        ("aloo sabzi plate", "alu sabzi plate"),
        ("pyaaz salad plate", "pyaz salad plate"),
        ("dhaniya leaves bunch", "dhania leaves bunch"),
        ("amchur powder packet", "amchoor powder packet"),
        ("sheera bowl sweet", "shira bowl sweet"),
        ("kheer bowl sweet", "khir bowl sweet"),
        ("sandesh sweet box", "sondesh sweet box"),
        ("luchi plate curry", "loochi plate curry"),
        ("avial bowl coconut", "aviyal bowl coconut"),
        ("appam plate curry", "aappam plate curry"),
        ("puttu plate coconut", "pittu plate coconut"),
        ("hilsa fish curry", "ilish fish curry"),
        ("pulao plate rice", "pulav plate rice"),
        ("kachori plate chutney", "kachauri plate chutney"),
        ("gujiya sweet box", "gujia sweet box"),
        ("tehri plate rice", "tahri plate rice"),
        ("earphone case cable", "ear phone case cable"),
        ("earbud case charge", "ear bud case charge"),
        ("powerbank cable charge", "power bank cable charge"),
        ("mousepad desk mat", "mouse pad desk mat"),
        ("webcam cover lens", "web cam cover lens"),
        ("pendrive slot usb", "pen drive slot usb"),
        ("memorycard slot phone", "memory card slot phone"),
        ("simcard tray phone", "sim card tray phone"),
        ("debitcard pin bank", "debit card pin bank"),
        ("creditcard bill bank", "credit card bill bank"),
        ("giftcard balance shop", "gift card balance shop"),
        ("boardingpass gate flight",
         "boarding pass gate flight"),
        ("idcard photo office", "id card photo office"),
        ("rationcard shop grain", "ration card shop grain"),
        ("pressurecooker whistle steam",
         "pressure cooker whistle steam"),
        ("washingmachine drum wash",
         "washing machine drum wash"),
        ("ceilingfan blade speed", "ceiling fan blade speed"),
        ("tablefan blade speed", "table fan blade speed"),
        ("exhaustfan vent kitchen", "exhaust fan vent kitchen"),
        ("waterpurifier filter candle",
         "water purifier filter candle"),
        ("icecream cup mango", "ice cream cup mango"),
        ("coldcoffee glass cafe", "cold coffee glass cafe"),
        ("peanutbutter jar toast", "peanut butter jar toast"),
        ("coconutwater glass beach",
         "coconut water glass beach"),
        ("lunchbox bag school", "lunch box bag school"),
        ("tiffinbox bag office", "tiffin box bag office"),
        ("storybook shelf child", "story book shelf child"),
        ("comicbook shelf child", "comic book shelf child"),
        ("hairfall remedy oil", "hair fall remedy oil"),
        ("weightloss plan diet", "weight loss plan diet"),
        ("bloodtest report lab", "blood test report lab"),
        ("bloodsugar report lab", "blood sugar report lab"),
        ("heartrate sensor watch", "heart rate sensor watch"),
    ])


# --- search: Indian everyday acronyms ----------------------------------------

def test_indian_everyday_acronyms():
    _pairs([
        ("imps transfer bank",
         "immediate payment service transfer bank"),
        ("rtgs transfer bank",
         "real time gross settlement transfer bank"),
        ("micr code cheque",
         "magnetic ink character recognition code cheque"),
        ("tcs certificate tax",
         "tax collected at source certificate tax"),
        ("hsn code goods",
         "harmonised system of nomenclature code goods"),
        ("cin number company",
         "corporate identification number company"),
        ("roc office filing",
         "registrar of companies office filing"),
        ("mca portal filing",
         "ministry of corporate affairs portal filing"),
        ("ugc grant university",
         "university grants commission grant university"),
        ("aicte approval college",
         "all india council for technical education "
         "approval college"),
        ("naac grade college",
         "national assessment and accreditation council "
         "grade college"),
        ("nta exam notice", "national testing agency exam notice"),
        ("cuet exam form",
         "common university entrance test exam form"),
        ("clat exam form", "common law admission test exam form"),
        ("icds centre children",
         "integrated child development services centre children"),
        ("nhm mission health", "national health mission health"),
        ("nhai highway project",
         "national highways authority of india highway project"),
        ("fci godown grain",
         "food corporation of india godown grain"),
        ("nabard loan bank",
         "national bank for agriculture and rural "
         "development loan bank"),
        ("sidbi loan bank",
         "small industries development bank of india loan bank"),
        ("drdo lab research",
         "defence research and development organisation "
         "lab research"),
        ("ongc plant gas",
         "oil and natural gas corporation plant gas"),
        ("bhel plant power",
         "bharat heavy electricals limited plant power"),
        ("epfo office pf",
         "employees provident fund organisation office pf"),
        ("pmay house scheme",
         "pradhan mantri awas yojana house scheme"),
        ("apy pension scheme", "atal pension yojana pension scheme"),
        ("idv value car", "insured declared value car"),
        ("ncb discount premium",
         "no claim bonus discount premium"),
        ("rrb exam notice", "railway recruitment board exam notice"),
        ("ibps exam notice",
         "institute of banking personnel selection exam notice"),
        ("vpa address payment", "virtual payment address payment"),
        ("nach mandate bank",
         "national automated clearing house mandate bank"),
        ("ecs mandate bank",
         "electronic clearing service mandate bank"),
    ])


# --- extraction: metadata identity -------------------------------------------

def test_dc_and_scholarly_metadata_identity():
    result = _page(head=(
        "<meta name='dc.contributor' content='Asha Rao'>"
        "<meta name='dc.contributor' content='Ravi Menon'>"
        "<meta name='dc.format' content='application/pdf'>"
        "<meta name='dc.identifier' content='doi:10.1/rain'>"
        "<meta name='dc.type' content='Text'>"
        "<meta name='citation_book_title' content='Rain Book'>"
        "<meta name='citation_series_title' "
        "content='Rain Series'>"
        "<meta name='citation_edition' content='2nd'>"
        "<meta name='citation_abstract_html_url' "
        "content='/abstract'>"
        "<meta name='citation_fulltext_html_url' "
        "content='/fulltext'>"
        "<meta name='citation_technical_report_institution' "
        "content='Rain Institute'>"
        "<meta name='citation_patent_country' content='IN'>"))
    metadata = result["metadata"]
    assert metadata["contributor"] == \
        "Asha Rao, Ravi Menon", metadata
    assert metadata["format"] == "application/pdf", metadata
    assert metadata["identifier"] == "doi:10.1/rain", metadata
    # dc.type is the resource type when og:type is absent.
    assert metadata["type"] == "Text", metadata
    assert metadata["book_title"] == "Rain Book", metadata
    assert metadata["series_title"] == "Rain Series", metadata
    assert metadata["edition"] == "2nd", metadata
    # Abstract/fulltext addresses are stated as links,
    # resolved like pdf_url — never fetched.
    assert metadata["abstract_url"] == \
        "https://example.com/abstract", metadata
    assert metadata["fulltext_url"] == \
        "https://example.com/fulltext", metadata
    assert metadata["technical_report_institution"] == \
        "Rain Institute", metadata
    assert metadata["patent_country"] == "IN", metadata
    # A script address is not a link to hand out.
    bad = _page(head=(
        "<meta name='citation_fulltext_html_url' "
        "content='javascript:alert(1)'>"))["metadata"]
    assert bad["fulltext_url"] == "", bad
    # Empty when the page publishes none, like doi/journal.
    plain = _page()["metadata"]
    for key in ("contributor", "format", "identifier",
                "book_title", "series_title", "edition",
                "abstract_url", "fulltext_url",
                "technical_report_institution",
                "patent_country"):
        assert plain[key] == "", (key, plain)


# --- extraction: figure images and definition structure ----------------------

def test_figure_images_and_dl_div_structure():
    result = _page(body=(
        f"<article><p>{BODY}</p>"
        "<figure><img src='/a.png' alt='First rain'>"
        "<img src='/b.png' alt='Second rain'>"
        "<figcaption>Two rains</figcaption></figure>"
        "<dl><div><dt>Monsoon</dt>"
        "<dd>Seasonal rain over hills</dd></div>"
        "<div><dt>Delta</dt>"
        "<dd>River mouth land</dd></div></dl>"
        "</article>"))
    markdown = result["markdown"]
    # Every figure image states in markdown, not only the
    # first (the second stated in the images list only).
    assert "![First rain](https://example.com/a.png)" \
        in markdown, markdown
    assert "![Second rain](https://example.com/b.png)" \
        in markdown, markdown
    assert "Two rains" in markdown, markdown
    # A dl>div group is the definition list it is.
    assert "Monsoon" in markdown, markdown
    assert "Seasonal rain over hills" in markdown, markdown
    assert "Delta" in markdown, markdown
    assert "River mouth land" in markdown, markdown
    lists = result["lists"]
    assert any(
        [item["text"] for item in entry["items"]] == [
            "Monsoon: Seasonal rain over hills",
            "Delta: River mouth land"]
        for entry in lists), lists


def test_disabled_form_state_and_option_values():
    result = _page(body=(
        f"<article><p>{BODY}</p><form>"
        "<fieldset disabled><legend>Berth choices</legend>"
        "<label><input type='checkbox' value='Lower' "
        "checked required> Berth</label></fieldset>"
        "<label>City <select name='city'>"
        "<option value='PNQ'>Pune</option>"
        "<option value='BOM' disabled>Mumbai</option>"
        "<optgroup label='South' disabled>"
        "<option value='BLR'>Bengaluru</option></optgroup>"
        "<option label='Kochi (COK)' value='COK'></option>"
        "</select></label>"
        "</form></article>"))
    markdown = result["markdown"]
    # A disabled fieldset disables its controls; they read
    # as enabled choices before.
    assert "Berth choices" in markdown, markdown
    assert "disabled" in markdown, markdown
    # A required checkbox states its constraint beside
    # its value/state, like every other control.
    assert "Lower (checked)" in markdown, markdown
    assert "required" in markdown, markdown
    # Published option values and disabled options/groups
    # state honestly, in published order; a label-only
    # option is not dropped.
    assert "Pune (PNQ)" in markdown, markdown
    assert "Mumbai (BOM) (disabled)" in markdown, markdown
    assert "South (disabled)" in markdown, markdown
    assert "Bengaluru (BLR)" in markdown, markdown
    assert "Kochi (COK)" in markdown, markdown
    assert markdown.index("Pune") < markdown.index("Mumbai") \
        < markdown.index("Bengaluru") \
        < markdown.index("Kochi"), markdown


# --- extraction: structured fields -------------------------------------------

def test_job_course_book_dataset_fields():
    job = _shell(
        '{"@type":"JobPosting","title":"Rain Analyst",'
        '"hiringOrganization":"Rain Org","directApply":true,'
        '"jobStartDate":"2026-02-01",'
        '"incentiveCompensation":"Monsoon bonus",'
        '"securityClearanceRequirement":"Police verified",'
        '"physicalRequirement":"Field visits",'
        '"sensoryRequirement":"Colour vision",'
        '"specialCommitments":"Veteran friendly"}')
    markdown = job["markdown"]
    for fact in ("Direct apply: yes", "2026-02-01",
                 "Monsoon bonus", "Police verified",
                 "Field visits", "Colour vision",
                 "Veteran friendly"):
        assert fact in markdown, (fact, markdown)

    course = _shell(
        '{"@type":"Course","name":"Monsoon Science",'
        '"provider":"Rain University",'
        '"coursePrerequisites":"Basic physics",'
        '"financialAidEligible":true,'
        '"hasCourseInstance":{"@type":"CourseInstance",'
        '"courseMode":"online","location":"Rain Campus"}}')
    markdown = course["markdown"]
    for fact in ("Basic physics", "Financial aid: eligible",
                 "Rain Campus"):
        assert fact in markdown, (fact, markdown)

    book = _shell(
        '{"@type":"Book","name":"Rain Book",'
        '"author":"Asha Rao","editor":"Ravi Menon",'
        '"genre":"Climate","abridged":true,'
        '"isPartOf":"Rain Series"}')
    markdown = book["markdown"]
    for fact in ("Ravi Menon", "Climate", "Abridged: yes",
                 "Rain Series"):
        assert fact in markdown, (fact, markdown)

    dataset = _shell(
        '{"@type":"Dataset","name":"Rain Data",'
        '"creator":"Rain Institute","version":"2.1",'
        '"identifier":"doi:10.1/rain",'
        '"keywords":"monsoon, rainfall","size":"12 MB",'
        '"measurementTechnique":"Rain gauge",'
        '"funder":"Rain Trust","isAccessibleForFree":false,'
        '"includedInDataCatalog":"Rain Catalog"}')
    markdown = dataset["markdown"]
    for fact in ("2.1", "doi:10.1/rain", "monsoon, rainfall",
                 "12 MB", "Rain gauge", "Rain Trust",
                 "Access: not free", "Rain Catalog"):
        assert fact in markdown, (fact, markdown)


def test_person_and_organisation_fields():
    person = _shell(
        '{"@type":"Person","name":"Asha Rao",'
        '"jobTitle":"Scientist",'
        '"birthPlace":{"@type":"Place","name":"Pune",'
        '"address":"FC Road"},'
        '"deathDate":"2020-01-01","deathPlace":"Mumbai",'
        '"memberOf":"Rain Society",'
        '"hasOccupation":"Meteorologist"}')
    markdown = person["markdown"]
    for fact in ("Pune, FC Road", "2020-01-01", "Mumbai",
                 "Rain Society", "Meteorologist"):
        assert fact in markdown, (fact, markdown)

    # An organisation shell stating only these facts was
    # refused whole; they are its published identity.
    org = _shell(
        '{"@type":"Organization","name":"Rain Institute",'
        '"legalName":"Rain Institute Trust",'
        '"parentOrganization":"Rain Council",'
        '"foundingLocation":"Pune",'
        '"dissolutionDate":"2020-01-01",'
        '"areaServed":"Maharashtra","award":"Rain Award",'
        '"knowsAbout":"Monsoon science"}')
    markdown = org["markdown"]
    for fact in ("Rain Institute Trust", "Rain Council",
                 "Pune", "2020-01-01", "Maharashtra",
                 "Rain Award", "Monsoon science"):
        assert fact in markdown, (fact, markdown)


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
        ("Play", [f"Act {i}: {words} scene number {i}"
                  for i in range(1, 60)], r"Act \d+: "),
        ("Play", [f"Scene {i}: {words} dialogue number {i}"
                  for i in range(1, 60)], r"Scene \d+: "),
        ("Book", [f"Part {i}: {words} story number {i}"
                  for i in range(1, 60)], r"Part \d+: "),
        ("Course", [f"Module {i}: {words} topic number {i}"
                    for i in range(1, 60)], r"Module \d+: "),
        ("Course", [f"Lesson {i}: {words} topic number {i}"
                    for i in range(1, 60)], r"Lesson \d+: "),
        ("Course", [f"Topic {i}: {words} subject number {i}"
                    for i in range(1, 60)], r"Topic \d+: "),
        ("Course",
         [f"Exercise {i}: {words} practice number {i}"
          for i in range(1, 60)], r"Exercise \d+: "),
        ("Course", [f"Example {i}: {words} worked number {i}"
                    for i in range(1, 60)], r"Example \d+: "),
        ("Paper", [f"Figure {i}: {words} chart number {i}"
                   for i in range(1, 60)], r"Figure \d+: "),
        ("Paper", [f"Table {i}: {words} data number {i}"
                   for i in range(1, 60)], r"Table \d+: "),
        ("Paper",
         [f"Equation {i}: {words} formula number {i}"
          for i in range(1, 60)], r"Equation \d+: "),
        ("Paper", [f"Theorem {i}: {words} proof number {i}"
                   for i in range(1, 60)], r"Theorem \d+: "),
        ("Report",
         [f"Appendix {i}: {words} note number {i}"
          for i in range(1, 60)], r"Appendix \d+: "),
        ("Report",
         [f"Annexure {i}: {words} form number {i}"
          for i in range(1, 60)], r"Annexure \d+: "),
        ("Case", [f"Exhibit {i}: {words} evidence number {i}"
                  for i in range(1, 60)], r"Exhibit \d+: "),
        ("Act", [f"Schedule {i}: {words} clause number {i}"
                 for i in range(1, 60)], r"Schedule \d+: "),
        ("Judgment",
         [f"Paragraph {i}: {words} text number {i}"
          for i in range(1, 60)], r"Paragraph \d+: "),
        ("Song", [f"Verse {i}: {words} song number {i}"
                  for i in range(1, 60)], r"Verse \d+: "),
        ("Exam", [f"Answer {i}: {words} solution number {i}"
                  for i in range(1, 60)], r"Answer \d+: "),
        ("Exam", [f"Solution {i}: {words} answer number {i}"
                  for i in range(1, 60)], r"Solution \d+: "),
        ("Orders", [f"Order {i}: {words} item number {i}"
                    for i in range(1, 60)], r"Order \d+: "),
        ("Support", [f"Ticket {i}: {words} issue number {i}"
                     for i in range(1, 60)], r"Ticket \d+: "),
        ("Court", [f"Case {i}: {words} hearing number {i}"
                   for i in range(1, 60)], r"Case \d+: "),
        ("Bugs", [f"Issue {i}: {words} bug number {i}"
                  for i in range(1, 60)], r"Issue \d+: "),
        ("Work", [f"Task {i}: {words} work number {i}"
                  for i in range(1, 60)], r"Task \d+: "),
        ("Results",
         [f"Quarter {i}: {words} results number {i}"
          for i in range(1, 60)], r"Quarter \d+: "),
        ("Plan", [f"Year {i}: {words} plan number {i}"
                  for i in range(1, 60)], r"Year \d+: "),
        ("Route", [f"Stop {i}: {words} station number {i}"
                   for i in range(1, 60)], r"Stop \d+: "),
        ("Clinic", [f"Visit {i}: {words} clinic number {i}"
                    for i in range(1, 60)], r"Visit \d+: "),
        ("Changelog",
         [f"Release {i}: {words} changes number {i}"
          for i in range(1, 60)], r"Release \d+: "),
        ("Book", [f"Volume {i}: {words} book number {i}"
                  for i in range(1, 60)], r"Volume \d+: "),
        ("Book", [f"Book {i}: {words} story number {i}"
                  for i in range(1, 60)], r"Book \d+: "),
        ("Statement",
         [f"01-Jan-2026 UPI payment {words} "
          f"amount {100 + i} balance {5000 + i}"
          for i in range(60)], r"01-Jan-2026 "),
        ("Statement",
         [f"01 Jan 2026 UPI payment {words} "
          f"amount {100 + i} balance {5000 + i}"
          for i in range(60)], r"01 Jan 2026 "),
    ]
    for heading, lines, first_re in families:
        _entry_chunks(heading, lines, first_re)


# --- citation folding ----------------------------------------------------------

def test_citation_folding_new_families():
    cases = [
        ("town at sholapur textile", "town at solapur textile today"),
        ("fort at ahmednagar town",
         "fort at ahilyanagar town today"),
        ("city of jeypore pink", "city of jaipur pink today"),
        ("hills of coorg coffee", "hills of kodagu coffee today"),
        ("port at chittagong city",
         "port at chattogram city today"),
        ("town of tiflis old", "town of tbilisi old today"),
        ("city of kiev river", "city of kyiv river today"),
        ("city of nanking river", "city of nanjing river today"),
        ("port of danzig city", "port of gdansk city today"),
        ("castle at praha town", "castle at prague town today"),
        ("bowl of khichri ghee", "bowl of khichdi ghee today"),
        ("plate of alu sabzi", "plate of aloo sabzi today"),
        ("fish of ilish curry", "fish of hilsa curry today"),
        ("plate of pulav rice", "plate of pulao rice today"),
        ("immediate payment service transfer",
         "imps transfer bank today"),
        ("real time gross settlement transfer",
         "rtgs transfer bank today"),
        ("corporate identification number",
         "cin number company today"),
        ("registrar of companies",
         "roc office filing today"),
        ("university grants commission grant",
         "ugc grant university today"),
        ("national health mission",
         "nhm mission health today"),
        ("food corporation of india godown",
         "fci godown grain today"),
        ("employees provident fund organisation office",
         "epfo office pf today"),
        ("pradhan mantri awas yojana house",
         "pmay house scheme today"),
        ("no claim bonus discount", "ncb discount premium today"),
        ("earphone case cable", "ear phone case cable today"),
        ("powerbank cable charge", "power bank cable charge today"),
        ("boardingpass gate flight",
         "boarding pass gate flight today"),
        ("pressurecooker whistle steam",
         "pressure cooker whistle steam today"),
        ("icecream cup mango", "ice cream cup mango today"),
        ("bloodtest report lab", "blood test report lab today"),
    ]
    for quote, source in cases:
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert result["valid"], (quote, source, result)
        assert result["citations"][0]["match"] == "normalized", (
            quote, source)
    for quote, source in (
            ("town at sholapur textile",
             "town at kannur textile today"),
            ("immediate payment service transfer",
             "immediate payment transfer today")):
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert not result["valid"], (quote, source)
