"""P51-EXTRACT-RAG: renamed places continued, food/ingredient
transliterations, Indian everyday acronyms and joined/spaced
compounds; structured legislation/anatomy/announcement shells
and course/business/organisation/media/service/medical/
podcast/music/game/vehicle/apartment/place field honesty,
metadata icon/pingback/webmention/me/privacy/terms links,
srcset variant honesty, audio-track/progress/meter/template/
object-param/iframe-attribute extraction honesty; labelled-
entry and letter/roman/abbreviated/time-range chunk context;
citation folding for the new families (normalized, never
exact).

Failing-first probes on base 9e82c9ae: every place/food/
acronym/compound pair below scored with the variant term
unmatched and a single-term prefilter clause did not spell
the document form. A legislation/anatomical-structure/
special-announcement shell was refused whole; course,
business, organisation, media, service, medical, podcast,
music, game, vehicle, apartment and place fields were
dropped (an apartment amenity string read as single
letters); icon/pingback/webmention/me/privacy/terms link
metadata vanished; a picture/img srcset stated only the
chosen variant; an audio transcript track, a form progress/
meter, template content, an object param and iframe
sandbox/allow attributes vanished. Outcome/theme/pillar and
the other labelled lists below, and letter/roman/
abbreviated/time-range entry shapes, split mid-entry. No
JS rendering is faked and nothing is fetched, loaded or
submitted: srcset variants, metadata links, embeds and
templates are stated labelled, as published.
"""
import json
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


def _single_term_prefilter(pairs):
    # Prefilter parity, stronger than the shared-context
    # clause above: the variant term alone must spell the
    # document form, or a one-word search never fetches it.
    for query, doc in pairs:
        assert _prefetched(query, doc), (query, doc)


def _page(head="", body=None, title="T"):
    return extract_html(
        f"<html><head><title>{title}</title>{head}</head><body>"
        f"{body or '<article><p>' + BODY + '</p></article>'}"
        "</body></html>",
        "https://example.com/a/page")


def _shell(item):
    head = ('<script type="application/ld+json">'
            + json.dumps(item) + "</script>")
    return _page(head=head, body="<div id='root'></div>")["markdown"]


PLACES = [('sanchi', 'sanchee'),
 ('orchha', 'oorchha'),
 ('ujjain', 'oojein'),
 ('betul', 'baitool'),
 ('seoni', 'seonee'),
 ('mandla', 'mundlah'),
 ('panna', 'punnah'),
 ('satna', 'sutna'),
 ('rewa', 'rewah'),
 ('sidhi', 'seedhee'),
 ('raipur', 'rypoor'),
 ('durg', 'doorg'),
 ('jagdalpur', 'jugdalpore'),
 ('dantewada', 'dantewara'),
 ('sangli', 'sanglee'),
 ('ratnagiri', 'rutnagiri'),
 ('thane', 'tanna'),
 ('nanded', 'nandair'),
 ('latur', 'latoor'),
 ('parbhani', 'parbhanee'),
 ('jalna', 'jalnah'),
 ('wardha', 'wurdha'),
 ('bhandara', 'bhundara'),
 ('chitradurga', 'chitaldroog'),
 ('kolar', 'colar'),
 ('raichur', 'raichoor'),
 ('bidar', 'beeder'),
 ('gadag', 'gudduk'),
 ('kasaragod', 'cassergode'),
 ('kanyakumari', 'comorin'),
 ('vijayawada', 'bezawada'),
 ('guntur', 'guntoor'),
 ('eluru', 'ellore'),
 ('karimnagar', 'karimnugur'),
 ('durgapur', 'doorgapore'),
 ('asansol', 'asansole'),
 ('kharagpur', 'khurrugpore'),
 ('krishnanagar', 'kishnagar'),
 ('bankura', 'bancoora'),
 ('purulia', 'purolia'),
 ('coochbehar', 'kochbihar'),
 ('dibrugarh', 'deebroogurh'),
 ('khulna', 'khoolna'),
 ('karachi', 'kurrachee'),
 ('faisalabad', 'lyallpur'),
 ('rawalpindi', 'rawalpindee'),
 ('isfahan', 'ispahan'),
 ('tabriz', 'tauris'),
 ('kerman', 'kirman'),
 ('basra', 'bussora'),
 ('kirkuk', 'kerkuk'),
 ('kayseri', 'caesarea'),
 ('giza', 'gizeh'),
 ('luxor', 'luksor'),
 ('hochiminh', 'saigon'),
 ('ayutthaya', 'ayudhya'),
 ('dnipro', 'dnepropetrovsk'),
 ('oslo', 'christianiya'),
 ('cardiff', 'caerdydd'),
 ('sansebastian', 'donostia'),
 ('heraklion', 'iraklion'),
 ('ostrava', 'ostrau'),
 ('kosice', 'kassa'),
 ('constanta', 'constanza'),
 ('sofia', 'sofiya'),
 ('novisad', 'neusatz'),
 ('nis', 'nish'),
 ('skopje', 'skoplje'),
 ('maribor', 'marburg'),
 ('tirana', 'tirane'),
 ('pristina', 'prishtina'),
 ('mombasa', 'mombassa'),
 ('bujumbura', 'usumbura'),
 ('maputo', 'lourencomarques'),
 ('tangier', 'tanger'),
 ('manaus', 'manaos'),
 ('christchurch', 'otautahi'),
 ('dunedin', 'otepoti'),
 ('hamilton', 'kirikiriroa'),
 ('shivpuri', 'seepree'),
 ('guna', 'goona'),
 ('datia', 'duteea'),
 ('tikamgarh', 'teekumgurh'),
 ('chhatarpur', 'chutterpore'),
 ('chhindwara', 'chindwara'),
 ('narsinghpur', 'nursingpore'),
 ('harda', 'hurdah'),
 ('khandwa', 'kundwa'),
 ('barwani', 'burwanee'),
 ('jhabua', 'jhabooa'),
 ('mandsaur', 'mundisore'),
 ('shajapur', 'shujapore'),
 ('rajgarh', 'rajgurh'),
 ('raisen', 'ryseen'),
 ('umaria', 'oomaria'),
 ('gadchiroli', 'gurchirolee'),
 ('hingoli', 'hingolee'),
 ('palghar', 'palghur'),
 ('dhule', 'dhoolia'),
 ('buldhana', 'booldana'),
 ('yavatmal', 'eotmal'),
 ('ahmedabad', 'ahmadabad'),
 ('anand', 'anund'),
 ('vapi', 'wapee'),
 ('kheda', 'kaira'),
 ('patan', 'puttun'),
 ('alwar', 'ulwur'),
 ('kishangarh', 'kishengurh'),
 ('beawar', 'byawur'),
 ('sirohi', 'serohi'),
 ('pratapgarh', 'pratapgurh'),
 ('jhalawar', 'jhalawur'),
 ('sawaimadhopur', 'madhopore'),
 ('hanumangarh', 'hanumangurh'),
 ('sriganganagar', 'ganganagar'),
 ('chhotaudaipur', 'chotaudepur')]
