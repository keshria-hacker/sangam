"""P40-EXTRACT-RAG: renamed places continued again,
institution/everyday acronyms, subject shortenings,
transliteration spellings and joined/spaced compounds;
form type/constraint honesty, structured travel/hotel/
movie/music/podcast/article/job/person/org/event/review/
government/medical fields and product size/returns;
footnote/reference/abbreviation-definition chunk context;
citation folding for the new families (normalized, never
exact).

Failing-first probes on base a3f86896: osmanabad/dharashiv,
faizabad/ayodhya, simla/shimla, ooty/udhagamandalam,
tanjore/thanjavur, cawnpore/kanpur, dacca/dhaka,
rangoon/yangon, peking/beijing and atm/gps/usb/pdf/html/
cng/lpg/dth/ott/nri/msme/irctc/uidai/sebi/nse/bse/iit/
iim/aiims/neet/jee/upsc/ssc/cbse/icse/lic/sbi covered only
partly; signin/backup/offline/cellphone/smartwatch/
handbag/sunglasses/toothbrush/goodnight/goodmorning/
thankyou/newyear did not meet their spaced spellings. A
tel/url/time field stated no type and pattern/step/
maxlength constraints vanished. A Flight shell was refused
js_only and a TrainTrip stated only its provider; hotel
stars/check-in, movie rating/language, podcast episode,
article paywall, product size/returns and more published
structured fields were dropped. A footnote/reference list
split mid-entry, losing the marker that names the entry.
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


# --- search: renamed places, continued again --------------------------------

def test_renamed_place_aliases_continued_again():
    _pairs([
        ("aurangabad fort", "chhatrapati sambhajinagar fort"),
        ("sambhajinagar fort", "aurangabad fort"),
        ("osmanabad district", "dharashiv district"),
        ("dharashiv district", "osmanabad district"),
        ("faizabad station", "ayodhya station"),
        ("ayodhya station", "faizabad station"),
        ("simla hills", "shimla hills"),
        ("ooty lake", "udhagamandalam lake"),
        ("udhagamandalam lake", "ooty lake"),
        ("tanjore temple", "thanjavur temple"),
        ("tinnevelly station", "tirunelveli station"),
        ("cawnpore station", "kanpur station"),
        ("dacca city", "dhaka city"),
        ("rangoon city", "yangon city"),
        ("peking city", "beijing city"),
        ("beijing city", "peking city"),
    ])


# --- search: institution and everyday acronyms -------------------------------

def test_institution_and_everyday_acronyms():
    _pairs([
        ("atm nearby cash", "automated teller machine nearby cash"),
        ("automated teller machine nearby", "atm nearby cash"),
        ("gps location tracking",
         "global positioning system location tracking"),
        ("global positioning system location",
         "gps location tracking"),
        ("usb cable charging", "universal serial bus cable charging"),
        ("pdf file download",
         "portable document format file download"),
        ("portable document format file", "pdf file download"),
        ("html page source",
         "hypertext markup language page source"),
        ("cng pump nearby", "compressed natural gas pump nearby"),
        ("lpg cylinder booking",
         "liquefied petroleum gas cylinder booking"),
        ("liquefied petroleum gas cylinder",
         "lpg cylinder booking"),
        ("dth recharge plan", "direct to home recharge plan"),
        ("ott platform movies", "over the top platform movies"),
        ("nri account opening", "non resident indian account opening"),
        ("non resident indian account", "nri account opening"),
        ("huf account tax", "hindu undivided family account tax"),
        ("msme registration certificate",
         "micro small medium enterprises registration certificate"),
        ("fssai license food",
         "food safety and standards authority of india license food"),
        ("irctc ticket booking",
         "indian railway catering and tourism corporation ticket booking"),
        ("uidai aadhaar update",
         "unique identification authority of india aadhaar update"),
        ("sebi circular market",
         "securities and exchange board of india circular market"),
        ("nse stock price", "national stock exchange stock price"),
        ("bse sensex today", "bombay stock exchange sensex today"),
        ("iit admission cutoff",
         "indian institute of technology admission cutoff"),
        ("iim admission cutoff",
         "indian institute of management admission cutoff"),
        ("aiims hospital delhi",
         "all india institute of medical sciences hospital delhi"),
        ("neet exam result",
         "national eligibility entrance test exam result"),
        ("jee main result", "joint entrance examination main result"),
        ("upsc exam notification",
         "union public service commission exam notification"),
        ("ssc exam notification",
         "staff selection commission exam notification"),
        ("cbse board result",
         "central board of secondary education board result"),
        ("icse board result",
         "indian certificate of secondary education board result"),
        ("lic policy premium",
         "life insurance corporation policy premium"),
        ("sbi account opening", "state bank of india account opening"),
        ("state bank of india account", "sbi account opening"),
    ])


# --- search: shortenings, transliterations, compounds ------------------------

def test_shortenings_transliterations_compounds():
    _pairs([
        ("sci lab practical", "science laboratory practical"),
        ("chem lab practical", "chemistry laboratory practical"),
        ("phy lab practical", "physics laboratory practical"),
        ("hist book chapter", "history book chapter"),
        ("geo map chapter", "geography map chapter"),
        ("resv ticket counter", "reservation ticket counter"),
        ("regn number plate", "registration number plate"),
        ("navratri festival holiday", "navaratri festival holiday"),
        ("muharram holiday list", "moharam holiday list"),
        ("biryani plate served", "biriyani plate served"),
        ("idli plate served", "idly plate served"),
        ("sabzi bowl served", "sabji bowl served"),
        ("signin page opened", "sign in page opened"),
        ("sign in page", "signin page opened"),
        ("backup file saved", "back up file saved"),
        ("offline mode enabled", "off line mode enabled"),
        ("off line mode", "offline mode enabled"),
        ("cellphone number saved", "cell phone number saved"),
        ("smartwatch price listed", "smart watch price listed"),
        ("handbag price listed", "hand bag price listed"),
        ("sunglasses price listed", "sun glasses price listed"),
        ("toothbrush pack listed", "tooth brush pack listed"),
        ("goodnight message sent", "good night message sent"),
        ("goodmorning message sent", "good morning message sent"),
        ("thankyou message sent", "thank you message sent"),
        ("newyear party planned", "new year party planned"),
    ])


# --- extraction: form type and constraint honesty ----------------------------

def test_form_type_and_constraints_stated():
    result = _page(body=(
        f"<article><p>{BODY}</p><form>"
        "<label>Phone <input type='tel' name='phone' "
        "pattern='[0-9]{10}' maxlength='10'></label>"
        "<label>Site <input type='url' name='site'></label>"
        "<label>Visit time <input type='time' name='t'></label>"
        "<label>Visit month <input type='month' name='m'></label>"
        "<label>Age <input type='number' name='age' min='18' "
        "max='99' step='1'></label>"
        "<label>Notes <textarea name='notes' maxlength='200'>"
        "</textarea></label>"
        "<label>Code <input name='code' minlength='4' "
        "maxlength='8'></label>"
        "</form></article>"))
    markdown = result["markdown"]
    assert "tel" in markdown or "phone" in markdown.casefold()
    assert "[0-9]{10}" in markdown, markdown
    assert "url" in markdown.casefold(), markdown
    assert "time" in markdown.casefold(), markdown
    assert "month" in markdown.casefold(), markdown
    assert "step" in markdown, markdown
    assert "200" in markdown, markdown
    assert "minlength" in markdown or "at least 4" in markdown, \
        markdown


# --- extraction: structured travel and hotel honesty -------------------------

def test_flight_train_bus_structured_shells():
    flight = _shell(
        '{"@type":"Flight","flightNumber":"AI101",'
        '"airline":{"@type":"Airline","name":"Air India"},'
        '"departureAirport":{"@type":"Airport",'
        '"name":"Pune Airport","iataCode":"PNQ"},'
        '"arrivalAirport":{"@type":"Airport",'
        '"name":"Delhi Airport","iataCode":"DEL"},'
        '"departureTime":"2026-12-20T10:00",'
        '"arrivalTime":"2026-12-20T12:00"}')
    markdown = flight["markdown"]
    assert "AI101" in markdown, markdown
    assert "Air India" in markdown, markdown
    assert "Pune Airport" in markdown and "PNQ" in markdown
    assert "Delhi Airport" in markdown and "DEL" in markdown
    assert "2026-12-20T10:00" in markdown, markdown

    train = _shell(
        '{"@type":"TrainTrip","name":"Deccan Express",'
        '"trainNumber":"11007",'
        '"departureStation":{"@type":"TrainStation",'
        '"name":"Pune Junction"},'
        '"arrivalStation":{"@type":"TrainStation",'
        '"name":"Mumbai CSMT"},'
        '"departureTime":"2026-12-20T07:00",'
        '"arrivalTime":"2026-12-20T11:00",'
        '"provider":{"@type":"Organization",'
        '"name":"Indian Railways"}}')
    markdown = train["markdown"]
    assert "11007" in markdown, markdown
    assert "Pune Junction" in markdown, markdown
    assert "Mumbai CSMT" in markdown, markdown
    assert "2026-12-20T07:00" in markdown, markdown

    bus = _shell(
        '{"@type":"BusTrip","name":"Hill Bus",'
        '"busNumber":"MH12-1234",'
        '"departureBusStop":{"@type":"BusStop",'
        '"name":"Pune Stand"},'
        '"arrivalBusStop":{"@type":"BusStop",'
        '"name":"Nashik Stand"},'
        '"departureTime":"2026-12-20T07:00",'
        '"arrivalTime":"2026-12-20T11:00",'
        '"provider":{"@type":"Organization","name":"MSRTC"}}')
    markdown = bus["markdown"]
    assert "MH12-1234" in markdown, markdown
    assert "Pune Stand" in markdown, markdown
    assert "Nashik Stand" in markdown, markdown


def test_hotel_movie_music_podcast_fields():
    hotel = _shell(
        '{"@type":"Hotel","name":"Hill Hotel",'
        '"starRating":{"@type":"Rating","ratingValue":4},'
        '"checkinTime":"14:00","checkoutTime":"11:00",'
        '"petsAllowed":true,'
        '"amenityFeature":['
        '{"@type":"LocationFeatureSpecification","name":"Pool"},'
        '{"@type":"LocationFeatureSpecification","name":"Wifi"}],'
        '"address":{"@type":"PostalAddress",'
        '"addressLocality":"Pune"},"telephone":"+91-123",'
        '"priceRange":"Rs"}')
    markdown = hotel["markdown"]
    assert "14:00" in markdown and "11:00" in markdown, markdown
    assert "Pool" in markdown and "Wifi" in markdown, markdown
    assert "ets" in markdown, markdown  # Pets allowed stated
    assert "tar" in markdown and "4" in markdown, markdown

    movie = _shell(
        '{"@type":"Movie","name":"Monsoon Film",'
        '"director":{"@type":"Person","name":"Asha Rao"},'
        '"duration":"PT2H","genre":"Drama",'
        '"datePublished":"2026-01-01","contentRating":"U/A",'
        '"inLanguage":"hi","countryOfOrigin":"IN",'
        '"productionCompany":{"@type":"Organization",'
        '"name":"Hill Films"}}')
    markdown = movie["markdown"]
    assert "U/A" in markdown, markdown
    assert "Hill Films" in markdown, markdown
    assert "hi" in markdown, markdown

    music = _shell(
        '{"@type":"MusicAlbum","name":"Rain Songs",'
        '"byArtist":{"@type":"MusicGroup","name":"Hill Band"},'
        '"numTracks":10,"genre":"Folk",'
        '"datePublished":"2026-01-01",'
        '"track":[{"@type":"MusicRecording",'
        '"name":"First Rain","duration":"PT3M"}]}')
    markdown = music["markdown"]
    assert "Folk" in markdown, markdown
    assert "10" in markdown, markdown
    assert "First Rain" in markdown, markdown

    podcast = _shell(
        '{"@type":"PodcastEpisode","name":"Monsoon ep",'
        '"episodeNumber":5,"seasonNumber":2,'
        '"duration":"PT30M","datePublished":"2026-06-01",'
        '"partOfSeries":{"@type":"PodcastSeries",'
        '"name":"Weather Cast"},'
        '"associatedMedia":{"@type":"MediaObject",'
        '"contentUrl":"https://example.com/ep.mp3"}}')
    markdown = podcast["markdown"]
    assert "pisode" in markdown and "5" in markdown, markdown
    assert "eason" in markdown and "2" in markdown, markdown
    assert "https://example.com/ep.mp3" in markdown, markdown


def test_article_job_person_org_event_review_fields():
    article = _shell(
        '{"@type":"NewsArticle","headline":"Monsoon arrives",'
        '"author":{"@type":"Person","name":"Asha Rao"},'
        '"datePublished":"2026-06-01","articleSection":"Weather",'
        '"wordCount":800,"inLanguage":"en",'
        '"publisher":{"@type":"Organization","name":"Hill News"},'
        '"isAccessibleForFree":false,'
        '"isPartOf":{"@type":"Periodical","name":"Hill Daily",'
        '"issn":"1234-5678"}}')
    markdown = article["markdown"]
    assert "800" in markdown, markdown
    assert "1234-5678" in markdown, markdown
    assert "aywall" in markdown or "not free" in markdown \
        or "subscription" in markdown.casefold(), markdown

    job = _shell(
        '{"@type":"JobPosting","title":"Data Analyst",'
        '"description":"Analyse rain data",'
        '"datePosted":"2026-12-01","validThrough":"2026-12-31",'
        '"employmentType":"FULL_TIME",'
        '"hiringOrganization":{"@type":"Organization",'
        '"name":"RainCo"},"workHours":"40 hours",'
        '"industry":"Weather",'
        '"occupationalCategory":"Data"}')
    markdown = job["markdown"]
    assert "40 hours" in markdown, markdown
    assert "Weather" in markdown, markdown

    person = _shell(
        '{"@type":"Person","name":"Asha Rao",'
        '"jobTitle":"Meteorologist","nationality":"Indian",'
        '"sameAs":["https://example.com/asha"]}')
    markdown = person["markdown"]
    assert "Indian" in markdown, markdown
    assert "https://example.com/asha" in markdown, markdown

    org = _shell(
        '{"@type":"Organization","name":"RainCo",'
        '"foundingDate":"2010",'
        '"founder":{"@type":"Person","name":"Asha Rao"},'
        '"numberOfEmployees":50,'
        '"sameAs":["https://example.com/rainco"]}')
    markdown = org["markdown"]
    assert "Asha Rao" in markdown, markdown
    assert "https://example.com/rainco" in markdown, markdown

    event = _shell(
        '{"@type":"Event","name":"Monsoon Fest",'
        '"startDate":"2026-12-20T18:00",'
        '"endDate":"2026-12-20T21:00","doorTime":"17:00",'
        '"location":{"@type":"Place","name":"Hill Ground"},'
        '"maximumAttendeeCapacity":500,'
        '"remainingAttendeeCapacity":120,'
        '"isAccessibleForFree":true,"inLanguage":"hi"}')
    markdown = event["markdown"]
    assert "17:00" in markdown, markdown
    assert "500" in markdown and "120" in markdown, markdown

    review = _shell(
        '{"@type":"Review",'
        '"itemReviewed":{"@type":"Product","name":"Rain Jacket"},'
        '"author":{"@type":"Person","name":"Asha"},'
        '"reviewRating":{"@type":"Rating","ratingValue":5,'
        '"bestRating":5},"datePublished":"2026-06-01",'
        '"reviewBody":"Kept me dry in heavy rain.",'
        '"positiveNotes":{"@type":"ItemList",'
        '"itemListElement":["Waterproof"]},'
        '"negativeNotes":{"@type":"ItemList",'
        '"itemListElement":["Heavy"]}}')
    markdown = review["markdown"]
    assert "2026-06-01" in markdown, markdown
    assert "Waterproof" in markdown, markdown
    assert "Heavy" in markdown, markdown


def test_product_size_returns_gov_medical_fields():
    product = _shell(
        '{"@type":"Product","name":"Rain Jacket",'
        '"brand":{"@type":"Brand","name":"HillWear"},'
        '"sku":"RJ-001","color":"Blue","size":"L",'
        '"material":"Nylon",'
        '"offers":{"@type":"Offer","price":999,'
        '"priceCurrency":"INR",'
        '"availability":"https://schema.org/InStock",'
        '"hasMerchantReturnPolicy":'
        '{"@type":"MerchantReturnPolicy",'
        '"merchantReturnDays":15}}}')
    markdown = product["markdown"]
    assert "ize" in markdown and "L" in markdown, markdown
    assert "eturn" in markdown and "15" in markdown, markdown

    gov = _shell(
        '{"@type":"GovernmentService","name":"Birth certificate",'
        '"serviceType":"Certificate",'
        '"provider":{"@type":"Organization",'
        '"name":"Municipal Corporation"},"areaServed":"Pune",'
        '"availableChannel":{"@type":"ServiceChannel",'
        '"serviceUrl":"https://example.com/apply",'
        '"servicePhone":"+91-123"},'
        '"audience":{"@type":"Audience",'
        '"audienceType":"Residents"}}')
    markdown = gov["markdown"]
    assert "Certificate" in markdown, markdown
    assert "Pune" in markdown, markdown
    assert "https://example.com/apply" in markdown, markdown
    assert "Residents" in markdown, markdown

    medical = _shell(
        '{"@type":"MedicalCondition","name":"Dengue",'
        '"signOrSymptom":[{"@type":"MedicalSymptom",'
        '"name":"Fever"}],'
        '"possibleTreatment":{"@type":"MedicalTherapy",'
        '"name":"Rest and fluids"},'
        '"riskFactor":{"@type":"MedicalRiskFactor",'
        '"name":"Mosquito bites"}}')
    markdown = medical["markdown"]
    assert "Mosquito bites" in markdown, markdown

    drug = _shell(
        '{"@type":"Drug","name":"Paracetamol",'
        '"activeIngredient":"Paracetamol 500mg",'
        '"dosageForm":"Tablet","administrationRoute":"Oral",'
        '"warning":"Do not exceed dose",'
        '"manufacturer":{"@type":"Organization",'
        '"name":"PharmaCo"}}')
    markdown = drug["markdown"]
    assert "Tablet" in markdown, markdown
    assert "Oral" in markdown, markdown
    assert "Do not exceed dose" in markdown, markdown
    assert "PharmaCo" in markdown, markdown


# --- chunk context ------------------------------------------------------------

def test_footnote_reference_chunks_keep_marker():
    text = "# Notes\n\n" + "\n".join(
        f"[^{i}]: Footnote {i} about monsoon rainfall over hills"
        for i in range(60))
    chunks = chunk_text(text)
    assert len(chunks) >= 2
    for chunk in chunks:
        assert "# Notes" in chunk, chunk[:200]
        lines = [line for line in chunk.splitlines() if line.strip()]
        body = [line for line in lines if not line.startswith("#")]
        assert body and body[0].startswith("[^"), chunk[:300]

    refs = "# Refs\n\n" + "\n".join(
        f"[ref{i}]: https://example.com/{i} "
        f'"Rain guide {i} monsoon"' for i in range(60))
    chunks = chunk_text(refs)
    assert len(chunks) >= 2
    for chunk in chunks:
        lines = [line for line in chunk.splitlines() if line.strip()]
        body = [line for line in lines if not line.startswith("#")]
        assert body and body[0].startswith("[ref"), chunk[:300]

    abbr = "# Terms\n\n" + "\n".join(
        f"*[TERM{i}]: Definition {i} monsoon rainfall hills"
        for i in range(60))
    chunks = chunk_text(abbr)
    assert len(chunks) >= 2
    for chunk in chunks:
        lines = [line for line in chunk.splitlines() if line.strip()]
        body = [line for line in lines if not line.startswith("#")]
        assert body and body[0].startswith("*["), chunk[:300]


# --- citation folding ----------------------------------------------------------

def test_citation_folding_new_families():
    cases = [
        ("fort at aurangabad city",
         "fort at chhatrapati sambhajinagar city"),
        ("station at faizabad junction",
         "station at ayodhya junction"),
        ("lake at ooty hills", "lake at udhagamandalam hills"),
        ("automated teller machine nearby",
         "atm nearby cash today"),
        ("portable document format file",
         "pdf file download today"),
        ("liquefied petroleum gas cylinder",
         "lpg cylinder booking today"),
        ("non resident indian account",
         "nri account opening today"),
        ("indian railway catering and tourism corporation ticket",
         "irctc ticket booking today"),
        ("state bank of india account", "sbi account opening today"),
        ("chemistry laboratory practical",
         "chem lab practical today"),
        ("navratri festival holiday",
         "navaratri festival holiday today"),
        ("signin page opened now", "sign in page opened now"),
        ("offline mode enabled now", "off line mode enabled now"),
        ("goodnight message sent now",
         "good night message sent now"),
        ("thankyou message sent now",
         "thank you message sent now"),
    ]
    for quote, source in cases:
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert result["valid"], (quote, source, result)
        assert result["citations"][0]["match"] == "normalized", (
            quote, source)
    for quote, source in (
            ("station at faizabad junction",
             "station at kanpur junction"),
            ("automated teller machine nearby",
             "automated teller machine faraway")):
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert not result["valid"], (quote, source)
