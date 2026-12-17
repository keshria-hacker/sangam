"""P49-DOCS-EXTRACT: renamed places continued (Strassburg/
Mayence/Louvain/Doornik/Luxemburg/Padova/Mantova/Siracusa/
Ragusa/Zara/Fiume/Pola/Trst/Cilli/Kaschau/Debreczin/Kronstadt/
Hermannstadt/Nagyvarad/Sofija/Rustchuk/Widdin/Monastir/Durazzo/
Scutari/Kerkyra/Rodos/Kriti/Patra/Hania/Iraklio/Lefkosia/
Adrianople/Erzerum/Antep/Halab/Dimashq/Basrah/Arbil/Kerbala/
Esfahan/Tabreez/Meshed/Ghom/Ahwaz/Jellalabad/Peshawur/Karachee/
Mooltan/Sealkote/Silhet/Pokhra/Moulmein/Bassein/Akyab/Ayuthaya/
Tourane/Viangchan/Pinang/Melaka/Ujungpandang/Kharbin/Urumchi/
Chengtu/Sian/Loyang/Tsinan/Hangchow/Soochow/Ningpo/Wenchow/
Hofei/Chengchow/Taihoku/Takao/Taichu/Chonju/Ulanbator/
Nursultan/Chimkent/Aktyubinsk/Zhambyl/Semipalatinsk/Guryev/
Kustanay/Tashkend/Samarqand/Bokhara/Andizhan/Ferghana/
Leninabad/Ashkhabad/Charjou/Baki/Gandzha/Sumgait/Batum/
Leninakan/Kirovakan/Homyel/Vitsyebsk/Hrodna/Mahilyow/
Zaporozhye/Nikolayev/Chernigov/Cherkassy/Zhitomir/Rovno/
Ternopol/Uzhgorod/Kirovograd/Khmelnitsky/Vinnitsa/
Novonikolaevsk/Sverdlovsk/Kuibyshev/Molotov/Ustinov/Simbirsk/
Petrovsk/Chkalov/Stalinsk/Vyatka/Kalinin/Archangel/Oryol/
Ordzhonikidze/Groznyy, African old names and old Indian
spellings), food transliterations, Indian everyday acronyms
(transport/metro/electricity/research/defence bodies) and
joined/spaced compounds; noscript fallback, figure non-image
content and inline dialog extraction honesty; labelled-entry
and bank-statement chunk context; citation folding for the
new families (normalized, never exact).

Failing-first probes on base b56999b0: every place/food/
acronym/compound pair below scored with the variant term
unmatched (coverage 0.5) and a single-term prefilter clause
did not spell the document form. A real noscript fallback
beside article text, a figure table beside its image, and an
open dialog in inline context were dropped/unlabelled.
Initiative/workstream/portfolio and the other labelled lists
below, and 1/1/2026 / Jan 1st 2026 / 2026 Jan 01 bank lines,
split mid-entry. No JS rendering is faked: noscript text is
the page's own published fallback, labelled as such, and a
JavaScript-enable notice still stays out.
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


# --- search: renamed places, continued ---------------------------------------

def test_renamed_place_aliases_continued():
    places = [('strasbourg', 'strassburg'),
 ('mainz', 'mayence'),
 ('leuven', 'louvain'),
 ('tournai', 'doornik'),
 ('luxembourg', 'luxemburg'),
 ('padua', 'padova'),
 ('mantua', 'mantova'),
 ('syracuse', 'siracusa'),
 ('dubrovnik', 'ragusa'),
 ('zadar', 'zara'),
 ('rijeka', 'fiume'),
 ('pula', 'pola'),
 ('trieste', 'trst'),
 ('celje', 'cilli'),
 ('kosice', 'kaschau'),
 ('debrecen', 'debreczin'),
 ('brasov', 'kronstadt'),
 ('sibiu', 'hermannstadt'),
 ('oradea', 'nagyvarad'),
 ('sofia', 'sofija'),
 ('ruse', 'rustchuk'),
 ('vidin', 'widdin'),
 ('bitola', 'monastir'),
 ('durres', 'durazzo'),
 ('shkoder', 'scutari'),
 ('corfu', 'kerkyra'),
 ('rhodes', 'rodos'),
 ('crete', 'kriti'),
 ('patras', 'patra'),
 ('chania', 'hania'),
 ('heraklion', 'iraklio'),
 ('nicosia', 'lefkosia'),
 ('edirne', 'adrianople'),
 ('erzurum', 'erzerum'),
 ('gaziantep', 'antep'),
 ('aleppo', 'halab'),
 ('damascus', 'dimashq'),
 ('basra', 'basrah'),
 ('erbil', 'arbil'),
 ('karbala', 'kerbala'),
 ('isfahan', 'esfahan'),
 ('tabriz', 'tabreez'),
 ('mashhad', 'meshed'),
 ('qom', 'ghom'),
 ('ahvaz', 'ahwaz'),
 ('jalalabad', 'jellalabad'),
 ('peshawar', 'peshawur'),
 ('karachi', 'karachee'),
 ('multan', 'mooltan'),
 ('sialkot', 'sealkote'),
 ('sylhet', 'silhet'),
 ('pokhara', 'pokhra'),
 ('mawlamyine', 'moulmein'),
 ('pathein', 'bassein'),
 ('sittwe', 'akyab'),
 ('ayutthaya', 'ayuthaya'),
 ('danang', 'tourane'),
 ('vientiane', 'viangchan'),
 ('penang', 'pinang'),
 ('malacca', 'melaka'),
 ('makassar', 'ujungpandang'),
 ('harbin', 'kharbin'),
 ('urumqi', 'urumchi'),
 ('chengdu', 'chengtu'),
 ('xian', 'sian'),
 ('luoyang', 'loyang'),
 ('jinan', 'tsinan'),
 ('hangzhou', 'hangchow'),
 ('suzhou', 'soochow'),
 ('ningbo', 'ningpo'),
 ('wenzhou', 'wenchow'),
 ('hefei', 'hofei'),
 ('zhengzhou', 'chengchow'),
 ('taipei', 'taihoku'),
 ('kaohsiung', 'takao'),
 ('taichung', 'taichu'),
 ('jeonju', 'chonju'),
 ('ulaanbaatar', 'ulanbator'),
 ('astana', 'nursultan'),
 ('shymkent', 'chimkent'),
 ('aktobe', 'aktyubinsk'),
 ('taraz', 'zhambyl'),
 ('semey', 'semipalatinsk'),
 ('atyrau', 'guryev'),
 ('kostanay', 'kustanay'),
 ('tashkent', 'tashkend'),
 ('samarkand', 'samarqand'),
 ('bukhara', 'bokhara'),
 ('andijan', 'andizhan'),
 ('fergana', 'ferghana'),
 ('khujand', 'leninabad'),
 ('asgabat', 'ashkhabad'),
 ('turkmenabat', 'charjou'),
 ('baku', 'baki'),
 ('ganja', 'gandzha'),
 ('sumqayit', 'sumgait'),
 ('batumi', 'batum'),
 ('gyumri', 'leninakan'),
 ('vanadzor', 'kirovakan'),
 ('gomel', 'homyel'),
 ('vitebsk', 'vitsyebsk'),
 ('grodno', 'hrodna'),
 ('mogilev', 'mahilyow'),
 ('zaporizhzhia', 'zaporozhye'),
 ('mykolaiv', 'nikolayev'),
 ('chernihiv', 'chernigov'),
 ('cherkasy', 'cherkassy'),
 ('zhytomyr', 'zhitomir'),
 ('rivne', 'rovno'),
 ('ternopil', 'ternopol'),
 ('uzhhorod', 'uzhgorod'),
 ('kropyvnytskyi', 'kirovograd'),
 ('khmelnytskyi', 'khmelnitsky'),
 ('vinnytsia', 'vinnitsa'),
 ('novosibirsk', 'novonikolaevsk'),
 ('yekaterinburg', 'sverdlovsk'),
 ('samara', 'kuibyshev'),
 ('perm', 'molotov'),
 ('izhevsk', 'ustinov'),
 ('ulyanovsk', 'simbirsk'),
 ('makhachkala', 'petrovsk'),
 ('orenburg', 'chkalov'),
 ('novokuznetsk', 'stalinsk'),
 ('kirov', 'vyatka'),
 ('tver', 'kalinin'),
 ('arkhangelsk', 'archangel'),
 ('orel', 'oryol'),
 ('vladikavkaz', 'ordzhonikidze'),
 ('grozny', 'groznyy'),
 ('aswan', 'assuan'),
 ('ismailia', 'ismailiya'),
 ('mansoura', 'mansura'),
 ('khartoum', 'khartum'),
 ('hargeisa', 'hargeysa'),
 ('kismayo', 'kismaayo'),
 ('livingstone', 'maramba'),
 ('mutare', 'umtali'),
 ('gweru', 'gwelo'),
 ('kwekwe', 'quekwe'),
 ('toamasina', 'tamatave'),
 ('mahajanga', 'majunga'),
 ('luanda', 'loanda'),
 ('windhoek', 'windhuk'),
 ('kumasi', 'coomassie'),
 ('timbuktu', 'tombouctou'),
 ('ndjamena', 'fortlamy'),
 ('algiers', 'alger'),
 ('oran', 'wahran'),
 ('constantine', 'qacentina'),
 ('sousse', 'susa'),
 ('kairouan', 'qayrawan'),
 ('bizerte', 'bizerta'),
 ('tripoli', 'tarabulus'),
 ('benghazi', 'bengasi'),
 ('misrata', 'misurata'),
 ('tobruk', 'tobruch'),
 ('marrakech', 'marrakesh'),
 ('fes', 'fez'),
 ('tangier', 'tanja'),
 ('meknes', 'meknas'),
 ('tetouan', 'tetuan'),
 ('laayoune', 'elaiun'),
 ('cusco', 'cuzco'),
 ('bukavu', 'costermansville'),
 ('kananga', 'luluabourg'),
 ('rishikesh', 'hrishikesh'),
 ('fatehpur', 'futtehpore'),
 ('mainpuri', 'mynpooree'),
 ('hathras', 'hatras'),
 ('ghaziabad', 'gaziabad'),
 ('sultanpur', 'sooltanpore'),
 ('pratapgarh', 'partabgarh'),
 ('raebareli', 'raibareli'),
 ('balrampur', 'bulrampore'),
 ('basti', 'bustee'),
 ('deoria', 'deorea'),
 ('azamgarh', 'azimgarh'),
 ('ghazipur', 'gazeepore'),
 ('mirzapur', 'mirzapoor'),
 ('kaushambi', 'kosambi')]
    _pairs([(f"{modern} river town", f"{old} river town")
            for modern, old in places])
    _single_term_prefilter(places)


# --- search: food transliterations and compounds -----------------------------

def test_food_transliterations():
    foods = [('pesarattu', 'pesarat'),
 ('chakkuli', 'chukkuli'),
 ('masur', 'masoor'),
 ('chawli', 'chowli'),
 ('lobia', 'lobiya'),
 ('val', 'vaal'),
 ('harbhara', 'hurbhara'),
 ('vatana', 'vutana'),
 ('shrikhand', 'shreekhand'),
 ('basundi', 'basundee'),
 ('kulfi', 'kulfee'),
 ('kalakand', 'kalakund'),
 ('mathri', 'mathree'),
 ('farsan', 'farsun'),
 ('khaman', 'khumun'),
 ('chikki', 'chikkee'),
 ('revdi', 'revdee'),
 ('patisha', 'patisa'),
 ('karanji', 'karanjee'),
 ('ragi', 'ragee'),
 ('nachni', 'nuchnee'),
 ('kangni', 'kungnee'),
 ('rajgira', 'rajgeera'),
 ('singhara', 'singhura'),
 ('sabudana', 'saboodana'),
 ('chura', 'choora'),
 ('bhakri', 'bhakree'),
 ('bhatura', 'bhatoora'),
 ('dabeli', 'dabelee'),
 ('yomari', 'yomaree'),
 ('chatamari', 'chatamaree'),
 ('kwati', 'kwatee'),
 ('sukuti', 'sukutee'),
 ('haleem', 'halim'),
 ('kaleji', 'kalejee'),
 ('boti', 'botee'),
 ('kalmi', 'kulmee'),
 ('tangdi', 'tungdee'),
 ('reshmi', 'reshmee'),
 ('hariyali', 'hariyalee'),
 ('afghani', 'afghanee'),
 ('kolambi', 'kolambee'),
 ('machli', 'machlee'),
 ('singhi', 'singhee'),
 ('puti', 'putee'),
 ('kachki', 'kachkee'),
 ('akuri', 'akoori'),
 ('malido', 'maleedo'),
 ('sadya', 'sadhya'),
 ('pachadi', 'pachchadi'),
 ('kichadi', 'khichadi'),
 ('pulissery', 'pulisseree'),
 ('rasam', 'rasum'),
 ('payasam', 'payusum'),
 ('ghugni', 'ghugnee'),
 ('makuni', 'makunee'),
 ('farali', 'faralee'),
 ('khichu', 'khichoo'),
 ('modak', 'modaka'),
 ('satori', 'satoree'),
 ('khaproli', 'khaprolee'),
 ('amboli', 'ambolee'),
 ('obbattu', 'obattu'),
 ('pootharekulu', 'putharekulu'),
 ('ariselu', 'arisa'),
 ('sunnundalu', 'sunnunda'),
 ('bobbatlu', 'bobattu'),
 ('bakshalu', 'baksham'),
 ('seeyam', 'suyyam'),
 ('pongal', 'pongala'),
 ('sakkarai', 'sakkara'),
 ('bajji', 'bajjee'),
 ('omapodi', 'omapodee'),
 ('toor', 'tur'),
 ('paneer', 'panir'),
 ('soanpapdi', 'sonpapdi'),
 ('chakli', 'chuklee')]
    _pairs([(f"{modern} plate bowl", f"{old} plate bowl")
            for modern, old in foods])
    _single_term_prefilter(foods)


def test_joined_spaced_compounds():
    compounds = ['misal|pav',
 'medu|vada',
 'masala|vada',
 'dahi|vada',
 'sambar|vada',
 'aloo|bonda',
 'bread|pakoda',
 'paneer|pakoda',
 'chicken|pakoda',
 'fish|pakoda',
 'egg|pakoda',
 'onion|pakoda',
 'palak|pakoda',
 'gobi|manchurian',
 'paneer|manchurian',
 'chicken|manchurian',
 'veg|manchurian',
 'manchow|soup',
 'tomato|soup',
 'mushroom|soup',
 'chicken|soup',
 'mutton|soup',
 'sweetcorn|soup',
 'lemon|rasam',
 'pepper|rasam',
 'garlic|rasam',
 'tomato|rasam',
 'jeera|rasam',
 'ginger|rasam',
 'sev|puri',
 'dahi|puri',
 'aloo|tikki',
 'samosa|chaat',
 'papdi|chaat',
 'raj|kachori',
 'bedmi|puri',
 'chole|kulche',
 'besan|chilla',
 'rava|chilla',
 'paneer|chilla',
 'litti|chokha',
 'sattu|paratha',
 'aloo|bhujia',
 'coconut|laddu',
 'rava|laddu',
 'sev|khamani',
 'usal|pav',
 'sabudana|khichdi',
 'sabudana|vada',
 'coconut|barfi',
 'kaju|katli',
 'kaju|roll',
 'pista|roll',
 'chocolate|barfi',
 'pista|barfi',
 'besan|burfi',
 'god|poli',
 'naral|poli',
 'til|poli',
 'neer|dosa',
 'kori|rotti',
 'akki|rotti',
 'ragi|mudde',
 'masala|dosa',
 'set|dosa',
 'rava|dosa',
 'onion|dosa',
 'paper|dosa',
 'thatte|idli',
 'button|idli',
 'mini|idli',
 'sambar|idli',
 'idli|vada',
 'mirchi|bajji',
 'aloo|bajji',
 'onion|bajji',
 'bread|bajji',
 'paneer|bajji',
 'chicken|bajji',
 'fish|bajji',
 'egg|bajji',
 'gobi|bajji',
 'potato|bajji',
 'water|bottle',
 'school|bag',
 'laptop|bag',
 'hand|bag',
 'key|ring',
 'door|lock',
 'pad|lock',
 'main|gate',
 'front|door',
 'back|door',
 'living|room',
 'dining|room',
 'drawing|room',
 'bus|stop',
 'railway|station',
 'police|station',
 'fire|station',
 'post|office',
 'head|office',
 'branch|office',
 'home|office',
 'tool|kit',
 'sewing|kit',
 'makeup|kit',
 'travel|kit',
 'emergency|kit',
 'cricket|kit',
 'skin|care',
 'hair|care',
 'nail|care',
 'body|care',
 'oral|care',
 'eye|care',
 'foot|care',
 'hand|care',
 'face|care', 'neuro|sciences']
    _pairs([(f"{c.replace('|', '')} shelf home",
             f"{c.replace('|', ' ')} shelf home")
            for c in compounds])
    _single_term_prefilter(
        [(c.replace("|", ""), c.replace("|", " "))
         for c in compounds])
    _single_term_prefilter(
        [(c.replace("|", " "), c.replace("|", ""))
         for c in compounds])


# --- search: Indian everyday acronyms ----------------------------------------

def test_indian_everyday_acronyms():
    acronyms = [('cisce', 'council for the indian school certificate examinations'),
 ('nata', 'national aptitude test in architecture'),
 ('pfc', 'power finance corporation limited'),
 ('cpwd', 'central public works department'),
 ('nbcc', 'national buildings construction corporation limited'),
 ('beml', 'bharat earth movers limited'),
 ('moil', 'manganese ore india limited'),
 ('aai', 'airports authority of india'),
 ('sjvn', 'satluj jal vidyut nigam limited'),
 ('thdc', 'tehri hydro development corporation limited'),
 ('neepco', 'north eastern electric power corporation limited'),
 ('igcar', 'indira gandhi centre for atomic research'),
 ('rrcat', 'raja ramanna centre for advanced technology'),
 ('vecc', 'variable energy cyclotron centre'),
 ('hwb', 'heavy water board'),
 ('aerb', 'atomic energy regulatory board'),
 ('nimhans', 'national institute of mental health and neurosciences'),
 ('sgpgi', 'sanjay gandhi postgraduate institute of medical sciences'),
 ('ncdc', 'national centre for disease control'),
 ('niv', 'national institute of virology'),
 ('gic', 'general insurance corporation of india'),
 ('hmrl', 'hyderabad metro rail limited'),
 ('mmrc', 'mumbai metro rail corporation limited'),
 ('nmrc', 'noida metro rail corporation limited'),
 ('upmrc', 'uttar pradesh metro rail corporation limited'),
 ('jmrc', 'jaipur metro rail corporation limited'),
 ('gmrc', 'gujarat metro rail corporation limited'),
 ('bmtc', 'bangalore metropolitan transport corporation'),
 ('dtc', 'delhi transport corporation'),
 ('msrtc', 'maharashtra state road transport corporation'),
 ('gsrtc', 'gujarat state road transport corporation'),
 ('rsrtc', 'rajasthan state road transport corporation'),
 ('hrtc', 'himachal road transport corporation'),
 ('upsrtc', 'uttar pradesh state road transport corporation'),
 ('tnstc', 'tamil nadu state transport corporation'),
 ('apsrtc', 'andhra pradesh state road transport corporation'),
 ('tsrtc', 'telangana state road transport corporation'),
 ('osrtc', 'odisha state road transport corporation'),
 ('astc', 'assam state transport corporation'),
 ('prtc', 'pepsu road transport corporation'),
 ('pmpml', 'pune mahanagar parivahan mahamandal limited'),
 ('amts', 'ahmedabad municipal transport service'),
 ('bescom', 'bangalore electricity supply company limited'),
 ('mescom', 'mangalore electricity supply company limited'),
 ('hescom', 'hubli electricity supply company limited'),
 ('gescom', 'gulbarga electricity supply company limited'),
 ('cescom', 'chamundeshwari electricity supply corporation limited'),
 ('tangedco',
  'tamil nadu generation and distribution corporation limited'),
 ('msedcl',
  'maharashtra state electricity distribution company limited'),
 ('uppcl', 'uttar pradesh power corporation limited'),
 ('kseb', 'kerala state electricity board limited'),
 ('apdcl', 'assam power distribution company limited'),
 ('cesc', 'calcutta electric supply corporation limited'),
 ('bses', 'bombay suburban electric supply limited'),
 ('niser', 'national institute of science education and research'),
 ('iucaa', 'inter university centre for astronomy and astrophysics'),
 ('hbcse', 'homi bhabha centre for science education'),
 ('nbri', 'national botanical research institute'),
 ('cimap', 'central institute of medicinal and aromatic plants'),
 ('neeri', 'national environmental engineering research institute'),
 ('nio', 'national institute of oceanography'),
 ('igib', 'institute of genomics and integrative biology'),
 ('imtech', 'institute of microbial technology'),
 ('ihbt', 'institute of himalayan bioresource technology'),
 ('iicb', 'indian institute of chemical biology'),
 ('iict', 'indian institute of chemical technology'),
 ('iip', 'indian institute of petroleum'),
 ('immt', 'institute of minerals and materials technology'),
 ('nml', 'national metallurgical laboratory'),
 ('cgcri', 'central glass and ceramic research institute'),
 ('ceeri', 'central electronics engineering research institute'),
 ('csio', 'central scientific instruments organisation'),
 ('cmeri', 'central mechanical engineering research institute'),
 ('ncl', 'national chemical laboratory'),
 ('nal', 'national aerospace laboratories'),
 ('dlrl', 'defence electronics research laboratory'),
 ('drde', 'defence research and development establishment'),
 ('irde', 'instruments research and development establishment'),
 ('npol', 'naval physical and oceanographic laboratory'),
 ('rci', 'research centre imarat'),
 ('sspl', 'solid state physics laboratory'),
 ('vrde', 'vehicles research and development establishment'),
 ('hemrl', 'high energy materials research laboratory'),
 ('gtre', 'gas turbine research establishment'),
 ('dfrl', 'defence food research laboratory'),
 ('inmas', 'institute of nuclear medicine and allied sciences'),
 ('pxe', 'proof and experimental establishment'),
 ('tbrl', 'terminal ballistics research laboratory')]
    _pairs([(f"{abbr} circular report", f"{phrase} circular report")
            for abbr, phrase in acronyms])
    _single_term_prefilter(acronyms)
    # Rival readings stay out: a sail, the best, a deal, a
    # dare, a bro and a record abbreviation prove nothing
    # about the institutions that share their letters.
    for query, doc in (
            ("sail boat harbour", "steel authority of india limited"),
            ("best price offer", "brihanmumbai electric supply"),
            ("deal signed today", "defence electronics applications"),
            ("dare accepted today", "defence avionics research"),
            ("bro called today", "border roads organisation")):
        assert query_term_coverage(query, doc) < 1.0, (query, doc)


# --- extraction honesty: noscript / figure / dialog --------------------------

def test_noscript_fallback_beside_article_is_labelled():
    result = _page(body=(
        "<article><p>" + BODY + "</p>"
        "<noscript><p>Enable scripts to see the timetable "
        "chart. The printed timetable lists June trains at "
        "six and nine in the morning.</p></noscript>"
        "</article>"))
    markdown = result["markdown"]
    assert "printed timetable lists June trains" in markdown
    assert "No-JavaScript fallback" in markdown
    # The enable-JavaScript notice itself is chrome, not
    # content, and stays out (P24 shell rule kept).
    assert "Enable scripts" not in markdown


def test_noscript_js_notice_only_stays_out():
    result = _page(body=(
        "<article><p>" + BODY + "</p>"
        "<noscript><p>Please enable JavaScript to run "
        "this app.</p></noscript></article>"))
    assert "enable JavaScript" not in result["markdown"]
    assert "No-JavaScript fallback" not in result["markdown"]


def test_figure_table_beside_image_is_kept():
    result = _page(body=(
        "<article><p>" + BODY + "</p>"
        "<figure><img src='/x.png' alt='Rain chart'>"
        "<table><tr><th>Month</th><th>Rain</th></tr>"
        "<tr><td>June</td><td>210 mm</td></tr></table>"
        "<figcaption>Rain by month</figcaption></figure>"
        "</article>"))
    markdown = result["markdown"]
    assert "![Rain chart]" in markdown
    assert "June" in markdown and "210 mm" in markdown
    assert "*Rain by month*" in markdown


def test_inline_open_dialog_is_labelled_closed_stays_out():
    result = _page(body=(
        "<article><p>" + BODY + "</p>"
        "<p>See <dialog open><span>Dialog note text "
        "here.</span></dialog> end.</p>"
        "<p>Hidden <dialog><span>Closed dialog secret."
        "</span></dialog> end.</p></article>"))
    markdown = result["markdown"]
    assert "Dialog (open)" in markdown
    assert "Dialog note text" in markdown
    assert "Closed dialog secret" not in markdown


def test_empty_shell_still_refused():
    # No JS rendering is faked: an empty mount shell with
    # only a JavaScript notice still refuses (P45/P46 pin).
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
                if line.strip() and not line.startswith("#")]
        assert body and re.match(first_re, body[0]), \
            (heading, chunk[:300])


def test_labelled_entry_chunks_keep_entry():
    words = "monsoon rainfall over hills and river valley"
    labels = ['Initiative',
 'Workstream',
 'Portfolio',
 'Backlog',
 'Roadmap',
 'Timeline',
 'Calendar',
 'Agenda',
 'Minutes',
 'Action',
 'Decision',
 'Risk',
 'Dependency',
 'Assumption',
 'Constraint',
 'Scope',
 'Budget',
 'Cost',
 'Estimate',
 'Forecast',
 'Actual',
 'Variance',
 'Revenue',
 'Expense',
 'Profit',
 'Loss',
 'Margin',
 'Growth',
 'Retention',
 'Churn',
 'Conversion',
 'Engagement',
 'Traffic',
 'Visitor',
 'Client',
 'Vendor',
 'Supplier',
 'Partner',
 'Stakeholder',
 'Sponsor',
 'Owner',
 'Manager',
 'Leader',
 'Member',
 'Participant',
 'Attendee',
 'Speaker',
 'Panelist',
 'Moderator',
 'Organizer',
 'Volunteer',
 'Guest',
 'Host',
 'Judge',
 'Referee',
 'Umpire',
 'Coach',
 'Player',
 'Captain',
 'Athlete',
 'Runner',
 'Swimmer',
 'Cyclist',
 'Boxer',
 'Wrestler',
 'Gymnast',
 'Skater',
 'Skier',
 'Surfer',
 'Diver',
 'Climber',
 'Hiker',
 'Camper',
 'Fisher',
 'Hunter',
 'Farmer',
 'Gardener',
 'Cook',
 'Chef',
 'Baker',
 'Waiter',
 'Barista',
 'Cashier',
 'Clerk',
 'Officer',
 'Inspector',
 'Auditor',
 'Accountant',
 'Engineer',
 'Architect',
 'Designer',
 'Developer',
 'Tester',
 'Analyst',
 'Consultant',
 'Advisor',
 'Lawyer',
 'Doctor',
 'Nurse',
 'Teacher',
 'Student',
 'Principal',
 'Professor',
 'Lecturer',
 'Scholar',
 'Researcher',
 'Scientist',
 'Artist',
 'Musician',
 'Singer',
 'Dancer',
 'Actor',
 'Director',
 'Producer',
 'Writer',
 'Author',
 'Editor',
 'Publisher',
 'Journalist',
 'Reporter',
 'Photographer',
 'Animator',
 'Illustrator',
 'Painter',
 'Sculptor',
 'Potter',
 'Weaver',
 'Tailor',
 'Carpenter',
 'Plumber',
 'Electrician',
 'Mechanic',
 'Technician',
 'Operator',
 'Driver',
 'Pilot',
 'Sailor',
 'Soldier',
 'Guard']
    for label in labels:
        _entry_chunks(
            "List",
            [f"{label} {i}: {words} entry number {i}"
             for i in range(1, 60)],
            rf"{label} \d+: ")
    for stamp, pattern in (
            ("1/1/2026", r"1/1/2026 "),
            ("Jan 1st 2026", r"Jan 1st 2026 "),
            ("January 1st, 2026", r"January 1st, 2026 "),
            ("2026 Jan 01", r"2026 Jan 01 "),
            ("Thu, 01 Jan 2026", r"Thu, 01 Jan 2026 ")):
        _entry_chunks(
            "Statement",
            [f"{stamp} UPI payment {words} "
             f"amount {100 + i} balance {5000 + i}"
             for i in range(60)], pattern)


# --- citation folding ----------------------------------------------------------

def test_citation_folding_new_families():
    cases = [
        ("strasbourg river town", "strassburg river town today"),
        ("dubrovnik harbour wall", "ragusa harbour wall today"),
        ("taipei station road", "taihoku station road today"),
        ("astana winter road", "nursultan winter road today"),
        ("yekaterinburg station road",
         "sverdlovsk station road today"),
        ("kumasi market road", "coomassie market road today"),
        ("timbuktu desert road", "tombouctou desert road today"),
        ("marrakech market square", "marrakesh market square today"),
        ("pesarattu plate bowl", "pesarat plate bowl today"),
        ("shrikhand bowl sweet", "shreekhand bowl sweet today"),
        ("sabudana bowl fasting", "saboodana bowl fasting today"),
        ("haleem bowl winter", "halim bowl winter today"),
        ("rasam bowl pepper", "rasum bowl pepper today"),
        ("payasam bowl sweet", "payusum bowl sweet today"),
        ("cpwd circular",
         "central public works department circular report today"),
        ("aai circular",
         "airports authority of india circular report today"),
        ("nimhans report today",
         "national institute of mental health and "
         "neurosciences report today"),
        ("dmrc train", "delhi metro rail corporation train today"),
        ("msrtc bus",
         "maharashtra state road transport corporation bus today"),
        ("bescom bill",
         "bangalore electricity supply company limited bill today"),
        ("kseb bill",
         "kerala state electricity board limited bill today"),
        ("niser campus",
         "national institute of science education and "
         "research campus today"),
        ("misalpav plate spicy", "misal pav plate spicy today"),
        ("meduvada plate sambar", "medu vada plate sambar today"),
        ("masaladosa plate chutney",
         "masala dosa plate chutney today"),
        ("kajukatli sweet box", "kaju katli sweet box today"),
        ("waterbottle bag school", "water bottle bag school today"),
        ("schoolbag desk shelf", "school bag desk shelf today"),
        ("railwaystation platform train",
         "railway station platform train today"),
        ("postoffice counter parcel",
         "post office counter parcel today"),
        ("skincare shelf bottle", "skin care shelf bottle today"),
    ]
    for quote, source in cases:
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert result["valid"], (quote, source, result)
        assert result["citations"][0]["match"] == "normalized", (
            quote, source)
    for quote, source in (
            ("city of strasbourg river", "city of kannur river today"),
            ("maharashtra state road transport corporation bus",
             "gujarat state road transport corporation bus today"),
            ("bangalore electricity supply company bill",
             "mangalore electricity supply company bill today")):
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert not result["valid"], (quote, source)