FOOD = [('khichuri', 'khichudi'),
 ('chapati', 'chapathi'),
 ('kulcha', 'kulchaa'),
 ('paniyaram', 'paniyaaram'),
 ('adai', 'aadai'),
 ('upma', 'upama'),
 ('poha', 'pohaa'),
 ('khandvi', 'khandavi'),
 ('chakli', 'chakali'),
 ('murukku', 'muruku'),
 ('kachori', 'kachodi'),
 ('laddu', 'ladoo'),
 ('karanji', 'karaji'),
 ('ghee', 'ghi'),
 ('nimbu', 'neembu'),
 ('santra', 'santara'),
 ('mausambi', 'mosambi'),
 ('ananas', 'annanas'),
 ('papita', 'papeeta'),
 ('tarbooz', 'tarbuj'),
 ('kharbooja', 'kharbuja'),
 ('kela', 'kelaa'),
 ('nashpati', 'nashpatee'),
 ('amrood', 'amrud'),
 ('chikoo', 'chiku'),
 ('anar', 'anaar'),
 ('jamun', 'jamoon'),
 ('kathal', 'katahal'),
 ('kundru', 'kundroo'),
 ('bajra', 'bajraa'),
 ('makki', 'makkee'),
 ('gehu', 'gehoon'),
 ('kalonji', 'kalonjee'),
 ('pudina', 'pudeena'),
 ('murgi', 'murgee'),
 ('machli', 'machhli'),
 ('jhinga', 'jheenga'),
 ('kekda', 'kekdaa'),
 ('anda', 'andaa'),
 ('paya', 'paaya'),
 ('payasam', 'payasama'),
 ('modak', 'modakam'),
 ('pithe', 'pitha'),
 ('roti', 'rotti'),
 ('thoran', 'thorana'),
 ('olan', 'olana'),
 ('pachadi', 'pachadee'),
 ('puttu', 'puttoo'),
 ('pesarattu', 'pesaratto'),
 ('fafda', 'fafdaa'),
 ('thattai', 'thattaee'),
 ('samosa', 'samosaa'),
 ('kalakand', 'kalakanda'),
 ('amrakhand', 'amrakhanda'),
 ('patishapta', 'patisapta'),
 ('shimlamirch', 'shimlamirchi'),
 ('dalia', 'daliya'),
 ('atta', 'aata'),
 ('chira', 'chiraa'),
 ('muri', 'moori'),
 ('chaach', 'chhachh'),
 ('til', 'tila')]
