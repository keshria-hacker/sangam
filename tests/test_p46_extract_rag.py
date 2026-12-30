"""P46-EXTRACT-RAG: renamed places continued (Roma/Oporto/
Saragossa/Majorca/Eivissa/Nizza/Berne/Lucerne/Munchen/Koln/
Nurnberg/Hannover/Kobenhavn/Goteborg/Trondhjem/Tammerfors/
Kovno/Memel/Posen/Stettin/Brunn/Klausenburg/Jassy/Uskub/
Salonika/Trebizond/Adalia/Brussa/Iconium/Dnipropetrovsk/
Elisabethville/Stanleyville/Gaberones/Singapura/Soerabaja/
Bandoeng/Djokjakarta/Hankow/Dairen/Tsingtao/Swatow/Chefoo/
Hanseong/Pusan/Inchon/Taegu/Kwangju/Taejon/Mogadiscio and
old Indian spellings Jodhpore/Puttiala/Bhatinda/Hushiarpur/
Rohtuck/Kurnal/Mooradabad/Seharunpore/Furruckabad/Seetapore/
Oonao/Joanpore/Mozuffarpore/Haora/Moorshedabad/Julpigoree/
Dorjiling/Kurrugpore/Brahmapur/Bolangir/Jajapore/Nagpore/
Umravati/Kolhapore/Sattara/Julgaon/Rutnagherry/Chittledroog/
Raichore/Carwar/Anantapoor/Nawanagar), food transliterations,
Indian everyday acronyms (CPCB/NGT/IMD/HAL/NPCIL/CSIR/ICAR/
IARI/NDRI/GSI/NRSC/VSSC/JIPMER/CCRAS/IIIT/NIFT/EXIM/IREDA/
NHPC/DFCCIL/DGCA/IWAI/CDAC/STPI/MEITY/APEDA/MPEDA/DGFT/
FICCI/CII/NCLAT/SFIO/ICAI/ICSI/NHRC/NCW/CIC/CVC/CBI/NIA/
NSG/CRPF/BSF/CISF/ITBP/NDRF/NDMA/PMGSY/PMJDY/NPTEL/
INFLIBNET/IPPB/IRCON/KRCL/BMRC/CMRL/KMRL/MRPL/NMDC/ITDC/
CBFC/FTII/BCCI/AIFF/NALSA/ICFRE/DAE/ANRF/TIFR/PRL/CDRI/
CFTRI/NGRI/NIOT/INCOIS/SPCB/CGWB/GRSE/IREL/UCIL/ECIL/
ICSSR/IVRI/CMFRI/LPSC/AIIA) and joined/spaced compounds;
structured recipe/movie/TV/book/course/event/product/
software/dataset/video/audio/music/game/service/organisation/
person/review/claim fields, FAQ/QA answer provenance,
ItemList position/order honesty, HowTo section/tip/direction/
supply-cost honesty, open-dialog and download-link honesty,
DC/scholarly metadata identity; labelled-entry and
bank-statement chunk context; citation folding for the new
families (normalized, never exact).

Failing-first probes on base 4d7f0444: every place/food/
acronym/compound pair below scored with the variant term
unmatched (coverage 0.67 or 0.5). A Recipe dropped its
cholesterol/saturated/trans/unsaturated fat and video, a
Movie its music/producer/editor/cinematographer/screenwriter/
subtitles/award, a Book its award/rating/price, a Course its
educational credential and rating, an Event its duration/
work performed/sub-event, a Product its audience/consumable/
energy scale, software its author/publisher/install/processor/
countries/language/free access, a Dataset its variable units,
a VideoObject most of its credits, audio/music/game/service/
organisation/person/review/claim fields likewise. FAQ/QA
answers stated no author/date/upvotes, an ItemList renumbered
published positions and dropped its order, a HowTo section
name and supply cost dropped and a tip/direction numbered as
steps, an open dialog read as plain text, a download link's
filename/language/type dropped from markdown, and DC/
scholarly metadata (PMID/PMCID/audience/provenance/spatial/
temporal/bibliographic/alternative/abstract/is-part-of,
PRISM eISSN/subtitle/issue-name, EPrints identity, article
expiration) dropped. Problem/test/bug/story/quiz/exam/paper
and the other labelled lists below, and YYYY.MM.DD /
DD-MM-YYYY / weekday / ordinal bank lines, split mid-entry.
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
    places = [
        ("rome", "roma"), ("porto", "oporto"),
        ("zaragoza", "saragossa"), ("mallorca", "majorca"),
        ("menorca", "minorca"), ("ibiza", "eivissa"),
        ("nice", "nizza"), ("bern", "berne"),
        ("luzern", "lucerne"), ("munich", "munchen"),
        ("cologne", "koln"), ("nuremberg", "nurnberg"),
        ("hanover", "hannover"), ("brunswick", "braunschweig"),
        ("copenhagen", "kobenhavn"),
        ("gothenburg", "goteborg"),
        ("trondheim", "trondhjem"), ("tampere", "tammerfors"),
        ("kaunas", "kovno"), ("klaipeda", "memel"),
        ("poznan", "posen"), ("szczecin", "stettin"),
        ("brno", "brunn"), ("cluj", "klausenburg"),
        ("timisoara", "temesvar"), ("iasi", "jassy"),
        ("skopje", "uskub"), ("plovdiv", "philippopolis"),
        ("thessaloniki", "salonika"), ("trabzon", "trebizond"),
        ("antalya", "adalia"), ("bursa", "brussa"),
        ("konya", "iconium"), ("dnipro", "dnipropetrovsk"),
        ("lubumbashi", "elisabethville"),
        ("kisangani", "stanleyville"), ("gaborone", "gaberones"),
        ("singapore", "singapura"), ("surabaya", "soerabaja"),
        ("bandung", "bandoeng"), ("semarang", "samarang"),
        ("yogyakarta", "djokjakarta"), ("wuhan", "hankow"),
        ("dalian", "dairen"), ("qingdao", "tsingtao"),
        ("shantou", "swatow"), ("yantai", "chefoo"),
        ("seoul", "hanseong"), ("busan", "pusan"),
        ("incheon", "inchon"), ("daegu", "taegu"),
        ("gwangju", "kwangju"), ("daejeon", "taejon"),
        ("jodhpur", "jodhpore"), ("patiala", "puttiala"),
        ("bathinda", "bhatinda"), ("hoshiarpur", "hushiarpur"),
        ("rohtak", "rohtuck"), ("karnal", "kurnal"),
        ("moradabad", "mooradabad"),
        ("saharanpur", "seharunpore"),
        ("farrukhabad", "furruckabad"), ("sitapur", "seetapore"),
        ("unnao", "oonao"), ("jaunpur", "joanpore"),
        ("muzaffarpur", "mozuffarpore"), ("howrah", "haora"),
        ("murshidabad", "moorshedabad"),
        ("jalpaiguri", "julpigoree"), ("darjeeling", "dorjiling"),
        ("kharagpur", "kurrugpore"), ("berhampur", "brahmapur"),
        ("balangir", "bolangir"), ("jajpur", "jajapore"),
        ("nagpur", "nagpore"), ("amravati", "umravati"),
        ("kolhapur", "kolhapore"), ("satara", "sattara"),
        ("jalgaon", "julgaon"), ("ratnagiri", "rutnagherry"),
        ("chitradurga", "chittledroog"), ("raichur", "raichore"),
        ("karwar", "carwar"), ("anantapur", "anantapoor"),
        ("jamnagar", "nawanagar"), ("mogadishu", "mogadiscio"),
    ]
    _pairs([(f"{modern} river town", f"{old} river town")
            for modern, old in places])


# --- search: food transliterations and compounds -----------------------------

def test_food_transliterations():
    foods = [
        ("sooji", "suji"), ("moong", "mung"), ("chana", "channa"),
        ("rajma", "rajmah"), ("tandoori", "tanduri"),
        ("zhunka", "jhunka"), ("chhena", "chenna"),
        ("hummus", "hummous"), ("tahini", "tahina"),
        ("schezwan", "szechwan"), ("khakra", "khakhra"),
        ("muthia", "muthiya"), ("undhiyu", "undhiyo"),
        ("kahwa", "qahwa"), ("sheermal", "shirmal"),
        ("vindaloo", "vindalu"), ("xacuti", "shakuti"),
        ("bebinca", "bibik"), ("khichdi", "khichuri"),
        ("seekh", "sheekh"), ("shami", "shammi"),
        ("firni", "phirni"), ("boondi", "bundi"),
        ("chivda", "chiwda"), ("gathiya", "gathia"),
        ("bhujia", "bhujiya"), ("namkeen", "namkin"),
        ("thalipeeth", "thalipith"), ("sarson", "sarso"),
        ("bajra", "bajri"), ("jowar", "jowari"),
        ("sattu", "satoo"), ("makhana", "makana"),
        ("thekua", "thekuwa"), ("balushahi", "balushai"),
    ]
    _pairs([(f"{modern} plate bowl", f"{old} plate bowl")
            for modern, old in foods])


def test_joined_spaced_compounds():
    compounds = [
        "school|bus", "pencil|box", "geometry|box",
        "sketch|book", "drawing|book", "question|paper",
        "answer|key", "answer|sheet", "report|card",
        "time|table", "key|chain", "shoulder|bag",
        "sling|bag", "tote|bag", "travel|bag",
        "shopping|bag", "paper|bag", "plastic|bag",
        "store|room", "guest|room", "study|room",
        "pooja|room", "door|bell", "door|mat",
        "pillow|cover", "cushion|cover", "table|cloth",
        "hand|towel", "bath|towel", "broom|stick",
        "garbage|bag", "laundry|bag", "sewing|machine",
        "match|box", "match|stick", "flash|light",
        "night|lamp", "table|lamp", "tube|light",
        "power|cut", "extension|board", "switch|board",
        "charging|cable", "phone|cover", "screen|guard",
        "tempered|glass", "mobile|charger", "solar|panel",
        "water|tank", "bore|well", "hand|pump",
        "food|processor", "coffee|maker", "electric|kettle",
        "water|filter", "deep|freezer", "sandwich|maker",
        "rolling|pin", "chopping|board", "spice|box",
        "masala|box",
        "pav|bhaji", "vada|pav", "puran|poli", "sol|kadhi",
        "ras|malai", "gulab|jamun", "kala|jamun",
        "besan|laddu", "milk|cake", "mysore|pak",
        "gajar|halwa", "masala|tea", "green|tea",
        "black|tea", "black|coffee", "filter|coffee",
        "sweet|lassi", "mango|lassi", "aloo|paratha",
        "paneer|paratha", "dal|makhani", "dal|tadka",
        "chana|masala", "egg|curry", "mutton|curry",
        "prawn|curry", "chicken|fry", "fish|fry",
        "rogan|josh", "dum|aloo", "kadhai|paneer",
        "matar|paneer", "shahi|paneer", "paneer|tikka",
        "paneer|bhurji", "aloo|gobi", "baingan|bharta",
        "mix|veg", "mushroom|masala", "chow|mein",
        "spring|roll", "fried|rice", "hakka|noodles",
        "chilli|chicken", "lemon|rice", "curd|rice",
        "coconut|rice", "tomato|rice", "jeera|rice",
        "coconut|chutney", "tomato|chutney", "mint|chutney",
        "peanut|chutney", "mango|pickle", "lemon|pickle",
        "mixed|pickle", "sambar|powder", "rasam|powder",
        "garam|masala", "chaat|masala", "banana|chips",
        "jackfruit|chips",
    ]
    _pairs([(f"{c.replace('|', '')} shelf home",
             f"{c.replace('|', ' ')} shelf home")
            for c in compounds])


# --- search: Indian everyday acronyms ----------------------------------------

def test_indian_everyday_acronyms():
    acronyms = [
        ("cpcb", "central pollution control board"),
        ("ngt", "national green tribunal"),
        ("imd", "india meteorological department"),
        ("hal", "hindustan aeronautics limited"),
        ("npcil",
         "nuclear power corporation of india limited"),
        ("csir",
         "council of scientific and industrial research"),
        ("icar", "indian council of agricultural research"),
        ("iari", "indian agricultural research institute"),
        ("ndri", "national dairy research institute"),
        ("gsi", "geological survey of india"),
        ("nrsc", "national remote sensing centre"),
        ("vssc", "vikram sarabhai space centre"),
        ("jipmer",
         "jawaharlal institute of postgraduate medical "
         "education and research"),
        ("ccras",
         "central council for research in ayurvedic sciences"),
        ("iiit", "indian institute of information technology"),
        ("nift", "national institute of fashion technology"),
        ("exim", "export import bank of india"),
        ("ireda",
         "indian renewable energy development agency"),
        ("nhpc", "national hydroelectric power corporation"),
        ("dfccil",
         "dedicated freight corridor corporation of india"),
        ("dgca", "directorate general of civil aviation"),
        ("iwai", "inland waterways authority of india"),
        ("cdac", "centre for development of advanced computing"),
        ("stpi", "software technology parks of india"),
        ("meity",
         "ministry of electronics and information technology"),
        ("apeda",
         "agricultural and processed food products export "
         "development authority"),
        ("mpeda",
         "marine products export development authority"),
        ("dgft", "directorate general of foreign trade"),
        ("ficci",
         "federation of indian chambers of commerce "
         "and industry"),
        ("cii", "confederation of indian industry"),
        ("nclat", "national company law appellate tribunal"),
        ("sfio", "serious fraud investigation office"),
        ("icai", "institute of chartered accountants of india"),
        ("icsi", "institute of company secretaries of india"),
        ("nhrc", "national human rights commission"),
        ("ncw", "national commission for women"),
        ("cic", "central information commission"),
        ("cvc", "central vigilance commission"),
        ("cbi", "central bureau of investigation"),
        ("nia", "national investigation agency"),
        ("nsg", "national security guard"),
        ("crpf", "central reserve police force"),
        ("bsf", "border security force"),
        ("cisf", "central industrial security force"),
        ("itbp", "indo tibetan border police"),
        ("ndrf", "national disaster response force"),
        ("ndma", "national disaster management authority"),
        ("pmgsy", "pradhan mantri gram sadak yojana"),
        ("pmjdy", "pradhan mantri jan dhan yojana"),
        ("nptel",
         "national programme on technology enhanced learning"),
        ("inflibnet", "information and library network"),
        ("ippb", "india post payments bank"),
        ("ircon", "indian railway construction"),
        ("krcl", "konkan railway corporation limited"),
        ("bmrc", "bangalore metro rail corporation"),
        ("cmrl", "chennai metro rail limited"),
        ("kmrl", "kochi metro rail limited"),
        ("mrpl",
         "mangalore refinery and petrochemicals limited"),
        ("nmdc", "national mineral development corporation"),
        ("itdc", "india tourism development corporation"),
        ("cbfc", "central board of film certification"),
        ("ftii", "film and television institute of india"),
        ("bcci", "board of control for cricket in india"),
        ("aiff", "all india football federation"),
        ("nalsa", "national legal services authority"),
        ("icfre",
         "indian council of forestry research and education"),
        ("dae", "department of atomic energy"),
        ("anrf", "anusandhan national research foundation"),
        ("tifr", "tata institute of fundamental research"),
        ("prl", "physical research laboratory"),
        ("cdri", "central drug research institute"),
        ("cftri", "central food technological research institute"),
        ("ngri", "national geophysical research institute"),
        ("niot", "national institute of ocean technology"),
        ("incois",
         "indian national centre for ocean information services"),
        ("spcb", "state pollution control board"),
        ("cgwb", "central ground water board"),
        ("grse", "garden reach shipbuilders and engineers"),
        ("irel", "indian rare earths limited"),
        ("ucil", "uranium corporation of india"),
        ("ecil", "electronics corporation of india limited"),
        ("icssr", "indian council of social science research"),
        ("ivri", "indian veterinary research institute"),
        ("cmfri", "central marine fisheries research institute"),
        ("lpsc", "liquid propulsion systems centre"),
        ("aiia", "all india institute of ayurveda"),
    ]
    _pairs([(f"{abbr} circular report",
             f"{expansion} circular report")
            for abbr, expansion in acronyms])


# --- extraction: structured fields -------------------------------------------

def test_recipe_movie_tv_fields():
    recipe = _shell(
        '{"@type":"Recipe","name":"Rain Khichdi",'
        '"recipeIngredient":["rice"],'
        '"recipeInstructions":["Cook together"],'
        '"nutrition":{"@type":"NutritionInformation",'
        '"calories":"300 kcal","cholesterolContent":"0 mg",'
        '"saturatedFatContent":"1 g","transFatContent":"0 g",'
        '"unsaturatedFatContent":"4 g"},'
        '"video":{"@type":"VideoObject","name":"Cooking video",'
        '"contentUrl":"https://example.com/cook.mp4"}}')
    markdown = recipe["markdown"]
    for fact in ("0 mg", "1 g", "4 g",
                 "https://example.com/cook.mp4"):
        assert fact in markdown, (fact, markdown)

    movie = _shell(
        '{"@type":"Movie","name":"Rain Film","genre":"Drama",'
        '"musicBy":"Meera Iyer","producer":"Kiran Shah",'
        '"editor":"Lata Rao","cinematographer":"Dev Patel",'
        '"screenwriter":"Nina Bose","subtitleLanguage":"English",'
        '"isFamilyFriendly":true,"award":"Best Film"}')
    markdown = movie["markdown"]
    for fact in ("Meera Iyer", "Kiran Shah", "Lata Rao",
                 "Dev Patel", "Nina Bose", "English",
                 "Best Film"):
        assert fact in markdown, (fact, markdown)
    assert "Family friendly: yes" in markdown, markdown

    tv = _shell(
        '{"@type":"TVSeries","name":"Rain Series",'
        '"numberOfSeasons":"3","numberOfEpisodes":"24",'
        '"startDate":"2024-01-02","endDate":"2026-01-02"}')
    markdown = tv["markdown"]
    for fact in ("2024-01-02", "2026-01-02"):
        assert fact in markdown, (fact, markdown)


def test_book_course_event_product_fields():
    book = _shell(
        '{"@type":"Book","name":"Rain Book","author":"Asha Rao",'
        '"award":"Best Rain Book",'
        '"aggregateRating":{"@type":"AggregateRating",'
        '"ratingValue":"4.8","reviewCount":"40"},'
        '"offers":{"@type":"Offer","price":"499",'
        '"priceCurrency":"INR",'
        '"availability":"https://schema.org/InStock"}}')
    markdown = book["markdown"]
    for fact in ("Best Rain Book", "4.8", "499"):
        assert fact in markdown, (fact, markdown)

    course = _shell(
        '{"@type":"Course","name":"Rain Course",'
        '"description":"Learn rain","provider":"Rain Institute",'
        '"educationalCredentialAwarded":"Rain Certificate",'
        '"aggregateRating":{"@type":"AggregateRating",'
        '"ratingValue":"4.5","reviewCount":"20"}}')
    markdown = course["markdown"]
    for fact in ("Rain Certificate", "4.5"):
        assert fact in markdown, (fact, markdown)

    event = _shell(
        '{"@type":"Event","name":"Rain Fest",'
        '"startDate":"2026-02-01","location":"Rain Hall",'
        '"duration":"PT2H","workPerformed":"Rain Songs",'
        '"subEvent":{"@type":"Event","name":"Rain Parade",'
        '"startDate":"2026-02-01T11:00"}}')
    markdown = event["markdown"]
    for fact in ("2 h", "Rain Songs", "Rain Parade",
                 "2026-02-01T11:00"):
        assert fact in markdown, (fact, markdown)

    product = _shell(
        '{"@type":"Product","name":"Rain Coat",'
        '"brand":"RainBrand","audience":"Adults",'
        '"isConsumableFor":"Rain Coat Care",'
        '"hasEnergyConsumptionDetails":'
        '{"@type":"EnergyConsumptionDetails",'
        '"energyEfficiencyScaleMin":"A",'
        '"energyEfficiencyScaleMax":"G"},'
        '"offers":{"@type":"Offer","price":"999",'
        '"priceCurrency":"INR"}}')
    markdown = product["markdown"]
    for fact in ("Adults", "Rain Coat Care", "A", "G"):
        assert fact in markdown, (fact, markdown)
    assert "Energy efficiency: A-G" in markdown, markdown


def test_software_dataset_video_audio_music_game_fields():
    software = _shell(
        '{"@type":"SoftwareApplication","name":"Rain App",'
        '"author":"Rain Labs","publisher":"Rain Soft",'
        '"installUrl":"https://example.com/install",'
        '"screenshot":"https://example.com/shot.png",'
        '"processorRequirements":"Quad core",'
        '"countriesSupported":"India","inLanguage":"English",'
        '"isAccessibleForFree":true,'
        '"offers":{"@type":"Offer","price":"0",'
        '"priceCurrency":"INR"}}')
    markdown = software["markdown"]
    for fact in ("Rain Labs", "Rain Soft",
                 "https://example.com/install",
                 "https://example.com/shot.png", "Quad core",
                 "India", "English"):
        assert fact in markdown, (fact, markdown)
    assert "Free: yes" in markdown, markdown

    dataset = _shell(
        '{"@type":"Dataset","name":"Rain Data",'
        '"description":"Rainfall records",'
        '"variableMeasured":['
        '{"@type":"PropertyValue","name":"Rainfall",'
        '"unitText":"mm"},'
        '{"@type":"PropertyValue","name":"Humidity",'
        '"unitText":"%"}]}')
    markdown = dataset["markdown"]
    # A measured variable without its unit is a bare name.
    assert "Rainfall (mm)" in markdown, markdown
    assert "Humidity (%)" in markdown, markdown

    video = _shell(
        '{"@type":"VideoObject","name":"Rain Video",'
        '"description":"Rain over hills","duration":"PT5M",'
        '"embedUrl":"https://example.com/embed",'
        '"thumbnailUrl":"https://example.com/thumb.jpg",'
        '"inLanguage":"Hindi","publisher":"Rain Channel",'
        '"director":"Asha Rao","actor":"Ravi Menon",'
        '"genre":"Documentary","contentRating":"U",'
        '"expires":"2027-01-02","regionsAllowed":"IN",'
        '"caption":"https://example.com/captions.vtt"}')
    markdown = video["markdown"]
    for fact in ("Hindi", "Rain Channel", "Asha Rao",
                 "Ravi Menon", "Documentary", "2027-01-02",
                 "IN", "https://example.com/captions.vtt",
                 "https://example.com/thumb.jpg"):
        assert fact in markdown, (fact, markdown)

    audio = _shell(
        '{"@type":"AudioObject","name":"Rain Audio",'
        '"description":"Rain sounds","duration":"PT10M",'
        '"contentUrl":"https://example.com/a.mp3",'
        '"encodingFormat":"audio/mpeg","inLanguage":"Hindi",'
        '"uploadDate":"2026-01-02"}')
    markdown = audio["markdown"]
    for fact in ("audio/mpeg", "Hindi", "2026-01-02"):
        assert fact in markdown, (fact, markdown)

    music = _shell(
        '{"@type":"MusicRecording","name":"Rain Song",'
        '"byArtist":"Meera Iyer","inAlbum":"Monsoon Album",'
        '"duration":"PT4M","inLanguage":"Hindi",'
        '"isrcCode":"INABC1234567",'
        '"lyrics":"Rain rain come again"}')
    markdown = music["markdown"]
    for fact in ("Monsoon Album", "Hindi", "INABC1234567",
                 "Rain rain come again"):
        assert fact in markdown, (fact, markdown)

    game = _shell(
        '{"@type":"VideoGame","name":"Rain Game",'
        '"genre":"Adventure","gamePlatform":"PC",'
        '"playMode":"https://schema.org/SinglePlayer",'
        '"operatingSystem":"Windows",'
        '"applicationCategory":"GameApplication",'
        '"offers":{"@type":"Offer","price":"499",'
        '"priceCurrency":"INR"}}')
    markdown = game["markdown"]
    for fact in ("Windows", "GameApplication", "499"):
        assert fact in markdown, (fact, markdown)
    # A play mode is a word, not a schema.org address.
    assert "SinglePlayer" in markdown, markdown
    assert "https://schema.org/SinglePlayer" not in markdown, \
        markdown


def test_service_org_person_review_claim_fields():
    service = _shell(
        '{"@type":"Service","name":"Rain Cleaning",'
        '"provider":"Rain Services","areaServed":"Pune",'
        '"hoursAvailable":'
        '{"@type":"OpeningHoursSpecification",'
        '"dayOfWeek":"Monday","opens":"09:00",'
        '"closes":"18:00"}}')
    markdown = service["markdown"]
    assert "Monday" in markdown, markdown
    assert "09:00-18:00" in markdown, markdown

    org = _shell(
        '{"@type":"Organization","name":"Rain Labs",'
        '"department":"Research","member":"Asha Rao",'
        '"funder":"Rain Trust","sponsor":"Rain Bank",'
        '"brand":"RainBrand","alternateName":"RL"}')
    markdown = org["markdown"]
    for fact in ("Research", "Asha Rao", "Rain Trust",
                 "Rain Bank", "RainBrand", "RL"):
        assert fact in markdown, (fact, markdown)

    person = _shell(
        '{"@type":"Person","name":"Asha Rao",'
        '"alternateName":"Ashu","honorificPrefix":"Dr",'
        '"honorificSuffix":"PhD","homeLocation":"Pune",'
        '"workLocation":"Rain Labs",'
        '"spouse":"Ravi Rao","height":"165 cm"}')
    markdown = person["markdown"]
    for fact in ("Ashu", "Dr", "PhD", "Pune", "Rain Labs"):
        assert fact in markdown, (fact, markdown)
    # Family and body facts stay unstated, like gender and
    # tax identifiers before them.
    assert "Ravi Rao" not in markdown, markdown
    assert "165 cm" not in markdown, markdown

    review = _shell(
        '{"@type":"Review","name":"Monsoon Review",'
        '"itemReviewed":{"@type":"Product","name":"Rain Coat"},'
        '"author":"Asha Rao","publisher":"Rain Journal",'
        '"inLanguage":"English",'
        '"reviewRating":{"@type":"Rating","ratingValue":"4",'
        '"bestRating":"5","worstRating":"1"}}')
    markdown = review["markdown"]
    for fact in ("Rain Journal", "English"):
        assert fact in markdown, (fact, markdown)
    assert "Rating: 4 / 5 (worst 1)" in markdown, markdown

    claim = _shell(
        '{"@type":"ClaimReview",'
        '"claimReviewed":"Rain fell 500 mm in one day",'
        '"author":"Rain Check",'
        '"reviewRating":{"@type":"Rating","ratingValue":"2",'
        '"bestRating":"5","alternateName":"Mostly false"},'
        '"itemReviewed":{"@type":"Claim","author":"Social Post",'
        '"appearance":{"@type":"CreativeWork",'
        '"url":"https://example.com/post"}}}')
    markdown = claim["markdown"]
    # The claim's appearance address states as a link,
    # never fetched.
    assert "https://example.com/post" in markdown, markdown


def test_faq_qa_and_itemlist_honesty():
    qa = _shell(
        '{"@type":"QAPage","mainEntity":'
        '{"@type":"Question","name":"When does rain come?",'
        '"text":"Asking about monsoon timing in Pune",'
        '"author":"Ravi Menon","dateCreated":"2026-01-01",'
        '"answerCount":"2","upvoteCount":"3",'
        '"acceptedAnswer":{"@type":"Answer","text":"In June",'
        '"author":"Asha Rao","dateCreated":"2026-01-02",'
        '"upvoteCount":"7",'
        '"url":"https://example.com/answers/1"},'
        '"suggestedAnswer":{"@type":"Answer",'
        '"text":"Maybe July","author":"Meera Iyer",'
        '"dateCreated":"2026-01-03","upvoteCount":"1"}}}')
    markdown = qa["markdown"]
    for fact in ("Ravi Menon", "2026-01-01", "Asha Rao",
                 "2026-01-02", "Meera Iyer", "2026-01-03",
                 "https://example.com/answers/1"):
        assert fact in markdown, (fact, markdown)
    # A suggested answer still states as suggested (P45),
    # with its own provenance beside it.
    assert "Suggested answer: Maybe July" in markdown, markdown
    assert "7 upvotes" in markdown, markdown

    item_list = _shell(
        '{"@type":"ItemList","name":"Rain Books",'
        '"numberOfItems":"2",'
        '"itemListOrder":'
        '"https://schema.org/ItemListOrderDescending",'
        '"itemListElement":['
        '{"@type":"ListItem","position":"2",'
        '"name":"Second Rain","url":"https://example.com/2"},'
        '{"@type":"ListItem","position":"1",'
        '"name":"First Rain","url":"https://example.com/1"}]}')
    markdown = item_list["markdown"]
    # Published positions are the ranking; renumbering by
    # document order inverted it.
    assert "2. Second Rain" in markdown, markdown
    assert "1. First Rain" in markdown, markdown
    assert "Descending" in markdown, markdown
    assert "https://schema.org/ItemListOrderDescending" \
        not in markdown, markdown


def test_howto_section_tip_direction_supply_cost():
    howto = _shell(
        '{"@type":"HowTo","name":"Make Khichdi",'
        '"supply":[{"@type":"HowToSupply","name":"Rice",'
        '"estimatedCost":{"@type":"MonetaryAmount",'
        '"currency":"INR","value":"50"}}],'
        '"step":['
        '{"@type":"HowToSection","name":"Preparation",'
        '"itemListElement":[{"@type":"HowToStep",'
        '"name":"Wash","text":"Wash rice"}]},'
        '{"@type":"HowToTip","text":"Add ghee at the end"},'
        '{"@type":"HowToDirection","text":"Serve hot"}]}')
    markdown = howto["markdown"]
    # A section name is its heading, a supply's cost is a
    # buying fact, and a tip/direction is not a numbered
    # step.
    assert "Preparation" in markdown, markdown
    assert "Wash: Wash rice" in markdown, markdown
    assert "50 INR" in markdown, markdown
    assert "Tip: Add ghee at the end" in markdown, markdown
    assert "Serve hot" in markdown, markdown
    assert "2. Add ghee" not in markdown, markdown
    assert "3. Serve hot" not in markdown, markdown


def test_dialog_download_link_and_metadata_identity():
    result = _page(body=(
        f"<article><p>{BODY}</p>"
        "<dialog open><p>Rain dialog text</p></dialog>"
        "<dialog><p>Closed dialog text</p></dialog>"
        "<p><a href='/report.pdf' "
        "download='rain-report.pdf' hreflang='hi' "
        "type='application/pdf'>Rain report</a></p>"
        "</article>"))
    markdown = result["markdown"]
    # An open dialog is visible content stated as a dialog;
    # a closed one is not visible and stays out.
    assert "Dialog (open)" in markdown, markdown
    assert "Rain dialog text" in markdown, markdown
    assert "Closed dialog text" not in markdown, markdown
    # A download link's filename/language/type are in the
    # links list; the markdown reader saw a plain link.
    for fact in ("rain-report.pdf", "hi", "application/pdf"):
        assert fact in markdown, (fact, markdown)

    result = _page(head=(
        "<meta name='citation_pmid' content='12345678'>"
        "<meta name='citation_pmcid' content='PMC123456'>"
        "<meta name='citation_journal_abbrev' "
        "content='Rain J'>"
        "<meta name='dc.audience' content='Researchers'>"
        "<meta name='dc.provenance' content='Rain archive'>"
        "<meta name='dc.spatial' content='Pune'>"
        "<meta name='dc.temporal' content='2026'>"
        "<meta name='dc.bibliographiccitation' "
        "content='Rain J 12(3)'>"
        "<meta name='dc.alternative' content='Rain Alt Title'>"
        "<meta name='dc.abstract' content='DC abstract'>"
        "<meta name='dc.ispartof' content='Rain Series'>"
        "<meta name='dc.description' "
        "content='DC description'>"
        "<meta name='prism.eissn' content='8765-4322'>"
        "<meta name='prism.subtitle' content='Rain subtitle'>"
        "<meta name='prism.issuename' "
        "content='Monsoon Special'>"
        "<meta name='eprints.publication' "
        "content='Rain Journal'>"
        "<meta name='eprints.volume' content='5'>"
        "<meta name='eprints.pagerange' content='10-20'>"
        "<meta name='eprints.issn' content='1111-2222'>"
        "<meta name='eprints.isbn' content='978111'>"
        "<meta name='eprints.publisher' "
        "content='Eprints Press'>"
        "<meta name='eprints.institution' "
        "content='Rain University'>"
        "<meta name='eprints.thesis_type' content='phd'>"
        "<meta name='eprints.official_url' "
        "content='https://example.com/official'>"
        "<meta property='article:expiration_time' "
        "content='2027-01-02'>"))
    metadata = result["metadata"]
    assert metadata["pmid"] == "12345678", metadata
    assert metadata["pmcid"] == "PMC123456", metadata
    assert metadata["journal_abbreviation"] == "Rain J", metadata
    assert metadata["audience"] == "Researchers", metadata
    assert metadata["provenance"] == "Rain archive", metadata
    assert metadata["spatial_coverage"] == "Pune", metadata
    assert metadata["temporal_coverage"] == "2026", metadata
    assert metadata["bibliographic_citation"] == \
        "Rain J 12(3)", metadata
    assert metadata["alternative_title"] == \
        "Rain Alt Title", metadata
    assert metadata["abstract"] == "DC abstract", metadata
    assert metadata["is_part_of"] == "Rain Series", metadata
    assert metadata["description"] == "DC description", metadata
    assert metadata["eissn"] == "8765-4322", metadata
    assert metadata["subtitle"] == "Rain subtitle", metadata
    assert metadata["issue_name"] == "Monsoon Special", metadata
    assert metadata["journal"] == "Rain Journal", metadata
    assert metadata["volume"] == "5", metadata
    assert metadata["pages"] == "10-20", metadata
    assert metadata["issn"] == "1111-2222", metadata
    assert metadata["isbn"] == "978111", metadata
    assert metadata["publisher"] == "Eprints Press", metadata
    assert metadata["thesis_type"] == "phd", metadata
    assert metadata["official_url"] == \
        "https://example.com/official", metadata
    assert metadata["expiration"] == "2027-01-02", metadata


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
        "Problem", "Point", "Test", "Bug", "Story", "Epic",
        "Tutorial", "Assignment", "Quiz", "Exam", "Paper",
        "Annex", "Form", "Field", "Column", "Row", "Cell",
        "Sheet", "Line", "Stanza", "Season", "Disc",
        "Edition", "Revision", "Build", "Patch", "Hotfix",
        "Commit", "Branch", "Tag", "Node", "Server",
        "Cluster", "Shard", "Replica", "Worker", "Job",
        "Run", "Pipeline", "Gate", "Check", "Control",
        "Policy", "Standard", "Criterion", "Objective",
        "Deliverable", "Program", "Project", "Account",
        "Customer", "Invoice", "Payment", "Transaction",
        "Receipt", "Shipment", "Delivery", "Return",
        "Refund", "Claim", "Premium", "Loan", "Deposit",
        "Withdrawal", "Transfer", "Balance", "Statement",
        "Ledger", "Voucher", "Batch", "Lot", "Serial",
        "Asset", "Device", "Sensor", "Meter", "Reading",
        "Sample", "Specimen", "Patient", "Appointment",
        "Prescription", "Diagnosis", "Treatment",
        "Procedure", "Surgery", "Therapy", "Workout", "Rep",
        "Kilometre", "Mile", "Heat", "Race", "Game", "Foul",
        "Penalty", "Corner", "Throw", "Serve", "Rally",
    ]
    for label in labels:
        _entry_chunks(
            "List",
            [f"{label} {i}: {words} entry number {i}"
             for i in range(1, 60)],
            rf"{label} \d+: ")
    for stamp, pattern in (
            ("2026.01.01", r"2026\.01\.01 "),
            ("01-01-2026", r"01-01-2026 "),
            ("Thu 01 Jan 2026", r"Thu 01 Jan 2026 "),
            ("1st January 2026", r"1st January 2026 ")):
        _entry_chunks(
            "Statement",
            [f"{stamp} UPI payment {words} "
             f"amount {100 + i} balance {5000 + i}"
             for i in range(60)], pattern)


# --- citation folding ----------------------------------------------------------

def test_citation_folding_new_families():
    cases = [
        ("city of roma river", "city of rome river today"),
        ("city of oporto river", "city of porto river today"),
        ("city of saragossa river",
         "city of zaragoza river today"),
        ("island of majorca coast",
         "island of mallorca coast today"),
        ("city of nizza coast", "city of nice coast today"),
        ("city of munchen river", "city of munich river today"),
        ("city of koln river", "city of cologne river today"),
        ("city of kobenhavn harbour",
         "city of copenhagen harbour today"),
        ("city of posen river", "city of poznan river today"),
        ("city of salonika harbour",
         "city of thessaloniki harbour today"),
        ("city of trebizond coast",
         "city of trabzon coast today"),
        ("city of elisabethville river",
         "city of lubumbashi river today"),
        ("city of singapura harbour",
         "city of singapore harbour today"),
        ("city of hankow river", "city of wuhan river today"),
        ("city of tsingtao coast",
         "city of qingdao coast today"),
        ("city of pusan harbour", "city of busan harbour today"),
        ("town of jodhpore fort", "town of jodhpur fort today"),
        ("town of bhatinda market",
         "town of bathinda market today"),
        ("town of mooradabad market",
         "town of moradabad market today"),
        ("town of haora station", "town of howrah station today"),
        ("town of dorjiling hills",
         "town of darjeeling hills today"),
        ("town of nagpore market",
         "town of nagpur market today"),
        ("town of kolhapore palace",
         "town of kolhapur palace today"),
        ("town of carwar coast", "town of karwar coast today"),
        ("bowl of suji halwa", "bowl of sooji halwa today"),
        ("bowl of mung dal", "bowl of moong dal today"),
        ("plate of channa masala",
         "plate of chana masala today"),
        ("bowl of rajmah curry", "bowl of rajma curry today"),
        ("plate of tanduri chicken",
         "plate of tandoori chicken today"),
        ("plate of chenna sweet", "plate of chhena sweet today"),
        ("bowl of hummous dip", "bowl of hummus dip today"),
        ("plate of khakhra snack", "plate of khakra snack today"),
        ("plate of undhiyo sabzi",
         "plate of undhiyu sabzi today"),
        ("cup of qahwa drink", "cup of kahwa drink today"),
        ("plate of vindalu curry",
         "plate of vindaloo curry today"),
        ("bowl of khichuri meal", "bowl of khichdi meal today"),
        ("plate of sheekh kebab", "plate of seekh kebab today"),
        ("cup of phirni sweet", "cup of firni sweet today"),
        ("box of chiwda snack", "box of chivda snack today"),
        ("box of namkin snack", "box of namkeen snack today"),
        ("central pollution control board circular",
         "cpcb circular report today"),
        ("national green tribunal order",
         "ngt order report today"),
        ("india meteorological department forecast",
         "imd forecast report today"),
        ("council of scientific and industrial research",
         "csir laboratory report today"),
        ("geological survey of india map",
         "gsi map report today"),
        ("national remote sensing centre image",
         "nrsc image report today"),
        ("indian institute of information technology",
         "iiit campus report today"),
        ("export import bank of india loan",
         "exim loan report today"),
        ("directorate general of civil aviation circular",
         "dgca circular report today"),
        ("centre for development of advanced computing",
         "cdac laboratory report today"),
        ("ministry of electronics and information technology",
         "meity circular report today"),
        ("national company law appellate tribunal order",
         "nclat order report today"),
        ("institute of chartered accountants of india",
         "icai circular report today"),
        ("national human rights commission report",
         "nhrc report today"),
        ("central bureau of investigation report",
         "cbi report today"),
        ("central reserve police force parade",
         "crpf parade report today"),
        ("pradhan mantri gram sadak yojana road",
         "pmgsy road report today"),
        ("pradhan mantri jan dhan yojana account",
         "pmjdy account report today"),
        ("india post payments bank account",
         "ippb account report today"),
        ("konkan railway corporation limited train",
         "krcl train report today"),
        ("board of control for cricket in india match",
         "bcci match report today"),
        ("department of atomic energy circular",
         "dae circular report today"),
        ("tata institute of fundamental research",
         "tifr laboratory report today"),
        ("state pollution control board circular",
         "spcb circular report today"),
        ("schoolbus route stop", "school bus route stop today"),
        ("pencilbox desk shelf", "pencil box desk shelf today"),
        ("questionpaper exam hall",
         "question paper exam hall today"),
        ("reportcard school term",
         "report card school term today"),
        ("timetable class schedule",
         "time table class schedule today"),
        ("keychain pocket bag", "key chain pocket bag today"),
        ("storeroom house shelf", "store room house shelf today"),
        ("poojaroom house lamp", "pooja room house lamp today"),
        ("doorbell house gate", "door bell house gate today"),
        ("pillowcover bed sheet", "pillow cover bed sheet today"),
        ("sewingmachine table thread",
         "sewing machine table thread today"),
        ("matchbox kitchen shelf", "match box kitchen shelf today"),
        ("flashlight bag torch", "flash light bag torch today"),
        ("powercut evening home", "power cut evening home today"),
        ("extensionboard desk plug",
         "extension board desk plug today"),
        ("phonecover pocket case",
         "phone cover pocket case today"),
        ("solarpanel roof house", "solar panel roof house today"),
        ("watertank terrace house",
         "water tank terrace house today"),
        ("borewell farm water", "bore well farm water today"),
        ("foodprocessor kitchen jar",
         "food processor kitchen jar today"),
        ("rollingpin kitchen board",
         "rolling pin kitchen board today"),
        ("spicebox kitchen shelf", "spice box kitchen shelf today"),
        ("pavbhaji plate butter", "pav bhaji plate butter today"),
        ("vadapav snack chutney", "vada pav snack chutney today"),
        ("rasmalai sweet bowl", "ras malai sweet bowl today"),
        ("gulabjamun sweet box", "gulab jamun sweet box today"),
        ("milkcake sweet box", "milk cake sweet box today"),
        ("masalatea cup ginger", "masala tea cup ginger today"),
        ("filtercoffee cup tumbler",
         "filter coffee cup tumbler today"),
        ("alooparatha plate curd",
         "aloo paratha plate curd today"),
        ("dalmakhani bowl butter",
         "dal makhani bowl butter today"),
        ("eggcurry bowl rice", "egg curry bowl rice today"),
        ("roganjosh bowl naan", "rogan josh bowl naan today"),
        ("paneertikka plate mint",
         "paneer tikka plate mint today"),
        ("chowmein plate sauce", "chow mein plate sauce today"),
        ("friedrice plate egg", "fried rice plate egg today"),
        ("lemonrice plate peanut",
         "lemon rice plate peanut today"),
        ("garammasala packet spice",
         "garam masala packet spice today"),
        ("bananachips packet snack",
         "banana chips packet snack today"),
    ]
    for quote, source in cases:
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert result["valid"], (quote, source, result)
        assert result["citations"][0]["match"] == "normalized", (
            quote, source)
    for quote, source in (
            ("city of roma river", "city of kannur river today"),
            ("central pollution control board circular",
             "state pollution control board circular today"),
            ("national company law appellate tribunal order",
             "national company law tribunal order today")):
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert not result["valid"], (quote, source)
