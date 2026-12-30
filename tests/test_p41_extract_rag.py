"""P41-EXTRACT-RAG: renamed places continued (Kerala/Tamil
old names, Benares, Burma/Siam/Formosa/Swaziland), tech and
everyday acronyms, transliteration spellings and joined/
spaced compounds; form submit/multiple honesty, canvas
label and video poster in markdown, citation/DC/prev-next
metadata, structured game/trip/place/sports/menu/term/video
fields; speaker-turn/step/log chunk context; citation
folding for the new families (normalized, never exact).

Failing-first probes on base 7c43bccf: jubbulpore/quilon/
alleppey/calicut/trichur/palghat/cannanore/tuticorin/
conjeevaram/trichinopoly/benares/burma/siam/formosa/
swaziland and cpu/gpu/ssd/hdd/api/sdk/url/faq/wfh/ceo/cfo/
cto/ias/ips/ncert/hra/ctc/lpa/hdmi/diy/asap covered only
partly; koran/mohammed/mecca/ramzan/laxmi/cauvery/dosai/
sambhar/poori/parantha unmatched; backpack/download/
chatbot/checkout/feedback/supermarket/earthquake/
playground/workplace/marketplace did not meet their spaced
spellings. A form stated neither where it submits nor that
a select takes multiple choices; a canvas aria-label and a
video poster vanished from the markdown; citation DOI/
journal, DC rights and prev/next links were dropped from
metadata. VideoGame platform/players, TouristTrip
itinerary, place coordinates, SportsEvent teams, MenuItem
calories/diet, DefinedTerm set/code and VideoObject
interaction count were dropped. A transcript/step/log list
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
        ("jubbulpore station", "jabalpur station"),
        ("jabalpur station", "jubbulpore station"),
        ("quilon port", "kollam port"),
        ("alleppey houseboat", "alappuzha houseboat"),
        ("calicut beach", "kozhikode beach"),
        ("kozhikode beach", "calicut beach"),
        ("trichur pooram", "thrissur pooram"),
        ("palghat gap", "palakkad gap"),
        ("cannanore fort", "kannur fort"),
        ("tuticorin port", "thoothukudi port"),
        ("conjeevaram temple", "kanchipuram temple"),
        ("trichinopoly rock", "tiruchirappalli rock"),
        ("benares ghat", "varanasi ghat"),
        ("varanasi ghat", "benares ghat"),
        ("burma teak", "myanmar teak"),
        ("siam cats", "thailand cats"),
        ("formosa strait", "taiwan strait"),
        ("swaziland king", "eswatini king"),
    ])


# --- search: tech and everyday acronyms --------------------------------------

def test_tech_and_everyday_acronyms():
    _pairs([
        ("cpu cooler fan", "central processing unit cooler fan"),
        ("central processing unit cooler", "cpu cooler fan"),
        ("gpu card price", "graphics processing unit card price"),
        ("ssd drive speed", "solid state drive speed"),
        ("hdd storage space", "hard disk drive storage space"),
        ("api key settings", "application programming interface key settings"),
        ("application programming interface key", "api key settings"),
        ("sdk download page", "software development kit download page"),
        ("url shortener tool", "uniform resource locator shortener tool"),
        ("faq page answers", "frequently asked questions page answers"),
        ("frequently asked questions page", "faq page answers"),
        ("wfh policy rules", "work from home policy rules"),
        ("ceo salary listed", "chief executive officer salary listed"),
        ("cfo report filed", "chief financial officer report filed"),
        ("cto talk scheduled", "chief technology officer talk scheduled"),
        ("ias officer posted", "indian administrative service officer posted"),
        ("ips officer posted", "indian police service officer posted"),
        ("ncert books list",
         "national council of educational research and training books list"),
        ("hra claim form", "house rent allowance claim form"),
        ("ctc package offered", "cost to company package offered"),
        ("lpa salary offered", "lakhs per annum salary offered"),
        ("hdmi cable length",
         "high definition multimedia interface cable length"),
        ("diy kit box", "do it yourself kit box"),
        ("asap reply needed", "as soon as possible reply needed"),
    ])


# --- search: transliterations and compounds ----------------------------------

def test_transliterations_and_compounds():
    _pairs([
        ("koran verses read", "quran verses read"),
        ("quran verses read", "koran verses read"),
        ("mohammed ali boxer", "muhammad ali boxer"),
        ("mohammad ali boxer", "muhammad ali boxer"),
        ("mecca pilgrimage guide", "makkah pilgrimage guide"),
        ("medina mosque visit", "madinah mosque visit"),
        ("ramzan fasting month", "ramadan fasting month"),
        ("hajj pilgrimage guide", "haj pilgrimage guide"),
        ("laxmi puja evening", "lakshmi puja evening"),
        ("ganpati festival procession", "ganesh festival procession"),
        ("cauvery water dispute", "kaveri water dispute"),
        ("dosai batter fermented", "dosa batter fermented"),
        ("sambhar rice served", "sambar rice served"),
        ("poori plate served", "puri plate served"),
        ("parantha breakfast served", "paratha breakfast served"),
        ("backpack straps padded", "back pack straps padded"),
        ("back pack straps", "backpack straps padded"),
        ("download speed test", "down load speed test"),
        ("chatbot reply text", "chat bot reply text"),
        ("checkout counter queue", "check out counter queue"),
        ("feedback form filled", "feed back form filled"),
        ("supermarket aisle shelf", "super market aisle shelf"),
        ("earthquake drill today", "earth quake drill today"),
        ("playground swings park", "play ground swings park"),
        ("workplace safety rules", "work place safety rules"),
        ("marketplace sellers list", "market place sellers list"),
    ])


# --- extraction: form, canvas, poster honesty --------------------------------

def test_form_submit_and_multiple_honesty():
    result = _page(body=(
        f"<article><p>{BODY}</p>"
        "<form action='/subscribe' method='post'>"
        "<label>Email <input type='email' name='email' required>"
        "</label>"
        "<label>Size <select name='size' multiple>"
        "<option selected>Small</option><option>Large</option>"
        "</select></label></form></article>"))
    markdown = result["markdown"]
    assert "/subscribe" in markdown, markdown
    assert "post" in markdown.lower(), markdown
    assert "multiple" in markdown.lower(), markdown
    assert "Small" in markdown, markdown


def test_canvas_label_and_video_poster_stated():
    result = _page(body=(
        f"<article><p>{BODY}</p>"
        "<canvas aria-label='Rainfall chart 2025'>"
        "Chart fallback text here</canvas>"
        "<video src='/v/rain.mp4' poster='/v/poster.jpg'>"
        "</video></article>"))
    markdown = result["markdown"]
    assert "Rainfall chart 2025" in markdown, markdown
    assert "poster.jpg" in markdown, markdown
    assert "rain.mp4" in markdown, markdown


def test_citation_dc_and_prev_next_metadata():
    result = _page(head=(
        "<meta name='citation_title' content='Monsoon Study'>"
        "<meta name='citation_author' content='Asha Rao'>"
        "<meta name='citation_doi' content='10.1234/rain.2026'>"
        "<meta name='citation_journal_title' content='Rain Journal'>"
        "<meta name='DC.rights' content='CC BY 4.0'>"
        "<link rel='prev' href='/guides/part-1' title='Part 1'>"
        "<link rel='next' href='/guides/part-3' title='Part 3'>"))
    metadata = result["metadata"]
    assert metadata["doi"] == "10.1234/rain.2026", metadata
    assert metadata["journal"] == "Rain Journal", metadata
    assert metadata["rights"] == "CC BY 4.0", metadata
    assert metadata["prev_url"] == \
        "https://example.com/guides/part-1", metadata
    assert metadata["next_url"] == \
        "https://example.com/guides/part-3", metadata
    # Already-verified neighbours stay: co-authors, pdf, license.
    assert metadata["author"] == "Asha Rao", metadata


# --- extraction: structured fields -------------------------------------------

def test_game_trip_place_fields():
    game = _shell(
        '{"@type":"VideoGame","name":"Hill Racer",'
        '"genre":"Racing","gamePlatform":["PC","PlayStation"],'
        '"numberOfPlayers":"1-4","playMode":"MultiPlayer"}')
    markdown = game["markdown"]
    assert "PlayStation" in markdown, markdown
    assert "1-4" in markdown, markdown
    assert "MultiPlayer" in markdown, markdown

    trip = _shell(
        '{"@type":"TouristTrip","name":"Hill Circuit",'
        '"itinerary":[{"@type":"City","name":"Shimla"},'
        '{"@type":"City","name":"Manali"}],'
        '"touristType":"Family",'
        '"provider":{"@type":"Organization","name":"Travel Co"}}')
    markdown = trip["markdown"]
    assert "Shimla" in markdown and "Manali" in markdown, markdown
    assert "Family" in markdown, markdown

    place = _shell(
        '{"@type":"TouristAttraction","name":"Old Fort",'
        '"geo":{"@type":"GeoCoordinates","latitude":26.9,'
        '"longitude":75.8},"openingHours":"Mo-Su 09:00-17:00",'
        '"isAccessibleForFree":false,"touristType":"History"}')
    markdown = place["markdown"]
    assert "26.9" in markdown and "75.8" in markdown, markdown
    assert "History" in markdown, markdown
    assert "Free: no" in markdown, markdown


def test_sports_menu_term_video_fields():
    sports = _shell(
        '{"@type":"SportsEvent","name":"River Cup Final",'
        '"startDate":"2026-03-01T19:00",'
        '"homeTeam":{"@type":"SportsTeam","name":"Hill XI"},'
        '"awayTeam":{"@type":"SportsTeam","name":"Valley XI"},'
        '"location":{"@type":"Place","name":"River Stadium"}}')
    markdown = sports["markdown"]
    assert "Hill XI" in markdown, markdown
    assert "Valley XI" in markdown, markdown

    menu = _shell(
        '{"@type":"MenuItem","name":"Masala Dosa",'
        '"description":"Crisp crepe with potato filling",'
        '"offers":{"@type":"Offer","price":"149",'
        '"priceCurrency":"INR"},'
        '"nutrition":{"@type":"NutritionInformation",'
        '"calories":"450 kcal"},'
        '"suitableForDiet":"https://schema.org/VegetarianDiet"}')
    markdown = menu["markdown"]
    assert "450" in markdown, markdown
    assert "Vegetarian" in markdown, markdown

    term = _shell(
        '{"@type":"DefinedTerm","name":"Monsoon",'
        '"description":"Seasonal wind reversal bringing rain",'
        '"termCode":"MON","inDefinedTermSet":"Weather Glossary"}')
    markdown = term["markdown"]
    assert "MON" in markdown, markdown
    assert "Weather Glossary" in markdown, markdown

    video = _shell(
        '{"@type":"VideoObject","name":"Monsoon Film",'
        '"duration":"PT12M30S","uploadDate":"2026-01-02",'
        '"interactionCount":"12345",'
        '"contentUrl":"https://example.com/v.mp4"}')
    markdown = video["markdown"]
    assert "12345" in markdown, markdown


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

def test_transcript_step_log_chunks_keep_entry():
    chat = "# Chat\n\n" + "\n".join(
        f"{'Asha' if i % 2 else 'Dev'}: Message {i} about "
        "monsoon rainfall over the hills and river."
        for i in range(60))
    chunks = chunk_text(chat)
    assert len(chunks) >= 2
    for chunk in chunks:
        assert "# Chat" in chunk, chunk[:200]
        lines = [line for line in chunk.splitlines() if line.strip()]
        body = [line for line in lines if not line.startswith("#")]
        assert body and re.match(r"(Asha|Dev): ", body[0]), chunk[:300]

    steps = "# Recipe\n\n" + "\n".join(
        f"Step {i}: Stir the monsoon soup gently and season "
        "with salt and pepper." for i in range(1, 60))
    chunks = chunk_text(steps)
    assert len(chunks) >= 2
    for chunk in chunks:
        lines = [line for line in chunk.splitlines() if line.strip()]
        body = [line for line in lines if not line.startswith("#")]
        assert body and body[0].startswith("Step "), chunk[:300]

    log = "# Log\n\n" + "\n".join(
        f"2026-01-{(i % 28) + 1:02d}T10:{i % 60:02d}:00 INFO "
        f"rainfall worker processed monsoon batch {i} ok"
        for i in range(60))
    chunks = chunk_text(log)
    assert len(chunks) >= 2
    for chunk in chunks:
        lines = [line for line in chunk.splitlines() if line.strip()]
        body = [line for line in lines if not line.startswith("#")]
        assert body and body[0].startswith("2026-"), chunk[:300]


# --- citation folding ----------------------------------------------------------

def test_citation_folding_new_families():
    cases = [
        ("beach at calicut city", "beach at kozhikode city today"),
        ("ghat at benares city", "ghat at varanasi city today"),
        ("teak from burma forests", "teak from myanmar forests today"),
        ("central processing unit cooler",
         "cpu cooler fan today"),
        ("frequently asked questions page", "faq page answers today"),
        ("work from home policy", "wfh policy rules today"),
        ("house rent allowance claim", "hra claim form today"),
        ("verses from koran read", "verses from quran read today"),
        ("fasting in ramzan month", "fasting in ramadan month today"),
        ("water of cauvery river", "water of kaveri river today"),
        ("backpack straps padded", "back pack straps padded well"),
        ("download speed test", "down load speed test done"),
        ("checkout counter queue", "check out counter queue long"),
    ]
    for quote, source in cases:
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert result["valid"], (quote, source, result)
        assert result["citations"][0]["match"] == "normalized", (
            quote, source)
    for quote, source in (
            ("beach at calicut city", "beach at kannur city today"),
            ("central processing unit cooler",
             "central processing unit heater today")):
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert not result["valid"], (quote, source)