ACRONYMS = [('dicgc', 'deposit insurance and credit guarantee corporation'),
 ('ecgc', 'export credit guarantee corporation'),
 ('pgcil', 'power grid corporation of india'),
 ('aptel', 'appellate tribunal for electricity'),
 ('cea', 'central electricity authority'),
 ('mnre', 'ministry of new and renewable energy'),
 ('seci', 'solar energy corporation of india'),
 ('eil', 'engineers india'),
 ('igl', 'indraprastha gas'),
 ('mgl', 'mahanagar gas'),
 ('ppac', 'petroleum planning and analysis cell'),
 ('dgh', 'directorate general of hydrocarbons'),
 ('cil', 'coal india'),
 ('sccl', 'singareni collieries company'),
 ('rinl', 'rashtriya ispat nigam'),
 ('hzl', 'hindustan zinc'),
 ('kiocl', 'kudremukh iron ore company'),
 ('mecl', 'mineral exploration and consultancy'),
 ('nwda', 'national water development agency'),
 ('mrvc', 'mumbai railway vikas corporation'),
 ('csl', 'cochin shipyard'),
 ('niacl', 'new india assurance company'),
 ('oicl', 'oriental insurance company'),
 ('uiic', 'united india insurance company'),
 ('nfra', 'national financial reporting authority'),
 ('icmai', 'institute of cost accountants of india'),
 ('cife', 'central institute of fisheries education'),
 ('ctcri', 'central tuber crops research institute'),
 ('iihr', 'indian institute of horticultural research'),
 ('iisr', 'indian institute of sugarcane research'),
 ('iipr', 'indian institute of pulses research'),
 ('iimr', 'indian institute of millets research'),
 ('igfri', 'indian grassland and fodder research institute'),
 ('cazri', 'central arid zone research institute'),
 ('nbpgr', 'national bureau of plant genetic resources'),
 ('nbair', 'national bureau of agricultural insect resources'),
 ('naco', 'national aids control organisation'),
 ('idsp', 'integrated disease surveillance programme'),
 ('cdsco', 'central drugs standard control organisation'),
 ('niper',
  'national institute of pharmaceutical education and research'),
 ('ccrh', 'central council for research in homoeopathy'),
 ('ccrum', 'central council for research in unani medicine'),
 ('ccrs', 'central council for research in siddha'),
 ('ccryn', 'central council for research in yoga and naturopathy'),
 ('dbt', 'direct benefit transfer'),
 ('dsir', 'department of scientific and industrial research'),
 ('ncpor', 'national centre for polar and ocean research'),
 ('ncmrwf', 'national centre for medium range weather forecasting'),
 ('hsfc', 'human space flight centre'),
 ('istrac', 'isro telemetry tracking and command network'),
 ('kgmu', 'king george medical university')]
COMPOUNDS = [('school', 'shoes'),
 ('leather', 'shoes'),
 ('canvas', 'shoes'),
 ('sports', 'bag'),
 ('gym', 'bag'),
 ('travel', 'pillow'),
 ('neck', 'pillow'),
 ('eye', 'mask'),
 ('ear', 'plugs'),
 ('air', 'purifier'),
 ('room', 'heater'),
 ('water', 'geyser'),
 ('gas', 'geyser'),
 ('solar', 'cooker'),
 ('pressure', 'pan'),
 ('frying', 'pan'),
 ('tawa', 'pan'),
 ('kadai', 'pan'),
 ('mixer', 'jar'),
 ('blender', 'jar'),
 ('juice', 'jar'),
 ('spice', 'jar'),
 ('cookie', 'jar'),
 ('jam', 'jar'),
 ('pickle', 'jar'),
 ('glass', 'jar'),
 ('steel', 'glass'),
 ('copper', 'bottle'),
 ('plastic', 'bottle'),
 ('glass', 'bottle'),
 ('milk', 'bottle'),
 ('feeding', 'bottle'),
 ('hot', 'water'),
 ('cold', 'water'),
 ('drinking', 'water'),
 ('mineral', 'water'),
 ('soda', 'water'),
 ('rose', 'water'),
 ('lemon', 'water'),
 ('buttermilk', 'glass'),
 ('veg', 'biryani'),
 ('chicken', 'biryani'),
 ('mutton', 'biryani'),
 ('egg', 'biryani'),
 ('prawn', 'biryani'),
 ('fish', 'biryani'),
 ('hyderabadi', 'biryani'),
 ('masala', 'chai'),
 ('ginger', 'chai'),
 ('elaichi', 'chai'),
 ('tulsi', 'chai'),
 ('lemon', 'chai'),
 ('honey', 'lemon'),
 ('hot', 'chocolate'),
 ('cold', 'drink'),
 ('soft', 'drink'),
 ('energy', 'drink'),
 ('fruit', 'juice'),
 ('mixed', 'juice'),
 ('pineapple', 'juice'),
 ('watermelon', 'juice'),
 ('pomegranate', 'juice'),
 ('carrot', 'juice'),
 ('beetroot', 'juice'),
 ('sugarcane', 'juice'),
 ('butter', 'naan'),
 ('garlic', 'naan'),
 ('cheese', 'naan'),
 ('plain', 'naan'),
 ('tandoori', 'roti'),
 ('rumali', 'roti'),
 ('missi', 'roti'),
 ('bajra', 'roti'),
 ('jowar', 'roti'),
 ('makki', 'roti'),
 ('ragi', 'roti'),
 ('wheat', 'flour'),
 ('rice', 'flour'),
 ('besan', 'flour'),
 ('maida', 'flour'),
 ('atta', 'flour'),
 ('ragi', 'flour'),
 ('jowar', 'flour'),
 ('bajra', 'flour'),
 ('corn', 'flour'),
 ('oat', 'flour'),
 ('almond', 'flour'),
 ('coconut', 'flour'),
 ('soya', 'flour'),
 ('gram', 'flour'),
 ('urad', 'dal'),
 ('moong', 'dal'),
 ('masoor', 'dal'),
 ('toor', 'dal'),
 ('arhar', 'dal'),
 ('chana', 'dal'),
 ('kala', 'chana'),
 ('kabuli', 'chana'),
 ('rajma', 'curry'),
 ('chole', 'curry'),
 ('aloo', 'curry'),
 ('gobi', 'curry'),
 ('bhindi', 'curry'),
 ('baingan', 'curry'),
 ('karela', 'curry'),
 ('lauki', 'curry'),
 ('mushroom', 'curry'),
 ('paneer', 'curry'),
 ('soya', 'curry'),
 ('mixed', 'veg'),
 ('veg', 'curry'),
 ('veg', 'soup'),
 ('veg', 'salad'),
 ('fruit', 'salad'),
 ('onion', 'salad'),
 ('cucumber', 'salad'),
 ('tomato', 'salad'),
 ('sprout', 'salad'),
 ('chicken', 'salad'),
 ('egg', 'salad'),
 ('potato', 'salad'),
 ('pasta', 'salad'),
 ('greek', 'salad'),
 ('caesar', 'salad')]
