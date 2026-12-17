"""P45-EXTRACT-RAG: renamed places continued (old Indian
spellings Surrat/Dvaraka/Beekaneer/Oodypore/Jessulmer/
Umritsar/Loodianah/Umballa/Paniput/Mirut/Allygurh/
Goruckpore/Jhansee/Indoore/Bhopaul/Rutlam/Boorhanpoor/
Reewah/Gya/Bhaugulpore/Durbhunga/Pooree/Sumbulpore/
Dibrooghur/Madura/Velore/Sikandarabad/Nelloor/Goontoor/
Kurnul/Cottayam/Dhulia/Bhir, Cabool/Candahar, Athina/
Milano/Napoli/Venezia/Firenze/Torino/Genova/Lisboa/
Sevilla/Cordova/Wien/Geneve/Bruxelles/Antwerpen/Brugge/
Helsingfors/Christiania/Moskva/Pressburg/Bucuresti/
Beograd/Agram/Laibach/Titograd/Leopoldville/Tananarive/
Habana/Chuquisaca), food transliterations, Indian
everyday acronyms (IRDAI/TRAI/NPCI/GSTN/CBDT/CBIC/CAG/
NITI/BARC/CTET/KVS/NVS/NIOS/IGNOU/NSDL/CDSL/HUDCO/IRFC/
NTPC/IOCL/HPCL/BPCL/NALCO/MTNL/BSNL/PGIMER/NIMHANS/ICMR/
IISER/IISC/CIBIL/PMKISAN/PMJJBY/PMSBY/PMUY/PMFBY/NRLM/
JJM/DMRC/MMRDA/CIDCO/MHADA/DDA/RERA/PFRDA/IBBI/NCLT/NHB/
RVNL) and joined/spaced compounds; details collapsed/
expanded honesty, table summary, image longdesc stated
as a link, FAQ suggested answers labelled suggested,
structured recipe cooking-method/serving-size, product
plain weight/seller/offer-count, review item/plain notes,
how-to yield/perform-time and movie trailer fields;
level/round/stage/phase/sprint/milestone/requirement/
feature/entry/record/session/semester/term/match/inning/
over/lap/floor/room/platform/track/lane/dose/ingredient/
instruction/note/warning/comment/post/message/goal/
priority/group/team/grade/division and DD.MM.YYYY /
YYYY/MM/DD / Mon DD YYYY bank-statement chunk context;
citation folding for the new families (normalized,
never exact).

Failing-first probes on base 3a724e71: every place/food/
acronym/compound pair below scored with the variant term
unmatched (coverage 0.67). A closed <details> read as
plain visible text and an open one was indistinguishable;
a table summary attribute and an image longdesc were
dropped; a FAQ suggested answer beside an accepted one
read as equally accepted; a Recipe dropped cookingMethod
and nutrition servingSize, a Product a plain-string
weight, its seller and an AggregateOffer's offerCount, a
Review its itemReviewed beside its own name and plain-
string positive/negative notes, a HowTo its yield and
performTime, a Movie its trailer. Level/match/inning and
DD.MM.YYYY bank lists split mid-entry.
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
        ("surat textile town", "surrat textile town"),
        ("dwarka temple town", "dvaraka temple town"),
        ("bikaner fort town", "beekaneer fort town"),
        ("udaipur lake town", "oodypore lake town"),
        ("jaisalmer fort town", "jessulmer fort town"),
        ("amritsar temple town", "umritsar temple town"),
        ("ludhiana textile town", "loodianah textile town"),
        ("ambala cantonment town", "umballa cantonment town"),
        ("panipat battle town", "paniput battle town"),
        ("meerut cantonment town", "mirut cantonment town"),
        ("aligarh university town", "allygurh university town"),
        ("gorakhpur railway town", "goruckpore railway town"),
        ("jhansi fort town", "jhansee fort town"),
        ("indore market town", "indoore market town"),
        ("bhopal lake town", "bhopaul lake town"),
        ("ratlam railway town", "rutlam railway town"),
        ("burhanpur fort town", "boorhanpoor fort town"),
        ("rewa palace town", "reewah palace town"),
        ("gaya temple town", "gya temple town"),
        ("bhagalpur silk town", "bhaugulpore silk town"),
        ("darbhanga palace town", "durbhunga palace town"),
        ("puri temple town", "pooree temple town"),
        ("sambalpur river town", "sumbulpore river town"),
        ("dibrugarh tea town", "dibrooghur tea town"),
        ("madurai temple town", "madura temple town"),
        ("vellore fort town", "velore fort town"),
        ("secunderabad railway town",
         "sikandarabad railway town"),
        ("nellore market town", "nelloor market town"),
        ("guntur chilli town", "goontoor chilli town"),
        ("kurnool fort town", "kurnul fort town"),
        ("kottayam rubber town", "cottayam rubber town"),
        ("dhule market town", "dhulia market town"),
        ("beed market town", "bhir market town"),
        ("kabul river city", "cabool river city"),
        ("kandahar market city", "candahar market city"),
        ("athens old city", "athina old city"),
        ("milan cathedral city", "milano cathedral city"),
        ("naples port city", "napoli port city"),
        ("venice canal city", "venezia canal city"),
        ("florence river city", "firenze river city"),
        ("turin river city", "torino river city"),
        ("genoa port city", "genova port city"),
        ("lisbon port city", "lisboa port city"),
        ("seville river city", "sevilla river city"),
        ("cordoba river city", "cordova river city"),
        ("vienna river city", "wien river city"),
        ("geneva lake city", "geneve lake city"),
        ("brussels old city", "bruxelles old city"),
        ("antwerp port city", "antwerpen port city"),
        ("bruges canal town", "brugge canal town"),
        ("helsinki port city", "helsingfors port city"),
        ("oslo fjord city", "christiania fjord city"),
        ("moscow river city", "moskva river city"),
        ("bratislava river city", "pressburg river city"),
        ("bucharest old city", "bucuresti old city"),
        ("belgrade river city", "beograd river city"),
        ("zagreb old town", "agram old town"),
        ("ljubljana castle town", "laibach castle town"),
        ("podgorica river town", "titograd river town"),
        ("kinshasa river city", "leopoldville river city"),
        ("antananarivo hill city", "tananarive hill city"),
        ("havana port city", "habana port city"),
        ("sucre old town", "chuquisaca old town"),
    ])


# --- search: food transliterations and compounds -----------------------------

def test_food_transliterations_and_compounds():
    _pairs([
        ("biryani plate raita", "biriani plate raita"),
        ("korma bowl curry", "qorma bowl curry"),
        ("nihari bowl curry", "nehari bowl curry"),
        ("shami kebab plate", "shaami kebab plate"),
        ("galouti kebab plate", "galawati kebab plate"),
        ("keema plate curry", "qeema plate curry"),
        ("murgh curry bowl", "murg curry bowl"),
        ("kadai paneer bowl", "karahi paneer bowl"),
        ("bhuna curry bowl", "bhoona curry bowl"),
        ("tadka dal bowl", "tarka dal bowl"),
        ("jeera rice plate", "zeera rice plate"),
        ("ajwain seeds packet", "ajowan seeds packet"),
        ("kalonji seeds packet", "kalaunji seeds packet"),
        ("thoran plate coconut", "thoren plate coconut"),
        ("erissery bowl coconut", "erisheri bowl coconut"),
        ("kootu bowl dal", "koottu bowl dal"),
        ("idiyappam plate curry", "idiappam plate curry"),
        ("punugulu plate chutney", "punukulu plate chutney"),
        ("sandesh sweet box", "shondesh sweet box"),
        ("mishti doi cup", "misti doi cup"),
        ("peda sweet box", "pedha sweet box"),
        ("motichoor laddu box", "motichur laddu box"),
        ("gajak sweet packet", "gajjak sweet packet"),
        ("phulka plate curry", "fulka plate curry"),
        ("samosa plate chutney", "samoosa plate chutney"),
        ("vada plate sambar", "vadai plate sambar"),
        ("imarti sweet box", "imarati sweet box"),
        ("chutney bowl coconut", "chatni bowl coconut"),
        ("raita bowl curd", "rayta bowl curd"),
        ("papad plate meal", "papadum plate meal"),
        ("papad plate meal", "pappadam plate meal"),
        ("achar jar mango", "achaar jar mango"),
        ("murabba jar amla", "murraba jar amla"),
        ("hairdryer salon shelf", "hair dryer salon shelf"),
        ("handsanitizer bottle bag",
         "hand sanitizer bottle bag"),
        ("facemask packet shop", "face mask packet shop"),
        ("safetypin box sewing", "safety pin box sewing"),
        ("hairpin box dressing", "hair pin box dressing"),
        ("nailcutter kit grooming", "nail cutter kit grooming"),
        ("nailpolish bottle shade", "nail polish bottle shade"),
        ("lipbalm tube pocket", "lip balm tube pocket"),
        ("facecream jar winter", "face cream jar winter"),
        ("bodylotion bottle winter", "body lotion bottle winter"),
        ("hairoil bottle coconut", "hair oil bottle coconut"),
        ("coconutoil bottle kitchen",
         "coconut oil bottle kitchen"),
        ("mustardoil bottle kitchen",
         "mustard oil bottle kitchen"),
        ("babypowder tin shelf", "baby powder tin shelf"),
        ("bakingpowder tin kitchen",
         "baking powder tin kitchen"),
        ("bakingsoda packet kitchen",
         "baking soda packet kitchen"),
        ("rocksalt packet kitchen", "rock salt packet kitchen"),
        ("brownsugar packet kitchen",
         "brown sugar packet kitchen"),
        ("gasstove burner kitchen", "gas stove burner kitchen"),
        ("gascylinder refill booking",
         "gas cylinder refill booking"),
        ("mixergrinder jar kitchen",
         "mixer grinder jar kitchen"),
        ("airfryer basket kitchen", "air fryer basket kitchen"),
        ("ricecooker pot kitchen", "rice cooker pot kitchen"),
        ("waterheater tank bathroom",
         "water heater tank bathroom"),
        ("aircooler tank summer", "air cooler tank summer"),
        ("workbook pages school", "work book pages school"),
        ("handbook pages guide", "hand book pages guide"),
        ("guidebook pages travel", "guide book pages travel"),
        ("cookbook pages recipes", "cook book pages recipes"),
        ("passbook pages bank", "pass book pages bank"),
        ("chequebook leaves bank", "cheque book leaves bank"),
        ("logbook pages entries", "log book pages entries"),
        ("yearbook pages school", "year book pages school"),
        ("scrapbook pages photos", "scrap book pages photos"),
        ("photoalbum pages family", "photo album pages family"),
        ("trainticket booking counter",
         "train ticket booking counter"),
        ("busticket booking counter",
         "bus ticket booking counter"),
        ("buspass monthly counter", "bus pass monthly counter"),
        ("gatepass entry office", "gate pass entry office"),
        ("metrocard recharge counter",
         "metro card recharge counter"),
        ("smartcard reader office", "smart card reader office"),
        ("pancard application form", "pan card application form"),
        ("aadhaarcard copy office",
         "aadhaar card copy office"),
        ("birthcertificate copy office",
         "birth certificate copy office"),
        ("masaladosa plate chutney",
         "masala dosa plate chutney"),
        ("butterchicken bowl naan",
         "butter chicken bowl naan"),
        ("chickencurry bowl rice",
         "chicken curry bowl rice"),
        ("fishcurry bowl rice", "fish curry bowl rice"),
        ("dalfry bowl rice", "dal fry bowl rice"),
        ("palakpaneer bowl roti", "palak paneer bowl roti"),
    ])


# --- search: Indian everyday acronyms ----------------------------------------

def test_indian_everyday_acronyms():
    _pairs([
        ("irdai circular insurance",
         "insurance regulatory and development authority "
         "of india circular insurance"),
        ("trai circular telecom",
         "telecom regulatory authority of india "
         "circular telecom"),
        ("npci circular payments",
         "national payments corporation of india "
         "circular payments"),
        ("gstn portal return",
         "goods and services tax network portal return"),
        ("cbdt circular tax",
         "central board of direct taxes circular tax"),
        ("cbic circular customs",
         "central board of indirect taxes and customs "
         "circular customs"),
        ("cag report audit",
         "comptroller and auditor general of india "
         "report audit"),
        ("niti report policy",
         "national institution for transforming india "
         "report policy"),
        ("barc laboratory research",
         "bhabha atomic research centre laboratory research"),
        ("ctet exam form",
         "central teacher eligibility test exam form"),
        ("kvs school admission",
         "kendriya vidyalaya sangathan school admission"),
        ("nvs school admission",
         "navodaya vidyalaya samiti school admission"),
        ("nios exam form",
         "national institute of open schooling exam form"),
        ("ignou admission form",
         "indira gandhi national open university "
         "admission form"),
        ("nsdl account demat",
         "national securities depository limited "
         "account demat"),
        ("cdsl account demat",
         "central depository services limited account demat"),
        ("hudco loan housing",
         "housing and urban development corporation "
         "loan housing"),
        ("irfc bond railway",
         "indian railway finance corporation bond railway"),
        ("ntpc plant power",
         "national thermal power corporation plant power"),
        ("iocl plant fuel",
         "indian oil corporation limited plant fuel"),
        ("hpcl plant fuel",
         "hindustan petroleum corporation limited plant fuel"),
        ("bpcl plant fuel",
         "bharat petroleum corporation limited plant fuel"),
        ("nalco plant aluminium",
         "national aluminium company limited plant aluminium"),
        ("mtnl connection telephone",
         "mahanagar telephone nigam limited "
         "connection telephone"),
        ("bsnl connection telephone",
         "bharat sanchar nigam limited connection telephone"),
        ("pgimer hospital ward",
         "postgraduate institute of medical education "
         "and research hospital ward"),
        ("nimhans hospital ward",
         "national institute of mental health and "
         "neuro sciences hospital ward"),
        ("icmr report research",
         "indian council of medical research report research"),
        ("iiser campus research",
         "indian institute of science education and "
         "research campus research"),
        ("iisc campus research",
         "indian institute of science campus research"),
        ("cibil report score",
         "credit information bureau india limited "
         "report score"),
        ("pmkisan instalment farmer",
         "pradhan mantri kisan samman nidhi "
         "instalment farmer"),
        ("pmjjby policy insurance",
         "pradhan mantri jeevan jyoti bima yojana "
         "policy insurance"),
        ("pmsby policy insurance",
         "pradhan mantri suraksha bima yojana "
         "policy insurance"),
        ("pmuy connection gas",
         "pradhan mantri ujjwala yojana connection gas"),
        ("pmfby claim crop",
         "pradhan mantri fasal bima yojana claim crop"),
        ("nrlm mission rural",
         "national rural livelihoods mission rural"),
        ("jjm mission water", "jal jeevan mission water"),
        ("dmrc metro train",
         "delhi metro rail corporation metro train"),
        ("mmrda project mumbai",
         "mumbai metropolitan region development authority "
         "project mumbai"),
        ("cidco project city",
         "city and industrial development corporation "
         "project city"),
        ("mhada lottery housing",
         "maharashtra housing and area development "
         "authority lottery housing"),
        ("dda flat housing",
         "delhi development authority flat housing"),
        ("rera registration project",
         "real estate regulatory authority "
         "registration project"),
        ("pfrda circular pension",
         "pension fund regulatory and development "
         "authority circular pension"),
        ("ibbi circular insolvency",
         "insolvency and bankruptcy board of india "
         "circular insolvency"),
        ("nclt order company",
         "national company law tribunal order company"),
        ("nhb circular housing",
         "national housing bank circular housing"),
        ("rvnl project railway",
         "rail vikas nigam limited project railway"),
    ])


# --- extraction: details / table summary / longdesc ---------------------------

def test_details_collapsed_expanded_stated():
    result = _page(body=(
        f"<article><p>{BODY}</p>"
        "<details><summary>Rain details</summary>"
        "<p>Collapsed rain text here</p></details>"
        "<details open><summary>Open details</summary>"
        "<p>Expanded rain text here</p></details>"
        "<details><p>Summaryless rain text here</p></details>"
        "</article>"))
    markdown = result["markdown"]
    # Published content stays, but a collapsed section is
    # not plain visible text and an open one says so.
    assert "Rain details (collapsed)" in markdown, markdown
    assert "Collapsed rain text here" in markdown, markdown
    assert "Open details (expanded)" in markdown, markdown
    assert "Expanded rain text here" in markdown, markdown
    assert "Details (collapsed)" in markdown, markdown
    assert "Summaryless rain text here" in markdown, markdown


def test_table_summary_and_image_longdesc():
    result = _page(body=(
        f"<article><p>{BODY}</p>"
        "<table summary='Rainfall by city in millimetres'>"
        "<caption>Rain totals</caption>"
        "<tr><th>City</th><th>Rain</th></tr>"
        "<tr><td>Pune</td><td>10</td></tr></table>"
        "<img src='/chart.png' alt='Rain chart' "
        "longdesc='/chart-desc.html'>"
        "<img src='/bad.png' alt='Bad chart' "
        "longdesc='javascript:alert(1)'>"
        "</article>"))
    markdown = result["markdown"]
    table = result["tables"][0]
    assert table["summary"] == \
        "Rainfall by city in millimetres", table
    assert "Rainfall by city in millimetres" in markdown, markdown
    assert "Rain totals" in markdown, markdown
    # A long description is a stated link, never fetched;
    # a script address is not a link to hand out.
    assert "https://example.com/chart-desc.html" in markdown, \
        markdown
    assert "javascript:" not in markdown, markdown
    images = {image["url"]: image for image in result["images"]}
    assert images["https://example.com/chart.png"][
        "longdesc_url"] == \
        "https://example.com/chart-desc.html", images
    assert images["https://example.com/bad.png"][
        "longdesc_url"] == "", images


def test_faq_suggested_answer_labelled():
    result = _shell(
        '{"@type":"FAQPage","mainEntity":[{'
        '"@type":"Question","name":"When does rain come?",'
        '"acceptedAnswer":{"@type":"Answer","text":"In June"},'
        '"suggestedAnswer":{"@type":"Answer",'
        '"text":"Maybe July"}}]}')
    markdown = result["markdown"]
    assert "In June" in markdown, markdown
    # A suggested answer is not the accepted one; it read
    # as equally accepted before.
    assert "Suggested answer: Maybe July" in markdown, markdown


# --- extraction: structured fields -------------------------------------------

def test_recipe_howto_movie_fields():
    recipe = _shell(
        '{"@type":"Recipe","name":"Rain Khichdi",'
        '"recipeIngredient":["rice","dal"],'
        '"recipeInstructions":["Cook together"],'
        '"cookingMethod":"Pressure cooking",'
        '"nutrition":{"@type":"NutritionInformation",'
        '"calories":"300 kcal","servingSize":"1 bowl"}}')
    markdown = recipe["markdown"]
    for fact in ("Pressure cooking", "1 bowl"):
        assert fact in markdown, (fact, markdown)

    howto = _shell(
        '{"@type":"HowTo","name":"Make Khichdi",'
        '"prepTime":"PT5M","performTime":"PT20M",'
        '"yield":"4 servings",'
        '"step":[{"@type":"HowToStep","text":"Cook rice"}]}')
    markdown = howto["markdown"]
    for fact in ("20 min", "4 servings"):
        assert fact in markdown, (fact, markdown)

    movie = _shell(
        '{"@type":"Movie","name":"Rain Film",'
        '"director":"Asha Rao","genre":"Drama",'
        '"trailer":{"@type":"VideoObject",'
        '"contentUrl":"https://example.com/trailer.mp4"}}')
    markdown = movie["markdown"]
    # The trailer address states as a link, never fetched.
    assert "https://example.com/trailer.mp4" in markdown, markdown


def test_product_and_review_fields():
    product = _shell(
        '{"@type":"Product","name":"Rain Coat",'
        '"brand":"RainBrand","weight":"500 g",'
        '"offers":{"@type":"AggregateOffer",'
        '"lowPrice":"799","highPrice":"1299",'
        '"priceCurrency":"INR","offerCount":"5",'
        '"seller":"Rain Shop"}}')
    markdown = product["markdown"]
    for fact in ("500 g", "Rain Shop", "5 offers"):
        assert fact in markdown, (fact, markdown)

    review = _shell(
        '{"@type":"Review","name":"Monsoon Review",'
        '"itemReviewed":{"@type":"Product",'
        '"name":"Rain Coat"},"author":"Asha Rao",'
        '"reviewBody":"Kept me dry in heavy rain",'
        '"positiveNotes":"Light and dry",'
        '"negativeNotes":"Zip is stiff"}')
    markdown = review["markdown"]
    for fact in ("Rain Coat", "Light and dry", "Zip is stiff"):
        assert fact in markdown, (fact, markdown)


def test_js_shell_and_private_shells_stay_refused():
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
    labels = [
        "Level", "Round", "Stage", "Phase", "Sprint",
        "Milestone", "Requirement", "Feature", "Entry",
        "Record", "Session", "Semester", "Term", "Match",
        "Inning", "Over", "Lap", "Floor", "Room",
        "Platform", "Track", "Lane", "Dose", "Ingredient",
        "Instruction", "Note", "Warning", "Comment",
        "Post", "Message", "Goal", "Priority", "Group",
        "Team", "Grade", "Division",
    ]
    for label in labels:
        _entry_chunks(
            "List",
            [f"{label} {i}: {words} entry number {i}"
             for i in range(1, 60)],
            rf"{label} \d+: ")
    _entry_chunks(
        "Statement",
        [f"01.01.2026 UPI payment {words} "
         f"amount {100 + i} balance {5000 + i}"
         for i in range(60)], r"01\.01\.2026 ")
    _entry_chunks(
        "Statement",
        [f"2026/01/01 UPI payment {words} "
         f"amount {100 + i} balance {5000 + i}"
         for i in range(60)], r"2026/01/01 ")
    _entry_chunks(
        "Statement",
        [f"Jan 01 2026 UPI payment {words} "
         f"amount {100 + i} balance {5000 + i}"
         for i in range(60)], r"Jan 01 2026 ")


# --- citation folding ----------------------------------------------------------

def test_citation_folding_new_families():
    cases = [
        ("town at surrat textile", "town at surat textile today"),
        ("town at dvaraka temple", "town at dwarka temple today"),
        ("town at oodypore lake", "town at udaipur lake today"),
        ("town at umritsar temple",
         "town at amritsar temple today"),
        ("town at madura temple", "town at madurai temple today"),
        ("city of cabool river", "city of kabul river today"),
        ("city of venezia canal", "city of venice canal today"),
        ("city of wien river", "city of vienna river today"),
        ("city of christiania fjord", "city of oslo fjord today"),
        ("city of moskva river", "city of moscow river today"),
        ("city of leopoldville river",
         "city of kinshasa river today"),
        ("plate of biriani raita", "plate of biryani raita today"),
        ("bowl of qorma curry", "bowl of korma curry today"),
        ("plate of shaami kebab", "plate of shami kebab today"),
        ("bowl of tarka dal", "bowl of tadka dal today"),
        ("plate of zeera rice", "plate of jeera rice today"),
        ("box of shondesh sweet", "box of sandesh sweet today"),
        ("plate of samoosa chutney",
         "plate of samosa chutney today"),
        ("insurance regulatory and development authority",
         "irdai circular insurance today"),
        ("telecom regulatory authority of india",
         "trai circular telecom today"),
        ("goods and services tax network portal",
         "gstn portal return today"),
        ("central board of direct taxes",
         "cbdt circular tax today"),
        ("comptroller and auditor general of india",
         "cag report audit today"),
        ("bhabha atomic research centre",
         "barc laboratory research today"),
        ("indira gandhi national open university",
         "ignou admission form today"),
        ("national thermal power corporation",
         "ntpc plant power today"),
        ("indian institute of science education and research",
         "iiser campus research today"),
        ("pradhan mantri kisan samman nidhi",
         "pmkisan instalment farmer today"),
        ("delhi metro rail corporation",
         "dmrc metro train today"),
        ("hairdryer salon shelf", "hair dryer salon shelf today"),
        ("handsanitizer bottle bag",
         "hand sanitizer bottle bag today"),
        ("gascylinder refill booking",
         "gas cylinder refill booking today"),
        ("chequebook leaves bank", "cheque book leaves bank today"),
        ("trainticket booking counter",
         "train ticket booking counter today"),
        ("masaladosa plate chutney",
         "masala dosa plate chutney today"),
        ("butterchicken bowl naan",
         "butter chicken bowl naan today"),
    ]
    for quote, source in cases:
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert result["valid"], (quote, source, result)
        assert result["citations"][0]["match"] == "normalized", (
            quote, source)
    for quote, source in (
            ("town at surrat textile",
             "town at kannur textile today"),
            ("goods and services tax network portal",
             "goods and services tax portal today")):
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert not result["valid"], (quote, source)
