"""P50-EXTRACT: renamed places continued, food/ingredient
transliterations, Indian everyday acronyms and joined/spaced
compounds; structured reservation/order/invoice/ticket/permit
and grant/thesis/art/finance/health field honesty, metadata
author/help/search/manifest links, address/embed/form-button/
menu extraction honesty; labelled-entry and marker/issue/
reference/section/decimal/appendix chunk context; citation
folding for the new families (normalized, never exact).

Failing-first probes on base 5949e1fd: every place/food/
acronym/compound pair below scored with the variant term
unmatched and a single-term prefilter clause did not spell
the document form. A reservation/order/invoice/ticket/permit
shell was refused whole; grant amount, thesis support, art
medium/size/date, finance rate/term, exercise/diet/medical-
test facts and a drug strength were dropped; author/help/
search/manifest link metadata vanished; an address read as
plain text, an embed as a plain link with its type dropped,
a form button and its formaction vanished, and menu commands
vanished. Definition/activity/category/department and the
other labelled lists below, and TODO/#issue/[ref]/section-
sign/decimal/A1. entry shapes, split mid-entry. No JS
rendering is faked and nothing is fetched or submitted:
embeds, forms and metadata links are stated labelled, as
published.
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


PLACES = [('kaunas', 'kowno'),
 ('tartu', 'dorpat'),
 ('turku', 'abo'),
 ('thessaloniki', 'salonica'),
 ('bursa', 'brusa'),
 ('beirut', 'beyrouth'),
 ('alexandria', 'iskandariya'),
 ('seoul', 'keijo'),
 ('pyongyang', 'heijo'),
 ('incheon', 'chemulpo'),
 ('lanzhou', 'lanchow'),
 ('kunming', 'yunnanfu'),
 ('visakhapatnam', 'vizagapatam'),
 ('machilipatnam', 'masulipatam'),
 ('ouagadougou', 'wagadugu'),
 ('lviv', 'lemberg'),
 ('chernivtsi', 'czernowitz'),
 ('uzhhorod', 'ungvar'),
 ('mukachevo', 'munkacs'),
 ('mykolaiv', 'nikolaev'),
 ('ashgabat', 'ashkhabad'),
 ('almaty', 'almaata'),
 ('nuh', 'mewat'),
 ('chikkamagaluru', 'chikmagalur'),
 ('vadakara', 'badagara'),
 ('kanchipuram', 'conjeeveram'),
 ('mamallapuram', 'mahabalipuram'),
 ('rameshwaram', 'rameswaram'),
 ('mahabubnagar', 'mahbubnagar'),
 ('amravati', 'amraoti'),
 ('chandrapur', 'chanda'),
 ('aligarh', 'koil'),
 ('vrindavan', 'brindaban'),
 ('etawah', 'itwa'),
 ('shahjahanpur', 'shahjehanpur'),
 ('saharanpur', 'seharunpoor'),
 ('budaun', 'badaon'),
 ('pilibhit', 'pilleebheet'),
 ('hardoi', 'hurdoi'),
 ('barabanki', 'barabunkee'),
 ('bahraich', 'byraich'),
 ('gonda', 'gondah'),
 ('ballia', 'bullia'),
 ('jaunpur', 'jounpore'),
 ('muzaffarpur', 'mozufferpore'),
 ('purnia', 'purneah'),
 ('chhapra', 'chupra'),
 ('bettiah', 'betteeah'),
 ('motihari', 'moteeharee'),
 ('siwan', 'sewan'),
 ('ranchi', 'ranchee'),
 ('hazaribagh', 'hazareebaugh'),
 ('giridih', 'girideeh'),
 ('deoghar', 'baidyanath'),
 ('dumka', 'doomka'),
 ('chaibasa', 'chyebassa'),
 ('daltonganj', 'medininagar'),
 ('chatra', 'chuttra'),
 ('godda', 'goddah'),
 ('sahibganj', 'sahebganj'),
 ('pakur', 'pakour'),
 ('gumla', 'goumla'),
 ('khunti', 'khoontee'),
 ('cuttack', 'katak'),
 ('bhubaneswar', 'bhubaneshwar'),
 ('bhadrak', 'bhudruck'),
 ('khordha', 'khurda'),
 ('phulbani', 'kandhamal'),
 ('boudh', 'baudh'),
 ('sonepur', 'subarnapur'),
 ('nabarangpur', 'nowrangpur'),
 ('paralakhemundi', 'parlakimedi'),
 ('jorhat', 'jorehaut'),
 ('tezpur', 'tezpore'),
 ('dhubri', 'dhoobree'),
 ('goalpara', 'gowalpara'),
 ('barpeta', 'burpettah'),
 ('mangaldai', 'munguldai'),
 ('karimganj', 'sribhumi'),
 ('golaghat', 'golaghaut'),
 ('tinsukia', 'tinsookia'),
 ('lunglei', 'lungleh'),
 ('udaipur', 'oodeypore'),
 ('bikaner', 'bickaneer'),
 ('sikar', 'seekur'),
 ('jhunjhunu', 'jhunjhnoo'),
 ('churu', 'chooroo'),
 ('nagaur', 'nagore'),
 ('barmer', 'barmere'),
 ('bhilwara', 'bheelwara'),
 ('chittorgarh', 'chittore'),
 ('dungarpur', 'doongurpore'),
 ('banswara', 'banswarra'),
 ('bundi', 'boondee'),
 ('dausa', 'doosa'),
 ('karauli', 'kerowlee'),
 ('dholpur', 'dholpore'),
 ('surat', 'soorat'),
 ('rajkot', 'rajkote'),
 ('junagadh', 'joonaghur'),
 ('nadiad', 'nuddead'),
 ('valsad', 'bulsar'),
 ('navsari', 'nowsaree'),
 ('porbandar', 'porbunder'),
 ('morbi', 'morvee'),
 ('surendranagar', 'wadhwan'),
 ('mehsana', 'mahesana'),
 ('palanpur', 'pahlunpore'),
 ('bhuj', 'bhooj'),
 ('veraval', 'verawul'),
 ('dahod', 'dohad'),
 ('idar', 'eedur'),
 ('radhanpur', 'radhunpore'),
 ('amreli', 'umrellee'),
 ('faridabad', 'furreedabad'),
 ('panipat', 'paneeput'),
 ('karnal', 'kurnaul'),
 ('bhiwani', 'bhewanee'),
 ('jind', 'jeend'),
 ('kaithal', 'kythal'),
 ('rewari', 'rewaree'),
 ('palwal', 'pulwul'),
 ('ludhiana', 'loodhiana'),
 ('amritsar', 'umritsur'),
 ('hoshiarpur', 'hooshiarpore'),
 ('pathankot', 'puthankote'),
 ('moga', 'mogah'),
 ('abohar', 'abohur'),
 ('khanna', 'khunnah'),
 ('phagwara', 'phugwara'),
 ('muktsar', 'mooktsur'),
 ('barnala', 'burnala'),
 ('rajpura', 'rajpoora'),
 ('kapurthala', 'kuppoorthulla'),
 ('sangrur', 'sungroor'),
 ('firozpur', 'ferozepore'),
 ('faridkot', 'fureedkote'),
 ('gurdaspur', 'goordaspore'),
 ('rupnagar', 'ropar'),
 ('dharamshala', 'dharmsala'),
 ('kullu', 'koolloo'),
 ('manali', 'munalee'),
 ('bilaspur', 'bilaspore'),
 ('chamba', 'chumba'),
 ('palampur', 'pulampore'),
 ('nahan', 'nahun'),
 ('baddi', 'buddee'),
 ('nalagarh', 'nulaghur'),
 ('kasauli', 'kussowlee'),
 ('haridwar', 'hurdwar'),
 ('haldwani', 'huldwanee'),
 ('kashipur', 'kasheepore'),
 ('rudrapur', 'roodurpore'),
 ('kotdwar', 'kotdwara'),
 ('pithoragarh', 'pithoragurh'),
 ('almora', 'ulmore'),
 ('ranikhet', 'raneekhet'),
 ('mussoorie', 'mussooree'),
 ('pauri', 'powree'),
 ('chamoli', 'chumolee'),
 ('uttarkashi', 'ooturkashi'),
 ('tehri', 'tehree'),
 ('bageshwar', 'bageshur'),
 ('champawat', 'chumpawut'),
 ('rudraprayag', 'roodurprayag'),
 ('joshimath', 'jyotirmath'),
 ('badrinath', 'budrinath'),
 ('gangotri', 'gungotree'),
 ('yamunotri', 'jamnotri'),
 ('srinagar', 'serinagur'),
 ('jammu', 'jummoo'),
 ('baramulla', 'baramula'),
 ('sopore', 'sopoor'),
 ('udhampur', 'oodumpore'),
 ('kathua', 'kuthua'),
 ('rajouri', 'rajouree'),
 ('gangtok', 'gantok'),
 ('namchi', 'namchee'),
 ('gyalshing', 'geyzing'),
 ('agartala', 'agartallah'),
 ('kailashahar', 'kailasahar'),
 ('kyoto', 'kioto'),
 ('osaka', 'oosaka'),
 ('kobe', 'koobe'),
 ('fukuoka', 'hukuoka'),
 ('hiroshima', 'hirosima'),
 ('manila', 'maynila'),
 ('cebu', 'sebu'),
 ('davao', 'dabaw'),
 ('bacolod', 'bakolod'),
 ('cagayan', 'kagayan'),
 ('zamboanga', 'samboanga'),
 ('baguio', 'bagyo'),
 ('vigan', 'bigan'),
 ('laoag', 'lawag'),
 ('tuguegarao', 'tugegarao'),
 ('legazpi', 'legaspi'),
 ('tacloban', 'takloban'),
 ('cotabato', 'kutabato'),
 ('bangkok', 'krungthep'),
 ('kotakinabalu', 'jesselton'),
 ('jayapura', 'hollandia'),
 ('ambon', 'amboina'),
 ('cirebon', 'cheribon'),
 ('sukabumi', 'soekaboemi'),
 ('bogor', 'buitenzorg'),
 ('surakarta', 'solo'),
 ('madiun', 'madioen'),
 ('mojokerto', 'modjokerto'),
 ('pasuruan', 'pasoeroean'),
 ('banyuwangi', 'banjoewangi'),
 ('jember', 'djember'),
 ('purwokerto', 'poerwokerto'),
 ('cilacap', 'tjilatjap'),
 ('kudus', 'koedoes'),
 ('jepara', 'djapara'),
 ('bojonegoro', 'bodjonegoro'),
 ('gresik', 'grissee'),
 ('sidoarjo', 'sidoardjo'),
 ('sumenep', 'soemenep')]
FOOD = [('uttapam', 'uthappam'),
 ('kozhukattai', 'kolukattai'),
 ('sundal', 'soondal'),
 ('jalebi', 'jalebee'),
 ('chamcham', 'chumchum'),
 ('pantua', 'pantuya'),
 ('langcha', 'lyangcha'),
 ('khaja', 'khajja'),
 ('anarsa', 'anarasa'),
 ('shankarapali', 'shankarpali'),
 ('thepla', 'thepala'),
 ('dhokla', 'dhokala'),
 ('handvo', 'handwa'),
 ('patra', 'pathra'),
 ('chole', 'chhola'),
 ('erissery', 'erisery'),
 ('poriyal', 'porial'),
 ('lassi', 'lasi'),
 ('kokum', 'kokam'),
 ('aamras', 'amras'),
 ('balushahi', 'badusha'),
 ('ghewar', 'ghevar'),
 ('pheni', 'feeni'),
 ('bisibelebath', 'bisibelabath'),
 ('puliyogare', 'puliyodharai'),
 ('sevai', 'sevvai'),
 ('venpongal', 'venpongala'),
 ('kesari', 'kesaree'),
 ('kuska', 'kushka'),
 ('chettinad', 'chettinadu'),
 ('malpua', 'malpoa'),
 ('thekua', 'thekwa'),
 ('litti', 'littee'),
 ('kaju', 'kaaju'),
 ('badam', 'badaam'),
 ('pista', 'pistah'),
 ('akhrot', 'akhroat'),
 ('kishmish', 'kishmis'),
 ('khajoor', 'khajur'),
 ('anjeer', 'anjir'),
 ('nariyal', 'nariyel'),
 ('imli', 'imlee'),
 ('hing', 'heeng'),
 ('haldi', 'huldi'),
 ('mirchi', 'mirchee'),
 ('adrak', 'adraq'),
 ('lehsun', 'lahsun'),
 ('tamatar', 'tamaatar'),
 ('aloo', 'aalu'),
 ('bhindi', 'bhindee'),
 ('baingan', 'baigan'),
 ('karela', 'kareela'),
 ('lauki', 'louki'),
 ('tori', 'toree'),
 ('parwal', 'parval'),
 ('kaddu', 'kaddoo'),
 ('matar', 'muttar'),
 ('palak', 'paalak'),
 ('methi', 'methee'),
 ('bathua', 'bathuwa'),
 ('chaulai', 'chaulaee'),
 ('kulfa', 'kulfaa'),
 ('arbi', 'arbee'),
 ('jimikand', 'zimikand'),
 ('suran', 'sooran'),
 ('shakarkand', 'shakarkandi'),
 ('magaz', 'magaj'),
 ('alsi', 'alsee'),
 ('ajwain', 'ajwaiin'),
 ('saunf', 'sauf'),
 ('elaichi', 'ilaichi'),
 ('laung', 'lavang'),
 ('dalchini', 'dalcheenee'),
 ('tejpatta', 'tejpat'),
 ('jaiphal', 'jaifal'),
 ('javitri', 'jaavitri'),
 ('kesar', 'keshar'),
 ('gulab', 'gulaab'),
 ('kewra', 'kevda'),
 ('mishri', 'misri'),
 ('bura', 'boora'),
 ('gur', 'gud'),
 ('khandsari', 'khandsaree'),
 ('batasha', 'batasa'),
 ('revdi', 'rewri'),
 ('gajak', 'gachak'),
 ('tilkut', 'tilkuta'),
 ('imarti', 'amitti'),
 ('rabri', 'rabdee'),
 ('malai', 'malaee'),
 ('chenna', 'chhana'),
 ('gulabjamun', 'gulabjaman'),
 ('kalajamun', 'kalajaman'),
 ('rasmalai', 'rasmalaee')]
ACRONYMS = [('nid', 'national institute of design'),
 ('srfti', 'satyajit ray film and television institute'),
 ('iimc', 'indian institute of mass communication'),
 ('bhu', 'banaras hindu university'),
 ('amu', 'aligarh muslim university'),
 ('jnu', 'jawaharlal nehru university'),
 ('emrs', 'eklavya model residential schools'),
 ('scert', 'state council of educational research and training'),
 ('iocl', 'indian oil corporation'),
 ('bpcl', 'bharat petroleum corporation'),
 ('hpcl', 'hindustan petroleum corporation'),
 ('cpcl', 'chennai petroleum corporation'),
 ('nrl', 'numaligarh refinery'),
 ('bcpl', 'brahmaputra cracker and polymer'),
 ('hocl', 'hindustan organic chemicals'),
 ('rcf', 'rashtriya chemicals and fertilisers'),
 ('mfl', 'madras fertilisers'),
 ('kribhco', 'krishak bharati cooperative'),
 ('iffco', 'indian farmers fertiliser cooperative'),
 ('nafed', 'national agricultural cooperative marketing federation'),
 ('trifed', 'tribal cooperative marketing development federation'),
 ('kvic', 'khadi and village industries commission'),
 ('nsic', 'national small industries corporation'),
 ('ifsca', 'international financial services centres authority'),
 ('tdsat', 'telecom disputes settlement and appellate tribunal'),
 ('cerc', 'central electricity regulatory commission'),
 ('pngrb', 'petroleum and natural gas regulatory board'),
 ('bdl', 'bharat dynamics'),
 ('mdl', 'mazagon dock shipbuilders'),
 ('gsl', 'goa shipyard'),
 ('hsl', 'hindustan shipyard'),
 ('midhani', 'mishra dhatu nigam'),
 ('bsnl', 'bharat sanchar nigam'),
 ('mtnl', 'mahanagar telephone nigam'),
 ('tcil', 'telecommunications consultants india'),
 ('railtel', 'rail tel corporation of india'),
 ('rvnl', 'rail vikas nigam'),
 ('concor', 'container corporation of india'),
 ('nhsrcl', 'national high speed rail corporation'),
 ('nhidcl',
  'national highways and infrastructure development corporation'),
 ('bcas', 'bureau of civil aviation security'),
 ('ssb', 'sashastra seema bal'),
 ('spg', 'special protection group'),
 ('ntro', 'national technical research organisation'),
 ('natgrid', 'national intelligence grid'),
 ('certin', 'indian computer emergency response team'),
 ('sctimst',
  'sree chitra tirunal institute for medical sciences and technology'),
 ('ilbs', 'institute of liver and biliary sciences'),
 ('lhmc', 'lady hardinge medical college'),
 ('mamc', 'maulana azad medical college'),
 ('ucms', 'university college of medical sciences'),
 ('vmmc', 'vardhman mahavir medical college'),
 ('sdsc', 'satish dhawan space centre'),
 ('ursc', 'u r rao satellite centre'),
 ('iirs', 'indian institute of remote sensing'),
 ('narl', 'national atmospheric research laboratory'),
 ('iist', 'indian institute of space science and technology'),
 ('nsil', 'newspace india'),
 ('cssri', 'central soil salinity research institute'),
 ('crida', 'central research institute for dryland agriculture'),
 ('icrisat',
  'international crops research institute for the semi arid tropics'),
 ('cimmyt', 'international maize and wheat improvement center'),
 ('irri', 'international rice research institute'),
 ('cgiar', 'consultative group on international agricultural research')]
COMPOUNDS = [('washing', 'powder'),
 ('dish', 'soap'),
 ('floor', 'cleaner'),
 ('toilet', 'cleaner'),
 ('room', 'freshener'),
 ('mosquito', 'coil'),
 ('mosquito', 'repellent'),
 ('incense', 'stick'),
 ('cotton', 'bud'),
 ('hair', 'clip'),
 ('hair', 'band'),
 ('nail', 'file'),
 ('kitchen', 'towel'),
 ('dust', 'cloth'),
 ('mop', 'stick'),
 ('dust', 'pan'),
 ('garbage', 'bin'),
 ('waste', 'bin'),
 ('water', 'jug'),
 ('steel', 'bottle'),
 ('lunch', 'bag'),
 ('school', 'uniform'),
 ('sports', 'shoes'),
 ('running', 'shoes'),
 ('formal', 'shirt'),
 ('cotton', 'shirt'),
 ('silk', 'saree'),
 ('wedding', 'card'),
 ('birthday', 'cake'),
 ('chocolate', 'cake'),
 ('fruit', 'cake'),
 ('tea', 'cup'),
 ('coffee', 'mug'),
 ('water', 'glass'),
 ('steel', 'plate'),
 ('dinner', 'plate'),
 ('serving', 'spoon'),
 ('table', 'spoon'),
 ('tea', 'spoon'),
 ('soup', 'spoon'),
 ('idli', 'maker'),
 ('dosa', 'tawa'),
 ('iron', 'box'),
 ('steam', 'iron'),
 ('hair', 'straightener'),
 ('electric', 'shaver'),
 ('mobile', 'stand'),
 ('laptop', 'stand'),
 ('keyboard', 'cover'),
 ('earphone', 'case'),
 ('charging', 'point'),
 ('power', 'socket'),
 ('extension', 'cord'),
 ('inverter', 'battery'),
 ('solar', 'light'),
 ('ceiling', 'light'),
 ('wall', 'clock'),
 ('alarm', 'clock'),
 ('fitness', 'band'),
 ('sugar', 'test'),
 ('pregnancy', 'test'),
 ('exam', 'hall'),
 ('answer', 'book'),
 ('rough', 'book'),
 ('drawing', 'sheet'),
 ('chart', 'paper'),
 ('graph', 'paper'),
 ('brown', 'paper'),
 ('carbon', 'paper'),
 ('tissue', 'paper'),
 ('toilet', 'paper'),
 ('magazine', 'rack'),
 ('study', 'table'),
 ('computer', 'table'),
 ('dining', 'table'),
 ('side', 'table'),
 ('dressing', 'table'),
 ('coffee', 'table'),
 ('tea', 'table'),
 ('office', 'chair'),
 ('plastic', 'chair'),
 ('wooden', 'chair'),
 ('sofa', 'set'),
 ('blanket', 'cover'),
 ('curtain', 'rod'),
 ('door', 'curtain'),
 ('window', 'curtain'),
 ('mosquito', 'net'),
 ('bus', 'stand'),
 ('bus', 'depot'),
 ('auto', 'stand'),
 ('taxi', 'stand'),
 ('metro', 'station'),
 ('airport', 'terminal'),
 ('boarding', 'gate'),
 ('luggage', 'bag'),
 ('trolley', 'bag'),
 ('duffel', 'bag'),
 ('waist', 'bag'),
 ('money', 'purse'),
 ('coin', 'purse'),
 ('card', 'holder'),
 ('key', 'holder'),
 ('pen', 'stand'),
 ('mobile', 'holder'),
 ('bottle', 'holder'),
 ('soap', 'dish'),
 ('towel', 'rod'),
 ('towel', 'ring'),
 ('tomato', 'sauce'),
 ('chilli', 'sauce'),
 ('soya', 'sauce'),
 ('cooking', 'oil'),
 ('sunflower', 'oil'),
 ('groundnut', 'oil'),
 ('sesame', 'oil'),
 ('olive', 'oil'),
 ('castor', 'oil'),
 ('almond', 'oil'),
 ('tea', 'powder'),
 ('coffee', 'powder'),
 ('milk', 'powder'),
 ('protein', 'powder'),
 ('turmeric', 'powder'),
 ('chilli', 'powder'),
 ('coriander', 'powder'),
 ('cumin', 'powder'),
 ('black', 'pepper'),
 ('white', 'pepper'),
 ('bay', 'leaf'),
 ('curry', 'leaf'),
 ('mint', 'leaf'),
 ('coriander', 'leaf'),
 ('banana', 'leaf'),
 ('mango', 'juice'),
 ('orange', 'juice'),
 ('apple', 'juice'),
 ('grape', 'juice'),
 ('lemon', 'juice'),
 ('coconut', 'milk'),
 ('almond', 'milk'),
 ('soya', 'milk'),
 ('oat', 'milk'),
 ('tamarind', 'rice'),
 ('vegetable', 'rice'),
 ('egg', 'rice'),
 ('chicken', 'rice'),
 ('prawn', 'fry'),
 ('crab', 'curry'),
 ('egg', 'roast'),
 ('chicken', 'roast'),
 ('mutton', 'roast'),
 ('fish', 'molee')]
LABELS = ['Definition',
 'Activity',
 'Category',
 'Department',
 'Introduction',
 'Conclusion',
 'Summary',
 'Overview',
 'Background',
 'Method',
 'Result',
 'Discussion',
 'Reference',
 'Bibliography',
 'Glossary',
 'Index',
 'Preface',
 'Foreword',
 'Afterword',
 'Epilogue',
 'Prologue',
 'Interlude',
 'Finale',
 'Opening',
 'Closing',
 'Arrival',
 'Departure',
 'Journey',
 'Trip',
 'Tour',
 'Stay',
 'Night',
 'Morning',
 'Evening',
 'Afternoon',
 'Weekend',
 'Holiday',
 'Vacation',
 'Festival',
 'Ceremony',
 'Ritual',
 'Prayer',
 'Hymn',
 'Psalm',
 'Mantra',
 'Shloka',
 'Chorus',
 'Refrain',
 'Intro',
 'Outro',
 'Solo',
 'Duet',
 'Trio',
 'Quartet',
 'Orchestra',
 'Band',
 'Choir',
 'Ensemble',
 'Cast',
 'Crew',
 'Staff',
 'Faculty',
 'Management',
 'Leadership',
 'Committee',
 'Board',
 'Council',
 'Assembly',
 'Senate',
 'Parliament',
 'Court',
 'Tribunal',
 'Commission',
 'Authority',
 'Agency',
 'Bureau',
 'Office',
 'Wing',
 'Squad',
 'Platoon',
 'Company',
 'Battalion',
 'Regiment',
 'Brigade',
 'Corps',
 'Army',
 'Navy',
 'Police',
 'Force',
 'Patrol',
 'Watch',
 'Shift',
 'Duty',
 'Roster',
 'Timetable',
 'Itinerary',
 'Route',
 'Vehicle',
 'Train',
 'Bus',
 'Flight',
 'Ship',
 'Boat',
 'Bicycle',
 'Motorcycle',
 'Scooter',
 'Truck',
 'Tractor',
 'Ambulance',
 'Firetruck']

# --- search: renamed places, continued ---------------------------------------

def test_renamed_place_aliases_continued():
    _pairs(PLACES)
    _single_term_prefilter(PLACES)
    # Rival readings stay out: a sail, the best, a deal, a
    # dare, a bro, a record and a radio prove nothing about
    # the institutions that share their letters (P49 pin,
    # kept beside the new acronyms below).
    for query, doc in (
            ("sail boat harbour", "steel authority of india limited"),
            ("best price offer", "brihanmumbai electric supply"),
            ("deal signed today", "defence electronics applications"),
            ("dare accepted today", "defence avionics research"),
            ("bro called today", "border roads organisation"),
            ("nic name tag", "national informatics centre"),
            ("sac bag cloth", "space applications centre"),
            ("rites ceremony today", "rail india technical service")):
        assert query_term_coverage(query, doc) < 1.0, (query, doc)


def test_food_transliterations_continued():
    _pairs(FOOD)
    _single_term_prefilter(FOOD)


def test_indian_acronyms_continued():
    _pairs([(f"{abbr} circular report", f"{phrase} circular report")
            for abbr, phrase in ACRONYMS])
    _single_term_prefilter(ACRONYMS)
    # A dropped PSU "Limited" still matches the acronym, and
    # the centre/center, organisation/organization and
    # fertiliser/fertilizer spellings are the same body.
    _pairs([
        ("iocl circular", "indian oil corporation limited circular"),
        ("bpcl circular",
         "bharat petroleum corporation limited circular"),
        ("bsnl circular", "bharat sanchar nigam limited circular"),
        ("sdsc circular", "satish dhawan space center circular"),
        ("ntro circular",
         "national technical research organization circular"),
        ("rcf circular",
         "rashtriya chemicals and fertilizers circular"),
        ("iffco circular",
         "indian farmers fertilizer cooperative circular"),
        ("hal circular", "hindustan aeronautics circular"),
        ("mrpl circular",
         "mangalore refinery and petrochemicals circular"),
    ])


def test_space_compounds_continued():
    _pairs([("".join(parts), " ".join(parts))
            for parts in COMPOUNDS])
    _pairs([(" ".join(parts), "".join(parts))
            for parts in COMPOUNDS])
    _single_term_prefilter(
        [("".join(parts), " ".join(parts)) for parts in COMPOUNDS])


# --- extraction honesty: structured data --------------------------------------

def test_structured_reservation_family_is_stated():
    flight = _shell({
        "@type": "FlightReservation", "reservationId": "ABC123",
        "reservationStatus":
            "https://schema.org/ReservationConfirmed",
        "underName": {"@type": "Person", "name": "Asha Rao"},
        "reservationFor": {
            "@type": "Flight", "flightNumber": "AI202",
            "departureAirport": {"@type": "Airport",
                                 "name": "Pune Airport"},
            "arrivalAirport": {"@type": "Airport",
                               "name": "Goa Airport"},
            "departureTime": "2026-12-20T10:30:00+05:30"}})
    assert "ABC123" in flight
    assert "ReservationConfirmed" in flight
    assert "schema.org" not in flight
    assert "Asha Rao" in flight
    assert "AI202" in flight
    assert "Pune Airport" in flight and "Goa Airport" in flight
    assert "2026-12-20" in flight

    hotel = _shell({
        "@type": "LodgingReservation", "reservationId": "HTL-3",
        "checkinTime": "2026-12-20T14:00:00",
        "checkoutTime": "2026-12-22T11:00:00", "numAdults": 2,
        "reservationFor": {"@type": "Hotel", "name": "Lake Hotel"}})
    assert "HTL-3" in hotel and "Lake Hotel" in hotel
    assert "2026-12-20" in hotel and "2026-12-22" in hotel

    food = _shell({
        "@type": "FoodEstablishmentReservation",
        "reservationId": "RES-8", "partySize": 4,
        "startTime": "2026-12-20T19:30:00",
        "reservationFor": {"@type": "Restaurant",
                           "name": "Hill Cafe"}})
    assert "RES-8" in food and "Hill Cafe" in food
    assert "4" in food and "2026-12-20" in food

    taxi = _shell({
        "@type": "TaxiReservation", "reservationId": "TAX-4",
        "pickupLocation": {"@type": "Place", "name": "Pune Station"},
        "pickupTime": "2026-12-20T09:00:00",
        "dropoffLocation": {"@type": "Place", "name": "Airport"}})
    assert "TAX-4" in taxi and "Pune Station" in taxi
    assert "Airport" in taxi and "2026-12-20" in taxi

    event = _shell({
        "@type": "EventReservation", "reservationId": "EVT-2",
        "reservationFor": {"@type": "Event",
                           "name": "Monsoon Concert",
                           "startDate": "2026-12-25T18:00:00"}})
    assert "EVT-2" in event and "Monsoon Concert" in event
    assert "2026-12-25" in event


def test_structured_order_invoice_ticket_permit_stated():
    order = _shell({
        "@type": "Order", "orderNumber": "ORD-99",
        "orderStatus": "https://schema.org/OrderProcessing",
        "merchant": {"@type": "Organization", "name": "Hill Store"},
        "orderedItem": {"@type": "Product", "name": "Rain Jacket"},
        "price": 2499, "priceCurrency": "INR",
        "orderDate": "2026-12-01"})
    assert "ORD-99" in order and "OrderProcessing" in order
    assert "schema.org" not in order
    assert "Hill Store" in order and "Rain Jacket" in order
    assert "2499" in order and "INR" in order
    assert "2026-12-01" in order

    invoice = _shell({
        "@type": "Invoice", "accountId": "ACC-7",
        "billingPeriod": "December 2026",
        "totalPaymentDue": {"@type": "PriceSpecification",
                            "price": 1200, "priceCurrency": "INR"},
        "paymentDueDate": "2026-12-31",
        "provider": {"@type": "Organization",
                     "name": "Power Company"}})
    assert "ACC-7" in invoice and "December 2026" in invoice
    assert "1200" in invoice and "INR" in invoice
    assert "2026-12-31" in invoice and "Power Company" in invoice

    ticket = _shell({
        "@type": "Ticket", "ticketNumber": "TKT-5",
        "ticketedSeat": {"@type": "Seat", "seatNumber": "A12",
                         "seatRow": "A"},
        "underName": {"@type": "Person", "name": "Asha Rao"},
        "totalPrice": 500, "priceCurrency": "INR"})
    assert "TKT-5" in ticket and "A12" in ticket
    assert "Asha Rao" in ticket and "500" in ticket

    permit = _shell({
        "@type": "Permit", "name": "Building Permit",
        "issuedBy": {"@type": "Organization",
                     "name": "City Council"},
        "validFrom": "2026-01-01", "validUntil": "2027-01-01"})
    assert "Building Permit" in permit
    assert "City Council" in permit
    assert "2026-01-01" in permit and "2027-01-01" in permit


def test_structured_field_drops_stated():
    grant = _shell({
        "@type": "Grant", "name": "Rain Research Grant",
        "funder": {"@type": "Organization",
                   "name": "Science Council"},
        "amount": {"@type": "MonetaryAmount", "value": 500000,
                   "currency": "INR"}})
    assert "500000" in grant and "INR" in grant

    thesis = _shell({
        "@type": "Thesis", "name": "Monsoon Patterns Study",
        "author": {"@type": "Person", "name": "Asha Rao"},
        "inSupportOf": "PhD", "datePublished": "2025-06-01"})
    assert "PhD" in thesis

    painting = _shell({
        "@type": "Painting", "name": "Lake at Dawn",
        "creator": {"@type": "Person", "name": "Meera"},
        "artMedium": "Oil on canvas", "width": "60 cm",
        "height": "45 cm", "dateCreated": "2024-03-01"})
    assert "Oil on canvas" in painting
    assert "60 cm" in painting and "45 cm" in painting
    assert "2024-03-01" in painting

    photo = _shell({
        "@type": "Photograph", "name": "Valley Mist",
        "creator": {"@type": "Person", "name": "Arjun"},
        "dateCreated": "2026-08-15",
        "contentLocation": {"@type": "Place",
                            "name": "Western Ghats"}})
    assert "2026-08-15" in photo and "Western Ghats" in photo

    account = _shell({
        "@type": "FinancialProduct", "name": "Rain Saver Account",
        "provider": {"@type": "Organization", "name": "Hill Bank"},
        "interestRate": 6.5,
        "feesAndCommissionsSpecification": "No monthly fee"})
    assert "6.5" in account and "No monthly fee" in account

    loan = _shell({
        "@type": "LoanOrCredit", "name": "Home Loan",
        "provider": {"@type": "Organization", "name": "Hill Bank"},
        "interestRate": 8.4,
        "loanTerm": {"@type": "QuantitativeValue", "value": 20,
                     "unitText": "years"},
        "amount": {"@type": "MonetaryAmount", "value": 4000000,
                   "currency": "INR"}})
    assert "8.4" in loan and "20" in loan and "years" in loan
    assert "4000000" in loan and "INR" in loan

    service = _shell({
        "@type": "GovernmentService", "name": "Passport Renewal",
        "provider": {"@type": "Organization",
                     "name": "Passport Office"},
        "serviceType": "Travel document", "areaServed": "India",
        "hoursAvailable": "Mon-Fri 9-5"})
    assert "Mon-Fri 9-5" in service

    exercise = _shell({
        "@type": "ExercisePlan", "name": "Morning Walk Plan",
        "exerciseType": "Walking", "activityDuration": "PT30M",
        "repetitions": 5})
    assert "Morning Walk Plan" in exercise
    assert "Walking" in exercise and "30 min" in exercise

    diet = _shell({
        "@type": "Diet", "name": "Monsoon Diet",
        "dietFeatures": "Light warm meals",
        "endorsers": {"@type": "Person", "name": "Dr Rao"}})
    assert "Monsoon Diet" in diet
    assert "Light warm meals" in diet and "Dr Rao" in diet

    test = _shell({
        "@type": "MedicalTest", "name": "Blood Sugar Test",
        "usedToDiagnose": {"@type": "MedicalCondition",
                           "name": "Diabetes"},
        "normalRange": "70-99 mg/dL"})
    assert "Blood Sugar Test" in test
    assert "Diabetes" in test and "70-99 mg/dL" in test

    drug = _shell({
        "@type": "Drug", "name": "RainRelief",
        "activeIngredient": "Paracetamol", "dosageForm": "Tablet",
        "strength": "500 mg", "warning": "Do not exceed dose"})
    assert "500 mg" in drug


def test_name_only_structured_still_refused():
    # A name alone is a label, not content (P28 rule kept):
    # stating reservation/order facts must not turn a bare
    # name shell into invented content.
    for item in (
            {"@type": "Order", "name": "Rain Jacket"},
            # A private shell with only an id and a status
            # stays refused (P41-P46 pin).
            {"@type": "Order", "orderNumber": "ORD99",
             "orderStatus":
                 "https://schema.org/OrderDelivered"},
            {"@type": "FlightReservation",
             "reservationId": "ABC123",
             "reservationStatus":
                 "https://schema.org/ReservationConfirmed"}):
        try:
            _shell(item)
        except Exception:
            continue
        raise AssertionError(
            f"name/private-only shell was not refused: {item}")


# --- extraction honesty: metadata links ---------------------------------------

def test_metadata_author_help_search_manifest_stated():
    result = _page(head=(
        '<link rel="author" href="/about">'
        '<link rel="help" href="/help">'
        '<link rel="search" '
        'type="application/opensearchdescription+xml" '
        'title="Site search" href="/search.xml">'
        '<link rel="manifest" href="/app.webmanifest">'))
    meta = result["metadata"]
    assert meta["author_url"] == "https://example.com/about"
    assert meta["help_url"] == "https://example.com/help"
    assert meta["search_url"] == "https://example.com/search.xml"
    assert meta["search_title"] == "Site search"
    assert meta["manifest_url"] == \
        "https://example.com/app.webmanifest"
    # Stated as published metadata, never fetched: the
    # article text is unchanged and no warning claims a fetch.
    assert "monsoon arrived" in result["markdown"]


# --- extraction honesty: address / embed / form / menu ------------------------

def test_address_block_and_inline_labelled():
    result = _page(body=(
        "<article><p>" + BODY + "</p>"
        "<address>Written by Asha, 12 Lake Road, Pune.</address>"
        "<p>Contact <address>asha@example.com</address> today.</p>"
        "</article>"))
    markdown = result["markdown"]
    assert "Address" in markdown
    assert "12 Lake Road" in markdown
    assert "asha@example.com" in markdown


def test_embed_labelled_not_loaded_with_type():
    result = _page(body=(
        "<article><p>" + BODY + "</p>"
        "<iframe title='Map frame' "
        "src='https://maps.example.com/embed'></iframe>"
        "<object data='/doc.pdf' type='application/pdf'>"
        "Fallback object text</object>"
        "<embed src='/movie.swf' "
        "type='application/x-shockwave-flash'>"
        "</article>"))
    markdown = result["markdown"]
    assert "Embedded" in markdown
    assert "not loaded" in markdown
    assert "Map frame" in markdown
    assert "application/pdf" in markdown
    assert "application/x-shockwave-flash" in markdown


def test_form_button_and_submit_stated_never_submitted():
    result = _page(body=(
        "<article><p>" + BODY + "</p>"
        "<form action='/save' method='post' "
        "enctype='multipart/form-data' target='_blank'>"
        "<label>Name <input name='n' title='Your full name'>"
        "</label>"
        "<button type='submit' formaction='/delete' "
        "formmethod='post'>Delete record</button>"
        "<input type='submit' value='Save record' "
        "formaction='/save-record'>"
        "<button type='submit'>Plain submit</button>"
        "</form></article>"))
    markdown = result["markdown"]
    assert "Form submits to /save" in markdown
    assert "multipart/form-data" in markdown
    assert "_blank" in markdown
    assert "Your full name" in markdown
    assert "Delete record" in markdown
    assert "/delete" in markdown
    assert "Save record" in markdown
    assert "/save-record" in markdown
    # A plain submit button is chrome and stays out
    # (P35 pin); only a divergent formaction is stated.
    assert "Plain submit" not in markdown


def test_menu_commands_stated():
    result = _page(body=(
        "<article><p>" + BODY + "</p>"
        "<menu><li><button>Copy</button></li>"
        "<li><button>Paste</button></li></menu>"
        "</article>"))
    markdown = result["markdown"]
    assert "Copy" in markdown and "Paste" in markdown


def test_empty_shell_still_refused():
    # No JS rendering is faked: an empty mount shell with
    # only a JavaScript notice still refuses (P45/P46/P49 pin).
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


def test_marker_and_reference_entry_chunks_keep_entry():
    words = "monsoon rainfall over hills and river valley"
    for marker in ("TODO", "FIXME", "XXX", "HACK", "NOTE"):
        _entry_chunks(
            "Tasks",
            [f"{marker}: task {words} entry number {i}"
             for i in range(60)],
            rf"{marker}: ")
    _entry_chunks(
        "Issues",
        [f"#{100 + i} issue {words} entry number {i}"
         for i in range(60)],
        r"#\d+ ")
    _entry_chunks(
        "References",
        [f"[{i}] reference {words} entry number {i}"
         for i in range(1, 60)],
        r"\[\d+\] ")
    _entry_chunks(
        "Rules",
        [f"\u00a7 {i} rule {words} entry number {i}"
         for i in range(1, 60)],
        r"\u00a7 \d+ ")
    _entry_chunks(
        "Sections",
        [f"1.{i} topic {words} entry number {i}"
         for i in range(1, 60)],
        r"1\.\d+ ")
    _entry_chunks(
        "Appendix",
        [f"A{i}. appendix {words} entry number {i}"
         for i in range(1, 60)],
        r"A\d+\. ")
    _entry_chunks(
        "Items",
        [f"({i}) item {words} entry number {i}"
         for i in range(1, 60)],
        r"\(\d+\) ")


# --- citation folding ----------------------------------------------------------

def test_citation_folding_new_families():
    cases = [
        ("kaunas river town", "kowno river town today"),
        ("seoul station road", "keijo station road today"),
        ("visakhapatnam harbour wall",
         "vizagapatam harbour wall today"),
        ("ranchi station road", "ranchee station road today"),
        ("cuttack market road", "katak market road today"),
        ("udaipur lake palace", "oodeypore lake palace today"),
        ("surat textile market", "soorat textile market today"),
        ("amritsar temple road", "umritsur temple road today"),
        ("haridwar river ghat", "hurdwar river ghat today"),
        ("srinagar lake boat", "serinagur lake boat today"),
        ("kyoto temple garden", "kioto temple garden today"),
        ("manila harbour wall", "maynila harbour wall today"),
        ("bangkok river market", "krungthep river market today"),
        ("bogor garden road", "buitenzorg garden road today"),
        ("uttapam plate bowl", "uthappam plate bowl today"),
        ("jalebi sweet box", "jalebee sweet box today"),
        ("dhokla plate snack", "dhokala plate snack today"),
        ("lassi glass sweet", "lasi glass sweet today"),
        ("kaju sweet box", "kaaju sweet box today"),
        ("haldi powder jar", "huldi powder jar today"),
        ("aloo sabzi bowl", "aalu sabzi bowl today"),
        ("elaichi tea cup", "ilaichi tea cup today"),
        ("nid circular",
         "national institute of design circular report today"),
        ("bhu circular",
         "banaras hindu university circular report today"),
        ("iocl circular",
         "indian oil corporation limited circular report today"),
        ("bsnl circular",
         "bharat sanchar nigam limited circular report today"),
        ("sdsc circular",
         "satish dhawan space centre circular report today"),
        ("washingpowder packet shelf",
         "washing powder packet shelf today"),
        ("birthdaycake table sweet",
         "birthday cake table sweet today"),
        ("teaspoon drawer kitchen", "tea spoon drawer kitchen today"),
        ("metrostation platform train",
         "metro station platform train today"),
        ("tomatosauce bottle shelf",
         "tomato sauce bottle shelf today"),
        ("coconutmilk glass sweet",
         "coconut milk glass sweet today"),
    ]
    for quote, source in cases:
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert result["valid"], (quote, source, result)
        assert result["citations"][0]["match"] == "normalized", (
            quote, source)
    for quote, source in (
            ("city of kaunas river", "city of kannur river today"),
            ("national institute of design circular",
             "national institute of fashion technology circular "
             "today"),
            ("indian oil corporation circular",
             "hindustan petroleum corporation circular today")):
        result = validate_citations(
            [{"quote": quote}], [{"text": source}])
        assert not result["valid"], (quote, source)