LABELS = ['Outcome',
 'Theme',
 'Pillar',
 'Focus',
 'Area',
 'Domain',
 'Stream',
 'Pod',
 'Tribe',
 'Guild',
 'Circle',
 'Forum',
 'Panel',
 'Review',
 'Audit',
 'Inspection',
 'Survey',
 'Study',
 'Trial',
 'Experiment',
 'Prototype',
 'Demo',
 'Workshop',
 'Seminar',
 'Webinar',
 'Conference',
 'Summit',
 'Expo',
 'Fair',
 'Show',
 'Concert',
 'Play',
 'Opera',
 'Ballet',
 'Tournament',
 'League',
 'Cup',
 'Marathon',
 'Triathlon',
 'Course',
 'Curriculum',
 'Syllabus',
 'Lab',
 'Studio',
 'Clinic',
 'Camp',
 'Retreat',
 'Expedition',
 'Voyage',
 'Ferry',
 'Cruise',
 'Drive',
 'Ride',
 'Walk',
 'Hike',
 'Trek',
 'Climb',
 'Swim',
 'Dive',
 'Ski',
 'Surf',
 'Venue',
 'Hall',
 'Arena',
 'Stadium',
 'Theatre',
 'Cinema',
 'Gallery',
 'Library',
 'Museum',
 'School',
 'College',
 'Hospital',
 'Pharmacy',
 'Market',
 'Mall',
 'Shop',
 'Store',
 'Hotel',
 'Resort',
 'Hostel',
 'Lodge',
 'Cottage',
 'Villa',
 'Apartment',
 'House',
 'Flat',
 'Room',
 'Suite',
 'Cabin',
 'Tent']

# --- search: renamed places, continued ---------------------------------------

def test_renamed_place_aliases_continued():
    _pairs(PLACES)
    _single_term_prefilter(PLACES)
    # Rival readings stay out: a sail, a name, a bag and a
    # water commission's letters prove nothing about the
    # institutions that share them (P46/P49/P50 pins, kept
    # beside the new acronyms below), and a daylight-saving
    # abbreviation proves nothing about a science department.
    for query, doc in (
            ("sail boat harbour", "steel authority of india"),
            ("bel rang today", "bharat electronics circular"),
            ("gail called today", "gas authority of india"),
            ("cwc match today", "central water commission"),
            ("dst clock change", "department of science")):
        assert query_term_coverage(query, doc) < 1.0, (query, doc)


def test_food_transliterations_continued():
    _pairs(FOOD)
    _single_term_prefilter(FOOD)


def test_indian_acronyms_continued():
    _pairs([(f"{abbr} circular report", f"{phrase} circular report")
            for abbr, phrase in ACRONYMS])
    _single_term_prefilter(ACRONYMS)
    # A dropped PSU "Limited" still matches the acronym for
    # the bodies that already existed with it required, and
    # the centre/center and organisation/organization
    # spellings are the same body.
    _pairs([
        ("npcil circular",
         "nuclear power corporation of india circular"),
        ("krcl circular", "konkan railway corporation circular"),
        ("moil circular", "manganese ore india circular"),
        ("nalco circular", "national aluminium company circular"),
        ("nsdl circular",
         "national securities depository circular"),
        ("cdsl circular", "central depository services circular"),
        ("ncpor circular",
         "national center for polar and ocean research circular"),
        ("naco circular",
         "national aids control organization circular"),
        ("cdsco circular",
         "central drugs standard control organization circular"),
    ])


def test_space_compounds_continued():
    _pairs([("".join(parts), " ".join(parts))
            for parts in COMPOUNDS])
    _pairs([(" ".join(parts), "".join(parts))
            for parts in COMPOUNDS])
    _single_term_prefilter(
        [("".join(parts), " ".join(parts)) for parts in COMPOUNDS])


# --- extraction honesty: structured data --------------------------------------

