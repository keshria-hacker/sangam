"""P42-EXTRACT-RAG: renamed places continued (Karnataka/
Andhra/Kerala/Tamil/Bengal/Odisha/Assam/Bihar old names,
Rhodesia/Abyssinia/Dahomey/Basutoland/Bechuanaland/
Nyasaland, Constantinople/Smyrna/Angora), river and food/
festival transliterations, tech/everyday acronyms and
joined/spaced compounds; citation volume/issue/pages/
ISSN/ISBN/publisher and article section metadata, video
chapter/description/default track honesty, structured
vehicle/book/person/event/software/medical/place fields;
agenda/day/diary/chat-timestamp/timeline chunk context;
citation folding for the new families (normalized, never
exact).

Failing-first probes on base c7f72b8b: mangalore/shimoga/
tumkur/bellary/bijapur/cuddapah/bezwada/cocanada/
tellicherry/kasargod/wynad/chingleput/negapatam/ramnad/
burdwan/midnapore/berhampore/balasore/keonjhar/nowgong/
monghyr/purnea/brindavan/rhodesia/abyssinia/dahomey/
basutoland/bechuanaland/nyasaland/constantinople/smyrna/
angora scored with the place term unmatched (coverage
0.5); ganga/jumna/kistna/nerbudda/satluj/hugli/baisakhi/
rasogolla/burfi/laddoo/jilapi/halva/chapatti/wada/
oothappam unmatched; sms/vpn/lan/dns/seo/crm/erp/iot/nfc/
lcd/dna/hiv/ecg/mri/vip/rto/puc/aka/fyi/ui/ux covered
only partly; upload/haircut/toothpaste/sunscreen/lipstick/
makeup/handshake/eyebrow/forehead/dishwasher/microwave/
bookshelf/bedsheet/raincoat/volleyball/chessboard/
wallpaper/wristwatch did not meet their spaced spellings.
Citation volume/issue/pages/ISSN/ISBN/publisher and the
article section were dropped from metadata; a video's
chapter/description tracks and a track with no kind
(the HTML default is subtitles) vanished. A Car stated
only its brand; Book illustrator/translator, Person
award/languages, Event sponsor/funder/age range, Software
permissions/storage/memory, MedicalCondition test and
Place payment/access/smoking were dropped. An agenda/
Day-N itinerary/diary/timestamped chat/year timeline
split mid-entry, orphaning the continuation.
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
        ("mangalore port", "mangaluru port"),
        ("mangaluru port", "mangalore port"),
        ("shimoga rain", "shivamogga rain"),
        ("tumkur road", "tumakuru road"),
        ("bellary mine", "ballari mine"),
        ("bijapur fort", "vijayapura fort"),
        ("cuddapah town", "kadapa town"),
        ("bezwada station", "vijayawada station"),
        ("cocanada port", "kakinada port"),
        ("masulipatnam port", "machilipatnam port"),
        ("tellicherry fort", "thalassery fort"),
        ("kasargod beach", "kasaragod beach"),
        ("wynad hills", "wayanad hills"),
        ("chingleput town", "chengalpattu town"),
        ("negapatam port", "nagapattinam port"),
        ("ramnad palace", "ramanathapuram palace"),
        ("burdwan station", "bardhaman station"),
        ("midnapore town", "medinipur town"),
        ("berhampore town", "baharampur town"),
        ("balasore coast", "baleshwar coast"),
        ("keonjhar mine", "kendujhar mine"),
        ("nowgong town", "nagaon town"),
        ("monghyr fort", "munger fort"),
        ("purnea town", "purnia town"),
        ("brindavan temple", "vrindavan temple"),
        ("rhodesia copper", "zimbabwe copper"),
        ("abyssinia coffee", "ethiopia coffee"),
        ("dahomey kingdom", "benin kingdom"),
        ("basutoland mountains", "lesotho mountains"),
        ("bechuanaland desert", "botswana desert"),
        ("nyasaland lake", "malawi lake"),
        ("constantinople walls", "istanbul walls"),
        ("smyrna port", "izmir port"),
        ("angora wool", "ankara wool"),
    ])


# --- search: rivers, transliterations, compounds -----------------------------

def test_rivers_transliterations_and_compounds():
    _pairs([
        ("ganga river bank", "ganges river bank"),
        ("ganges river bank", "ganga river bank"),
        ("jumna river bank", "yamuna river bank"),
        ("kistna river bank", "krishna river bank"),
        ("nerbudda river bank", "narmada river bank"),
        ("satluj river bank", "sutlej river bank"),
        ("hugli river bank", "hooghly river bank"),
        ("bagdad railway line", "baghdad railway line"),
        ("teheran bazaar street", "tehran bazaar street"),
        ("baisakhi festival day", "vaisakhi festival day"),
        ("rasogolla sweet shop", "rasgulla sweet shop"),
        ("burfi sweet shop", "barfi sweet shop"),
        ("laddoo sweet shop", "laddu sweet shop"),
        ("jilapi sweet shop", "jalebi sweet shop"),
        ("halva sweet shop", "halwa sweet shop"),
        ("chapatti bread served", "chapati bread served"),
        ("wada pav stall", "vada pav stall"),
        ("oothappam batter fermented", "uttapam batter fermented"),
        ("upload speed test", "up load speed test"),
        ("haircut salon chair", "hair cut salon chair"),
        ("toothpaste tube empty", "tooth paste tube empty"),
        ("sunscreen lotion bottle", "sun screen lotion bottle"),
        ("lipstick shade red", "lip stick shade red"),
        ("makeup kit box", "make up kit box"),
        ("handshake greeting warm", "hand shake greeting warm"),
        ("eyebrow shape thread", "eye brow shape thread"),
        ("forehead mark red", "fore head mark red"),
        ("dishwasher load full", "dish washer load full"),
        ("microwave oven timer", "micro wave oven timer"),
        ("bookshelf wood polish", "book shelf wood polish"),
        ("bedsheet cotton white", "bed sheet cotton white"),
        ("raincoat jacket hood", "rain coat jacket hood"),
        ("volleyball match court", "volley ball match court"),
        ("chessboard pieces set", "chess board pieces set"),
        ("wallpaper design floral", "wall paper design floral"),
        ("wristwatch strap leather", "wrist watch strap leather"),
    ])


# --- search: tech and everyday acronyms --------------------------------------

def test_tech_and_everyday_acronyms():
    _pairs([
        ("sms alert received", "short message service alert received"),
        ("short message service alert", "sms alert received"),
        ("vpn tunnel setup", "virtual private network tunnel setup"),
        ("virtual private network tunnel", "vpn tunnel setup"),
        ("lan cable plugged", "local area network cable plugged"),
        ("dns server settings", "domain name system server settings"),
        ("seo ranking report", "search engine optimization ranking report"),
        ("search engine optimisation ranking", "seo ranking report"),
        ("crm software licence", "customer relationship management software licence"),
        ("erp software module", "enterprise resource planning software module"),
        ("iot devices list", "internet of things devices list"),
        ("internet of things devices", "iot devices list"),
        ("nfc payment tap", "near field communication payment tap"),
        ("lcd screen repair", "liquid crystal display screen repair"),
        ("dna test report", "deoxyribonucleic acid test report"),
        ("hiv test report", "human immunodeficiency virus test report"),
        ("ecg report filed", "electrocardiogram report filed"),
        ("electrocardiogram report", "ecg report filed"),
        ("mri scan centre", "magnetic resonance imaging scan centre"),
        ("vip pass entry", "very important person pass entry"),
        ("rto office queue", "regional transport office queue"),
        ("puc certificate renewed", "pollution under control certificate renewed"),
        ("aka alias name", "also known as alias name"),
        ("fyi note attached", "for your information note attached"),
        ("ui design screen", "user interface design screen"),
        ("ux research study", "user experience research study"),
    ])


# --- extraction: metadata and track honesty ----------------------------------

def test_citation_volume_and_section_metadata():
    result = _page(head=(
        "<meta name='citation_title' content='Monsoon Study'>"
        "<meta name='citation_volume' content='12'>"
        "<meta name='citation_issue' content='3'>"
        "<meta name='citation_firstpage' content='101'>"
        "<meta name='citation_lastpage' content='120'>"
        "<meta name='citation_issn' content='1234-5678'>"
        "<meta name='citation_isbn' content='978-1-23-456'>"
        "<meta name='citation_publisher' content='Rain Press'>"
        "<meta name='article:section' content='Weather'>"))
    metadata = result["metadata"]
    assert metadata["volume"] == "12", metadata
    assert metadata["issue"] == "3", metadata
    assert metadata["pages"] == "101-120", metadata
    assert metadata["issn"] == "1234-5678", metadata
    assert metadata["isbn"] == "978-1-23-456", metadata
    assert metadata["publisher"] == "Rain Press", metadata
    assert metadata["section"] == "Weather", metadata
    # Empty when the page publishes none, like doi/journal.
    plain = _page()["metadata"]
    for key in ("volume", "issue", "pages", "issn", "isbn",
                "publisher", "section"):
        assert plain[key] == "", (key, plain)


def test_video_track_kinds_stated():
    result = _page(body=(
        f"<article><p>{BODY}</p>"
        "<video src='/v/rain.mp4'>"
        "<track kind='chapters' src='/v/chapters.vtt' "
        "label='Chapters'>"
        "<track kind='descriptions' src='/v/desc.vtt' "
        "label='Audio description'>"
        "<track src='/v/default.vtt' srclang='hi' label='Hindi'>"
        "<track kind='metadata' src='/v/meta.vtt' label='Meta'>"
        "</video></article>"))
    markdown = result["markdown"]
    assert "chapters.vtt" in markdown, markdown
    assert "desc.vtt" in markdown, markdown
    # No kind is subtitles by the HTML default, not nothing.
    assert "default.vtt" in markdown, markdown
    # A metadata track is machine data, not reader content.
    assert "meta.vtt" not in markdown, markdown
    kinds = {link["kind"] for link in result["links"]}
    assert {"chapters", "descriptions", "subtitles"} <= kinds, kinds
    assert "metadata" not in kinds, kinds


# --- extraction: structured fields -------------------------------------------

def test_vehicle_book_person_fields():
    car = _shell(
        '{"@type":"Car","name":"Hill Car","brand":"Acme",'
        '"fuelType":"Petrol","vehicleTransmission":"Manual",'
        '"mileageFromOdometer":{"@type":"QuantitativeValue",'
        '"value":45000,"unitText":"km"},'
        '"vehicleEngine":{"@type":"EngineSpecification",'
        '"name":"1.2L engine"},"numberOfDoors":4,'
        '"seatingCapacity":5,"vehicleModelDate":"2022",'
        '"bodyType":"Hatchback","driveWheelConfiguration":"FWD"}')
    markdown = car["markdown"]
    for fact in ("Petrol", "Manual", "45000", "1.2L engine",
                 "Hatchback", "2022"):
        assert fact in markdown, (fact, markdown)
    assert "Doors: 4" in markdown, markdown
    assert "Seats: 5" in markdown, markdown

    book = _shell(
        '{"@type":"Book","name":"Rain Book","author":"Asha Rao",'
        '"isbn":"978123","numberOfPages":320,'
        '"illustrator":"Dev Pal","translator":"Mira Sen"}')
    markdown = book["markdown"]
    assert "Dev Pal" in markdown, markdown
    assert "Mira Sen" in markdown, markdown

    person = _shell(
        '{"@type":"Person","name":"Asha Rao",'
        '"jobTitle":"Scientist","award":"Rain Prize",'
        '"knowsLanguage":["en","hi"]}')
    markdown = person["markdown"]
    assert "Rain Prize" in markdown, markdown
    assert "en" in markdown and "hi" in markdown, markdown


def test_event_software_medical_place_fields():
    event = _shell(
        '{"@type":"Event","name":"Rain Fest",'
        '"startDate":"2026-03-01",'
        '"location":{"@type":"Place","name":"Hill Ground"},'
        '"sponsor":{"@type":"Organization","name":"Rain Co"},'
        '"funder":"Trust Fund","typicalAgeRange":"5-12"}')
    markdown = event["markdown"]
    assert "Rain Co" in markdown, markdown
    assert "Trust Fund" in markdown, markdown
    assert "5-12" in markdown, markdown

    software = _shell(
        '{"@type":"SoftwareApplication","name":"Rain App",'
        '"applicationCategory":"Weather","operatingSystem":"Android",'
        '"permissions":"Location","storageRequirements":"50 MB",'
        '"memoryRequirements":"2 GB"}')
    markdown = software["markdown"]
    assert "Location" in markdown, markdown
    assert "50 MB" in markdown, markdown
    assert "2 GB" in markdown, markdown

    medical = _shell(
        '{"@type":"MedicalCondition","name":"Monsoon Fever",'
        '"description":"Fever in monsoon",'
        '"signOrSymptom":"High fever",'
        '"typicalTest":"Blood test"}')
    markdown = medical["markdown"]
    assert "Blood test" in markdown, markdown

    place = _shell(
        '{"@type":"Museum","name":"Rain Museum",'
        '"openingHours":"Mo-Fr 09:00-17:00",'
        '"currenciesAccepted":"INR","paymentAccepted":"Cash, Card",'
        '"publicAccess":true,"smokingAllowed":false}')
    markdown = place["markdown"]
    assert "INR" in markdown, markdown
    assert "Cash, Card" in markdown, markdown
    assert "Public access: yes" in markdown, markdown
    assert "Smoking: no" in markdown, markdown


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

def test_agenda_day_diary_chat_timeline_chunks_keep_entry():
    agenda = "# Agenda\n\n" + "\n".join(
        f"{9 + i // 6:02d}:{(i % 6) * 10:02d} Session {i} about "
        "monsoon rainfall over hills and river"
        for i in range(60))
    chunks = chunk_text(agenda)
    assert len(chunks) >= 2
    for chunk in chunks:
        lines = [line for line in chunk.splitlines() if line.strip()]
        body = [line for line in lines if not line.startswith("#")]
        assert body and re.match(r"\d{2}:\d{2} ", body[0]), chunk[:300]

    trip = "# Trip\n\n" + "\n".join(
        f"Day {i}: Visit monsoon hills and river valley "
        f"town number {i} today" for i in range(1, 60))
    chunks = chunk_text(trip)
    assert len(chunks) >= 2
    for chunk in chunks:
        lines = [line for line in chunk.splitlines() if line.strip()]
        body = [line for line in lines if not line.startswith("#")]
        assert body and body[0].startswith("Day "), chunk[:300]

    diary = "# Diary\n\n" + "\n".join(
        f"2026-01-{(i % 28) + 1:02d} Dear diary monsoon "
        f"rainfall over hills entry {i} today"
        for i in range(60))
    chunks = chunk_text(diary)
    assert len(chunks) >= 2
    for chunk in chunks:
        lines = [line for line in chunk.splitlines() if line.strip()]
        body = [line for line in lines if not line.startswith("#")]
        assert body and body[0].startswith("2026-"), chunk[:300]

    chat = "# Chat\n\n" + "\n".join(
        f"[10:{i % 60:02d}] {'Asha' if i % 2 else 'Dev'}: "
        f"Message {i} about monsoon rainfall hills"
        for i in range(60))
    chunks = chunk_text(chat)
    assert len(chunks) >= 2
    for chunk in chunks:
        lines = [line for line in chunk.splitlines() if line.strip()]
        body = [line for line in lines if not line.startswith("#")]
        assert body and body[0].startswith("[10:"), chunk[:300]

    timeline = "# Timeline\n\n" + "\n".join(
        f"{1950 + i}: Monsoon rainfall event number {i} "
        "over hills and river" for i in range(60))
    chunks = chunk_text(timeline)
    assert len(chunks) >= 2
    for chunk in chunks:
        lines = [line for line in chunk.splitlines() if line.strip()]
        body = [line for line in lines if not line.startswith("#")]
        assert body and re.match(r"\d{4}: ", body[0]), chunk[:300]


# --- citation folding ----------------------------------------------------------

def test_citation_folding_new_families():
    cases = [
        ("port at mangalore city", "port at mangaluru city today"),
        ("copper from rhodesia mines", "copper from zimbabwe mines today"),
        ("walls of constantinople city",
         "walls of istanbul city today"),
        ("bank of ganga river", "bank of ganges river today"),
        ("sweet rasogolla shop", "sweet rasgulla shop today"),
        ("short message service alert", "sms alert received today"),
        ("virtual private network tunnel", "vpn tunnel setup today"),
        ("internet of things devices", "iot devices list today"),
        ("upload speed test", "up load speed test done"),
        ("toothpaste tube empty", "tooth paste tube empty now"),
        ("microwave oven timer", "micro wave oven timer set"),
    ]
    for quote, source in cases:
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert result["valid"], (quote, source, result)
        assert result["citations"][0]["match"] == "normalized", (
            quote, source)
    for quote, source in (
            ("port at mangalore city", "port at kannur city today"),
            ("virtual private network tunnel",
             "virtual private network bridge today")):
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert not result["valid"], (quote, source)