def test_structured_legislation_anatomy_announcement_stated():
    law = _shell({
        "@type": "Legislation", "name": "Rain Act",
        "legislationIdentifier": "Act 12 of 2020",
        "legislationDate": "2020-03-01",
        "legislationJurisdiction": "India",
        "legislationType": "Act",
        "legislationLegalForce": "https://schema.org/InForce"})
    assert "Rain Act" in law and "Act 12 of 2020" in law
    assert "2020-03-01" in law and "India" in law
    assert "InForce" in law and "schema.org" not in law

    anatomy = _shell({
        "@type": "AnatomicalStructure", "name": "Pancreas",
        "bodyLocation": "Abdomen", "subStructure": "Islets"})
    assert "Pancreas" in anatomy and "Abdomen" in anatomy
    assert "Islets" in anatomy

    announcement = _shell({
        "@type": "SpecialAnnouncement", "name": "Flood Alert",
        "datePosted": "2026-12-17", "expires": "2026-12-20",
        "spatialCoverage": {"@type": "Place", "name": "Pune"}})
    assert "Flood Alert" in announcement
    assert "2026-12-17" in announcement
    assert "2026-12-20" in announcement and "Pune" in announcement


def test_structured_field_drops_stated():
    course = _shell({
        "@type": "Course", "name": "Monsoon Science",
        "provider": {"@type": "Organization",
                     "name": "Hill University"},
        "courseCode": "MS101", "numberOfCredits": 4,
        "financialAidEligible": "yes",
        "syllabusSections": "Week one clouds"})
    assert "Week one clouds" in course
    assert "financial" in course.casefold()

    business = _shell({
        "@type": "LocalBusiness", "name": "Hill Cafe",
        "address": {"@type": "PostalAddress",
                    "addressLocality": "Pune"},
        "telephone": "+91-98220-00000",
        "numberOfEmployees": 12, "slogan": "Hot chai daily"})
    assert "12" in business and "Hot chai daily" in business

    org = _shell({
        "@type": "Organization", "name": "Hill Works",
        "foundingDate": "2010-06-01",
        "founder": {"@type": "Person", "name": "Meera"},
        "taxID": "TAX123", "vatID": "VAT9"})
    assert "TAX123" in org and "VAT9" in org

    video = _shell({
        "@type": "VideoObject", "name": "Monsoon Video",
        "description": "Rain over hills", "duration": "PT3M20S",
        "uploadDate": "2026-08-01",
        "contentUrl": "https://example.com/v.mp4",
        "embedUrl": "https://example.com/embed/v",
        "creator": {"@type": "Person", "name": "Arjun"}})
    assert "https://example.com/embed/v" in video
    assert "Arjun" in video

    image = _shell({
        "@type": "ImageObject", "name": "Lake Photo",
        "contentUrl": "https://example.com/lake.jpg",
        "caption": "Lake at dawn",
        "creator": {"@type": "Person", "name": "Meera"},
        "datePublished": "2026-08-03",
        "license": "https://example.com/license",
        "creditText": "Meera Rao",
        "copyrightNotice": "Copyright Meera"})
    assert "Lake at dawn" in image
    assert "https://example.com/license" in image
    assert "Meera Rao" in image and "Copyright Meera" in image

    service = _shell({
        "@type": "Service", "name": "Plumbing Service",
        "provider": {"@type": "Organization",
                     "name": "Hill Repairs"},
        "serviceType": "Plumbing", "areaServed": "Pune",
        "category": "Home", "audience": "Homeowners",
        "termsOfService": "https://example.com/terms",
        "serviceOutput": "Fixed tap"})
    assert "Home" in service and "Homeowners" in service
    assert "https://example.com/terms" in service
    assert "Fixed tap" in service

    condition = _shell({
        "@type": "MedicalCondition", "name": "Diabetes",
        "alternateName": "Sugar disease",
        "signOrSymptom": "Thirst",
        "possibleTreatment": "Medicine",
        "associatedAnatomy": "Pancreas",
        "code": {"@type": "MedicalCode", "code": "E11",
                 "codingSystem": "ICD-10"}})
    assert "Sugar disease" in condition
    assert "Pancreas" in condition
    assert "E11" in condition and "ICD-10" in condition

    podcast = _shell({
        "@type": "PodcastSeries", "name": "Rain Podcast",
        "author": {"@type": "Person", "name": "Asha"},
        "webFeed": "https://example.com/feed.xml",
        "episode": {"@type": "PodcastEpisode",
                    "name": "First Rain", "episodeNumber": 1,
                    "duration": "PT20M",
                    "datePublished": "2026-11-01"}})
    assert "https://example.com/feed.xml" in podcast
    assert "First Rain" in podcast

    album = _shell({
        "@type": "MusicAlbum", "name": "Monsoon Songs",
        "byArtist": {"@type": "MusicGroup", "name": "Hill Band"},
        "numTracks": 8, "datePublished": "2026-07-01",
        "track": {"@type": "MusicRecording",
                  "name": "First Song", "duration": "PT3M",
                  "isrcCode": "ISRC123"}})
    assert "First Song" in album and "ISRC123" in album

    game = _shell({
        "@type": "Game", "name": "Rain Game",
        "numberOfPlayers": "2-4", "gamePlatform": "Board",
        "genre": "Strategy", "audience": "Family"})
    assert "Family" in game

    vehicle = _shell({
        "@type": "Vehicle", "name": "Hill Car",
        "brand": {"@type": "Brand", "name": "HillMotors"},
        "model": "RainX", "fuelType": "Petrol",
        "vehicleIdentificationNumber": "VIN123",
        "enginePower": "90 hp",
        "fuelConsumption": "18 kmpl"})
    assert "VIN123" in vehicle and "90 hp" in vehicle
    assert "18 kmpl" in vehicle

    flat = _shell({
        "@type": "Apartment", "name": "Lake Flat",
        "numberOfRooms": 3,
        "address": {"@type": "PostalAddress",
                    "addressLocality": "Pune"},
        "petsAllowed": "yes",
        "amenityFeature": "Lift, Parking"})
    assert "Lift, Parking" in flat
    assert "L, i, f, t" not in flat
    assert "pets" in flat.casefold()

    attraction = _shell({
        "@type": "TouristAttraction", "name": "Lake Fort",
        "address": {"@type": "PostalAddress",
                    "addressLocality": "Pune"},
        "openingHours": "Mo-Su 09:00-17:00",
        "isAccessibleForFree": "no",
        "touristType": "History lovers",
        "publicAccess": "yes"})
    assert "History lovers" in attraction
    assert "free" in attraction.casefold()
    assert "public" in attraction.casefold()

    museum = _shell({
        "@type": "Museum", "name": "Rain Museum",
        "address": {"@type": "PostalAddress",
                    "addressLocality": "Pune"},
        "openingHours": "Tu-Su 10:00-18:00",
        "isAccessibleForFree": "yes",
        "founder": {"@type": "Person", "name": "Meera"}})
    assert "Meera" in museum
    assert "free" in museum.casefold()

    library = _shell({
        "@type": "LibrarySystem", "name": "City Library",
        "address": {"@type": "PostalAddress",
                    "addressLocality": "Pune"},
        "openingHours": "Mo-Sa 08:00-20:00",
        "branch": "Lake Branch"})
    assert "Lake Branch" in library
    assert "08:00-20:00" in library

    school = _shell({
        "@type": "School", "name": "Hill School",
        "address": {"@type": "PostalAddress",
                    "addressLocality": "Pune"},
        "foundingDate": "1990-01-01",
        "numberOfStudents": 800,
        "principal": {"@type": "Person", "name": "Dr Rao"}})
    assert "800" in school and "Dr Rao" in school

    hospital = _shell({
        "@type": "Hospital", "name": "Hill Hospital",
        "address": {"@type": "PostalAddress",
                    "addressLocality": "Pune"},
        "medicalSpecialty": "Cardiology",
        "availableService": "Emergency",
        "openingHours": "Mo-Su 00:00-24:00",
        "isAcceptingNewPatients": "yes"})
    assert "Cardiology" in hospital and "Emergency" in hospital
    assert "patients" in hospital.casefold()

    airport = _shell({
        "@type": "Airport", "name": "Pune Airport",
        "iataCode": "PNQ", "icaoCode": "VAPO",
        "address": {"@type": "PostalAddress",
                    "addressLocality": "Pune"}})
    assert "PNQ" in airport and "VAPO" in airport

    bridge = _shell({
        "@type": "Bridge", "name": "Lake Bridge",
        "address": {"@type": "PostalAddress",
                    "addressLocality": "Pune"},
        "length": "500 m"})
    assert "500 m" in bridge


def test_name_only_and_chrome_structured_still_refused():
    # A name alone is a label, not content (P28 rule kept),
    # a private id+status shell stays refused (P41-P50 pin),
    # and a breadcrumb list is site chrome, not page content.
    for item in (
            {"@type": "Legislation", "name": "Rain Act"},
            {"@type": "Order", "orderNumber": "ORD99",
             "orderStatus":
                 "https://schema.org/OrderDelivered"},
            {"@type": "BreadcrumbList",
             "itemListElement": [
                 {"@type": "ListItem", "position": 1,
                  "name": "Home",
                  "item": "https://example.com/"},
                 {"@type": "ListItem", "position": 2,
                  "name": "Lakes",
                  "item": "https://example.com/lakes"}]}):
        try:
            _shell(item)
        except Exception:
            continue
        raise AssertionError(
            f"name/private/chrome shell was not refused: {item}")


# --- extraction honesty: metadata links ---------------------------------------

def test_metadata_icon_pingback_webmention_me_privacy_terms():
    result = _page(head=(
        '<link rel="icon" href="/favicon.ico">'
        '<link rel="apple-touch-icon" href="/touch.png">'
        '<link rel="pingback" href="/pingback">'
        '<link rel="webmention" href="/webmention">'
        '<link rel="me" href="https://social.example/@asha">'
        '<link rel="privacy-policy" href="/privacy">'
        '<link rel="terms-of-service" href="/terms">'
        '<link rel="stylesheet" href="/style.css">'
        '<link rel="preload" as="image" href="/hero.jpg">'
        '<link rel="preconnect" href="https://cdn.example.com">'))
    meta = result["metadata"]
    assert meta["icon_url"] == "https://example.com/favicon.ico"
    assert meta["apple_touch_icon_url"] == \
        "https://example.com/touch.png"
    assert meta["pingback_url"] == \
        "https://example.com/pingback"
    assert meta["webmention_url"] == \
        "https://example.com/webmention"
    assert meta["me_url"] == "https://social.example/@asha"
    assert meta["privacy_policy_url"] == \
        "https://example.com/privacy"
    assert meta["terms_of_service_url"] == \
        "https://example.com/terms"
    # Stylesheet/preload/preconnect are connection/rendering
    # hints, not published destinations, and stay out like
    # the P50 preconnect pin; nothing above was fetched.
    values = " ".join(
        str(value) for value in meta.values())
    assert "style.css" not in values
    assert "hero.jpg" not in values
    assert "cdn.example.com" not in values
    assert "monsoon arrived" in result["markdown"]


# --- extraction honesty: srcset / media / form / template ---------------------

def test_srcset_variants_stated_labelled_not_loaded():
    result = _page(body=(
        "<article><p>" + BODY + "</p>"
        "<picture>"
        "<source srcset='/wide.webp 1200w, /mid.webp 800w' "
        "media='(min-width: 900px)' type='image/webp'>"
        "<source srcset='/narrow.jpg 600w' "
        "media='(max-width: 899px)'>"
        "<img src='/fallback.jpg' "
        "srcset='/small.jpg 400w, /large.jpg 1600w' "
        "sizes='(max-width: 600px) 400px, 800px' "
        "alt='Lake view'></picture>"
        "<img src='/plain.jpg' "
        "srcset='/plain-2x.jpg 2x, /plain-3x.jpg 3x' "
        "alt='Plain'></article>"))
    markdown = result["markdown"]
    # The chosen variant still states as the image; every
    # other published variant and its media/type/size
    # condition states beside it, labelled, never loaded.
    assert "Lake view" in markdown
    for variant in ("wide.webp", "mid.webp", "narrow.jpg",
                    "small.jpg", "large.jpg", "plain-2x.jpg",
                    "plain-3x.jpg"):
        assert variant in markdown, variant
    assert "1200w" in markdown and "800w" in markdown
    assert "min-width: 900px" in markdown
    assert "image/webp" in markdown
    assert "max-width: 600px" in markdown


def test_audio_track_progress_meter_template_object_iframe():
    result = _page(body=(
        "<article><p>" + BODY + "</p>"
        "<audio controls><source src='/a.mp3' "
        "type='audio/mpeg'>"
        "<track kind='transcript' src='/t.txt' "
        "label='Rain transcript'>Fallback audio</audio>"
        "<form action='/save'>"
        "<progress value='70' max='100'>70%</progress>"
        "<meter value='0.6' min='0' max='1'>60%</meter>"
        "</form>"
        "<template><p>Template rain content</p></template>"
        "<object data='/doc.pdf' type='application/pdf'>"
        "<param name='page' value='3'>Fallback doc</object>"
        "<iframe title='Map frame' "
        "src='https://maps.example.com/embed' "
        "sandbox='allow-scripts' allow='geolocation' "
        "loading='lazy'></iframe>"
        "<img src='/lake.jpg' alt='Lake' width='800' "
        "height='600'>"
        "</article>"))
    markdown = result["markdown"]
    assert "Rain transcript" in markdown
    assert "/t.txt" in markdown
    assert "70%" in markdown and "60%" in markdown
    # A <template> is an inert blueprint, not published
    # page text: it stays out whole (the P20 ghost pin),
    # unlike a noscript fallback a no-JS reader sees.
    assert "Template rain content" not in markdown
    assert "page" in markdown and "3" in markdown
    assert "allow-scripts" in markdown
    assert "geolocation" in markdown
    assert "800" in markdown and "600" in markdown


def test_empty_shell_still_refused():
    # No JS rendering is faked: an empty mount shell with
    # only a JavaScript notice still refuses (P45-P50 pin).
    try:
        _page(body=(
            "<div id='root'></div>"
            "<noscript>Please enable JavaScript.</noscript>"))
    except Exception:
        return
    raise AssertionError("shell was not refused")


# --- chunk context -------------------------------------------------------------

def _entry_chunks(heading, lines, first_re):
    chunks = chunk_text(f"# {heading}\n\n" + "\n".join(lines))
    assert len(chunks) >= 2, heading
    for chunk in chunks:
        body = [line for line in chunk.splitlines()
                if line.strip() and not line.startswith("# ")]
        assert body and re.match(first_re, body[0]), \
            (heading, chunk[:300])


def test_labelled_entry_chunks_keep_entry():
    words = "monsoon rainfall over hills and river valley"
    for label in LABELS:
        _entry_chunks(
            "List",
            [f"{label} {i}: {words} entry number {i}"
             for i in range(1, 60)],
            rf"{label} \d+: ")


def test_letter_roman_and_abbreviated_entry_chunks():
    words = "monsoon rainfall over hills and river valley"
    _entry_chunks(
        "Items",
        [f"{chr(97 + i % 26)}. item {words} entry number {i}"
         for i in range(60)],
        r"[a-z]\. ")
    _entry_chunks(
        "Items",
        [f"{chr(97 + i % 26)}) item {words} entry number {i}"
         for i in range(60)],
        r"[a-z]\) ")
    roman = ["i", "ii", "iii", "iv", "v",
             "vi", "vii", "viii", "ix", "x"]
    _entry_chunks(
        "Items",
        [f"{roman[i % 10]}. item {words} entry number {i}"
         for i in range(60)],
        r"(?:i|ii|iii|iv|v|vi|vii|viii|ix|x)\. ")
    _entry_chunks(
        "Items",
        [f"({roman[i % 10]}) item {words} entry number {i}"
         for i in range(60)],
        r"\((?:i|ii|iii|iv|v|vi|vii|viii|ix|x)\) ")
    _entry_chunks(
        "Items",
        [f"{chr(65 + i % 26)}. item {words} entry number {i}"
         for i in range(60)],
        r"[A-Z]\. ")
    _entry_chunks(
        "Items",
        [f"[{chr(97 + i % 26)}] item {words} entry number {i}"
         for i in range(60)],
        r"\[[a-z]\] ")
    _entry_chunks(
        "Items",
        [f"({chr(97 + i % 26)}) item {words} entry number {i}"
         for i in range(60)],
        r"\([a-z]\) ")
    _entry_chunks(
        "Items",
        [f"{i}: item {words} entry number {i}"
         for i in range(1, 60)],
        r"\d+: ")
    _entry_chunks(
        "Items",
        [f"{i} - item {words} entry number {i}"
         for i in range(1, 60)],
        r"\d+ - ")
    upper_roman = [r.upper() for r in roman]
    for label in ("Section", "Chapter", "Part", "Act", "Book"):
        _entry_chunks(
            "List",
            [f"{label} {upper_roman[i % 10]} topic {words} "
             f"entry number {i}" for i in range(60)],
            rf"{label} (?:I|II|III|IV|V|VI|VII|VIII|IX|X) ")
    _entry_chunks(
        "Appendix",
        [f"Appendix {chr(65 + i % 26)} topic {words} "
         f"entry number {i}" for i in range(60)],
        r"Appendix [A-Z] ")
    for abbrev in ("Fig.", "Eq.", "No.", "Ref.", "Sec."):
        _entry_chunks(
            "List",
            [f"{abbrev} {i} entry {words} number {i}"
             for i in range(1, 60)],
            rf"{re.escape(abbrev)} \d+ ")
    _entry_chunks(
        "Sessions",
        [f"{9 + i % 9}:00-{10 + i % 9}:00 session {words} "
         f"entry {i}" for i in range(60)],
        r"\d+:\d+-\d+:\d+ ")


# --- citation folding ----------------------------------------------------------

def test_citation_folding_new_families():
    cases = [
        ("sanchi stupa road", "sanchee stupa road today"),
        ("ujjain temple road", "oojein temple road today"),
        ("raipur market road", "rypoor market road today"),
        ("thane station road", "tanna station road today"),
        ("vijayawada river bridge",
         "bezawada river bridge today"),
        ("ahmedabad textile market",
         "ahmadabad textile market today"),
        ("karachi harbour wall", "kurrachee harbour wall today"),
        ("faisalabad market road", "lyallpur market road today"),
        ("hochiminh river market", "saigon river market today"),
        ("khichuri plate bowl", "khichudi plate bowl today"),
        ("chapati plate bowl", "chapathi plate bowl today"),
        ("laddu sweet box", "ladoo sweet box today"),
        ("ghee jar kitchen", "ghi jar kitchen today"),
        ("nimbu glass water", "neembu glass water today"),
        ("roti plate bowl", "rotti plate bowl today"),
        ("samosa plate snack", "samosaa plate snack today"),
        ("dicgc circular",
         "deposit insurance and credit guarantee corporation "
         "circular report today"),
        ("pgcil circular",
         "power grid corporation of india circular report "
         "today"),
        ("dbt circular",
         "direct benefit transfer circular report today"),
        ("npcil circular",
         "nuclear power corporation of india circular report "
         "today"),
        ("schoolshoes shelf shop", "school shoes shelf shop today"),
        ("hotwater bottle kitchen",
         "hot water bottle kitchen today"),
        ("chickenbiryani plate bowl",
         "chicken biryani plate bowl today"),
        ("masalachai cup sweet", "masala chai cup sweet today"),
        ("wheatflour bag kitchen", "wheat flour bag kitchen today"),
        ("uraddal bowl kitchen", "urad dal bowl kitchen today"),
        ("fruitsalad bowl sweet", "fruit salad bowl sweet today"),
    ]
    for quote, source in cases:
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert result["valid"], (quote, source, result)
        assert result["citations"][0]["match"] == "normalized", (
            quote, source)
    for quote, source in (
            ("city of sanchi river", "city of sanchix river today"),
            ("deposit insurance circular",
             "export credit guarantee circular today"),
            ("direct benefit transfer circular",
             "department of biotechnology circular today")):
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert not result["valid"], (quote, source)
