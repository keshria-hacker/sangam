"""P51B107-B: fresh chat/voice sweep twins.

Probe (147 phrases, Hinglish + English, typed and
dictated-then-chat) found fresh money/study/date/unit/
text/timer/reminder forms falling through while twins
answered, plus three hijacks: "note badlo 2000 ke 500
wale kitne note" saved a note, "uppercase me likho
sangam" uppercased "me likho sangam", "reminder kal 9
baje meeting hai" saved due-less, and "45 percent ko
fraction me badlo" reached the unit converter which
refused "percent". Ambiguous forms stay unanswered:
glass/katori size, live price/weather, month day-count
unstated, creator ask, advice/prose.
"""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mainfiles"))

from backend.instant_commands import (  # noqa: E402
    parse_instant_command as p,
)
from backend.instant_commands import (
    run_instant_command,
)
from backend.voice.dictation_cleanup import clean_dictation  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]


def _run(text):
    return asyncio.run(run_instant_command(
        None, user_id="probe", text=text))["message"]


def test_money_twins_and_note_hijack():
    # Root: note-badlo is a note-count ask, not a saved note.
    assert p("note badlo 2000 ke 500 wale kitne note") == {
        "command": "calculate", "expression": "(2000)/(500)"}
    assert "= 4" in _run("note badlo 2000 ke 500 wale kitne note")
    assert p("note karo kal doodh lana hai")["command"] == "note"
    assert p("bijli bill 1450 chaar logo me baanto har ek kitna") == {
        "command": "divided_among", "amount": 1450.0, "people": 4}
    assert p("rent 12000 teen roommate barabar kitna kitna") == {
        "command": "divided_among", "amount": 12000.0, "people": 3}
    assert p("500 rupaye me 3 kilo aalu 40 kilo baki kitna")[
        "expression"] == "(500)-((3)*(40))"
    assert "= 380" in _run("500 rupaye me 3 kilo aalu 40 kilo baki kitna")
    assert p("do darjan kele 60 darjan kul kitna")[
        "expression"] == "(2)*(60)"
    assert p("ek dozen ande 72 ke 18 ande kitne ke")[
        "expression"] == "((72)/12)*(18)"
    for spoken in ("do darjan kele 60 darjan kul kitna",
                   "500 rupaye me 3 kilo aalu 40 kilo baki kitna",
                   "3 kilo tamatar 30 kilo aur 2 kilo pyaaz 35 kilo kul",
                   "cheeni 42 kilo 5 kilo aur chai 200 kul bill",
                   "salary 45000 se 20 percent bachat kitni",
                   "petrol 105 rupaye litre 7 litre kitna"):
        dictated = clean_dictation(spoken)["text"]
        assert p(dictated) == p(spoken), (spoken, dictated)
    assert p("bus ticket 25 ka 6 ticket kitna")[
        "expression"] == "(25)*(6)"
    assert p("train ticket 450 ka do logo ka kul")[
        "expression"] == "(450)*(2)"
    assert p("movie ticket 200 ki 4 ticket total kitna")[
        "expression"] == "(200)*(4)"
    assert p("chai 15 ki 8 chai kul kitna hua")[
        "expression"] == "(15)*(8)"
    assert p("samosa 12 ka 10 samose kitne")[
        "expression"] == "(12)*(10)"
    assert p("diesel 92 litre 15 litre total")[
        "expression"] == "(92)*(15)"
    assert p("gas cylinder 903 ka saal me 8 cylinder kul")[
        "expression"] == "(903)*(8)"
    assert p("internet 599 mahina 3 mahine ka plan kitna")[
        "expression"] == "(599)*(3)"
    assert p("bijli unit 7 rupaye 180 unit bill kitna")[
        "expression"] == "(7)*(180)"
    assert p("paani bill 300 mahina saal ka kitna")[
        "expression"] == "(300)*12"
    assert p("dukaan kiraya 15000 mahina 2 saal kitna")[
        "expression"] == "(15000)*(2)*12"
    assert p("salary 45000 se 20 percent bachat kitni")[
        "expression"] == "(20/100)*(45000)"
    assert "= 9000" in _run("salary 45000 se 20 percent bachat kitni")
    assert p("12000 ka phone 10 percent discount final price")[
        "expression"] == "(12000)-((10/100)*(12000))"
    assert p("800 par 18 percent gst kul kitna dena")[
        "expression"] == "(800)+((18/100)*(800))"
    assert "= 944" in _run("800 par 18 percent gst kul kitna dena")
    assert p("gst 18 percent 5000 par kitna tax")[
        "expression"] == "(18/100)*(5000)"
    assert p("10000 udhaar 2500 wapas baki kitna")[
        "expression"] == "(10000)-(2500)"
    assert p("roz kharcha 350 hafte ka kul kitna")[
        "expression"] == "(350)*7"
    assert p("ek saal me 5000 mahina jama kul kitna hoga")[
        "expression"] == "(5000)*12"
    assert p("3 kilo tamatar 30 kilo aur 2 kilo pyaaz 35 kilo kul")[
        "expression"] == "((3)*(30))+((2)*(35))"
    assert p("cheeni 42 kilo 5 kilo aur chai 200 kul bill")[
        "expression"] == "((42)*(5))+(200)"
    assert p("100 ke note 13 hai kul kitne rupaye")[
        "expression"] == "(100)*(13)"


def test_study_twins_and_percent_convert_root():
    # Root: percent->fraction is study, not a unit convert.
    assert p("45 percent ko fraction me badlo") == {
        "command": "simplify", "kind": "fraction", "a": 45, "b": 100}
    assert "9/20" in _run("45 percent ko fraction me badlo")
    assert p("45% ko fraction me badlo") == \
        p("45 percent ko fraction me badlo")
    assert "mile" in _run("5 kilometre ko mile mein badlo")
    assert p("225 ka vargmul nikalo") == {
        "command": "square_root", "value": "225"}
    assert "15" in _run("225 ka vargmul nikalo")
    assert p("5/8 ko decimal me badlo")["expression"] == "(5)/(8)"
    assert p("0.2 ko percent me badlo")["expression"] == "(0.2)*100"
    assert p("mode 2 3 3 5 3 kitna") == {
        "command": "stats_list", "kind": "mode",
        "values": [2.0, 3.0, 3.0, 5.0, 3.0]}
    assert "mode" in _run("mode 2 3 3 5 3 kitna")
    assert p("prime hai ya nahi 29") == {
        "command": "prime_check", "value": 29}
    assert p("lcm 12 aur 18 ka")["kind"] == "lcm"
    assert "36" in _run("lcm 12 aur 18 ka")
    assert p("hcf 24 36 nikalo")["kind"] == "gcd"
    assert p("roman me 49 likho") == {"command": "roman", "value": 49}
    assert "XLIX" in _run("roman me 49 likho")
    assert p("49 roman numeral me")["value"] == 49
    assert p("binary me 10 decimal kitna") == {
        "command": "base_convert", "kind": "binary", "value": 10}
    assert "1010" in _run("binary me 10 decimal kitna")
    assert p("1010 binary decimal me kitna")[
        "expression"] == "(10)"
    assert p("angle 45 degree kaisa kon hai") == {
        "command": "angle_kind", "value": 45.0}
    assert "acute" in _run("angle 45 degree kaisa kon hai")
    dictated = clean_dictation("angle 45 degree kaisa kon hai")["text"]
    assert p(dictated) == p("angle 45 degree kaisa kon hai")
    assert p("nyun kon kitne degree tak hota") == {
        "command": "angle_def", "kind": "acute"}
    assert "less than 90" in _run("nyun kon kitne degree tak hota")
    assert "more than 90" in _run("adhik kon matlab kitne degree")
    assert p("trikon do kon 50 60 teesra kitna")[
        "expression"] == "(180)-(50)-(60)"
    assert p("ayat lambai 8 chaudai 5 parimap") == {
        "command": "geometry", "kind": "perimeter_rectangle",
        "a": 8.0, "b": 5.0}
    assert p("vrit vyas 14 trijya kitni")["expression"] == "(14)/2"
    assert p("x minus 7 barabar 15 x kitna")[
        "expression"] == "(15)+(7)"
    assert p("3x barabar 27 x ki value")["expression"] == "(27)/(3)"
    assert p("3x = 27 x ki value")["expression"] == "(27)/(3)"
    assert p("marks 80 me se 64 percent") == {
        "command": "marks_percent", "got": 64.0, "total": 80.0}
    assert p("percent nikalo 64 out of 80") == \
        p("marks 80 me se 64 percent")
    assert p("pahada 13 ka sunao") == {
        "command": "times_table", "value": 13}
    assert p("1 se 50 tak yog kitna")[
        "expression"] == "((50)*((1)+(50)))/2"
    assert "= 1275" in _run("1 se 50 tak yog kitna")
    assert p("pehle 20 sankhyaon ka yog kitna")[
        "expression"] == "((20)*(21))/2"
    for spoken in ("2 ki power 10 kitna", "tan 45 degree kitna"):
        dictated = clean_dictation(spoken)["text"]
        assert p(dictated) == p(spoken), (spoken, dictated)


def test_date_time_unit_twins():
    assert p("kal kaun si tarikh hogi") == {
        "command": "date", "offset_days": 1}
    assert "Tomorrow is" in _run("kal kaun si tarikh hogi")
    assert p("abhi time kya hua hai") == {"command": "time"}
    assert p("is saal leap year hai kya") == {
        "command": "leap_year", "year": None}
    assert "leap year" in _run("is saal leap year hai kya")
    assert p("april mahine me kitne din") == {
        "command": "month_days", "month": "april", "year": None}
    assert "30 days" in _run("april mahine me kitne din")
    assert p("ek din me kitne minute hote")["expression"] == "(1440)"
    assert p("pauna ghanta minute me kitna")["expression"] == "(45)"
    dictated = clean_dictation("pauna ghanta minute me kitna")["text"]
    assert p(dictated) == p("pauna ghanta minute me kitna")
    assert p("raat 10 se subah 6 kitne ghante soya")[
        "expression"] == "(8)"
    assert p("meri age 2005 me born kitni hogi") == {
        "command": "age_year", "year": 2005}
    assert p("somvaar se pehle kaun sa din")["direction"] == -1
    assert "Before Monday comes Sunday" in _run(
        "somvaar se pehle kaun sa din")
    dictated = clean_dictation("somvaar se pehle kaun sa din")["text"]
    assert p(dictated) == p("somvaar se pehle kaun sa din")
    assert "Before March comes February" in _run(
        "march se pehle kaun sa mahina")
    assert "After December comes January" in _run(
        "december ke baad saal kaun sa mahina aata")
    assert p("170 cm feet inch me kitna") == {
        "command": "feet_inch", "cm": 170.0}
    assert "5 feet 6.9 inches" in _run("170 cm feet inch me kitna")
    assert p("5 ft 6 in cm me kitna")[
        "expression"] == "((5)*12+(6))*2.54"
    assert p("150 pound kg me kitna")["command"] == "convert"
    assert p("10 km mile me kitna")["command"] == "convert"
    assert p("5 mile km me kitna")["command"] == "convert"
    assert p("2 acre square feet kitna")[
        "expression"] == "(2)*43560"
    assert p("1000 square feet acre me")[
        "expression"] == "(1000)/43560"
    dictated = clean_dictation("1000 square feet acre me")["text"]
    assert p(dictated) == p("1000 square feet acre me")
    assert p("2.5 litre ml me badlo")["expression"] == "(2.5)*1000"
    assert p("750 gram kilo me kitna")["expression"] == "(750)/1000"
    for spoken in ("2.5 litre ml me badlo",
                   "750 gram kilo me kitna",
                   "100 fahrenheit celsius me kitna",
                   "37 celsius fahrenheit kitna"):
        dictated = clean_dictation(spoken)["text"]
        assert p(dictated) == p(spoken), (spoken, dictated)
    assert p("speed 80 km ghanta 240 km kitna time lagega") == {
        "command": "sdt_calc", "kind": "time", "a": 240.0, "b": 80.0}
    assert "3 hours" in _run("speed 80 km ghanta 240 km kitna time lagega")
    assert p("kamra 12 by 10 feet area kitna") == {
        "command": "geometry", "kind": "area_rectangle",
        "a": 12.0, "b": 10.0}
    assert p("deewar 10 feet unchi 12 feet chaudi paint area")[
        "kind"] == "area_rectangle"


def test_text_action_timer_twins_and_blocked():
    # Root: uppercase filler is not part of the text.
    assert p("uppercase me likho sangam") == {
        "command": "case_text", "kind": "uppercase", "text": "sangam"}
    assert _run("uppercase me likho sangam") == "SANGAM"
    assert p("akshar ginno sangam") == {
        "command": "char_count", "text": "sangam"}
    assert "6 characters" in _run("akshar ginno sangam")
    assert p("bade akshar me badlo hello world") == {
        "command": "case_text", "kind": "uppercase",
        "text": "hello world"}
    assert p("pasa phenko number batao") == {"command": "dice_roll"}
    assert p("random number 50 se 100 ke beech") == {
        "command": "random_number", "lo": 50, "hi": 100}
    assert p("1 se 100 random number chuno") == {
        "command": "random_number", "lo": 1, "hi": 100}
    assert p("namaskar sangam")["kind"] == "hello"
    assert p("good morning sangam")["kind"] == "hello"
    assert p("shubh ratri sangam")["kind"] == "night"
    assert p("dhanyavaad sangam bahut madad hui")["kind"] == "thanks"
    assert p("tumhara naam kya hai sangam")["kind"] == "identity"
    assert p("timer 25 minute ka lagao")["timer_seconds"] == 1500
    assert p("pomodoro timer 25 minute lagao")["timer_seconds"] == 1500
    # Root: bare-clock reminder keeps its due time.
    assert p("reminder kal 9 baje meeting hai") == {
        "command": "reminder", "title": "meeting",
        "due": {"kind": "day_at", "day": "tomorrow",
                "hour": 9, "minute": 0}}
    assert p("volume kam karo awaz") == {"command": "os_unavailable"}
    assert p("light mode lagao") == {
        "command": "theme", "value": "light"}
    # Blocked exact / prose guards stay unanswered.
    assert p("ek glass paani kitne ml hota hai") is None
    assert p("ek katori chawal kitne gram") is None
    assert p("chai me kitni cheeni dalu") is None
    assert p("petrol price aaj kya hai") is None
    assert p("aaj mausam kaisa rahega") is None
    assert p("mahina kharcha 18000 roz ka average kitna") is None
    assert p("tume kisne banaya hai") is None
    assert p("salary badhane ke liye boss se kya kahu") is None
    assert p("explain gravity") is None


def test_js_candidate_parity():
    stubs = """
globalThis.localStorage = { getItem: () => null, setItem: () => {},
  removeItem: () => {} };
globalThis.window = { addEventListener() {}, location: { hostname: 'localhost', port: '8001' } };
globalThis.document = { dispatchEvent: () => {}, addEventListener: () => {},
  createElement: () => ({ set innerHTML(v) { this.value = v; }, value: '' }),
  getElementById: () => null, querySelector: () => null };
"""
    cases = [
        'bijli bill 1450 chaar logo me baanto har ek kitna',
        'rent 12000 teen roommate barabar kitna kitna',
        '500 rupaye me 3 kilo aalu 40 kilo baki kitna',
        '500 rupaye me 3 kg aalu 40 kg baki kitna',
        'do darjan kele 60 darjan kul kitna',
        '2 dozen kele 60 dozen kul kitna',
        'ek dozen ande 72 ke 18 ande kitne ke',
        'bus ticket 25 ka 6 ticket kitna',
        'train ticket 450 ka do logo ka kul',
        'movie ticket 200 ki 4 ticket total kitna',
        'chai 15 ki 8 chai kul kitna hua',
        'samosa 12 ka 10 samose kitne',
        'petrol 105 rupaye litre 7 litre kitna',
        'petrol 105 rupaye litre 7 L kitna',
        'diesel 92 litre 15 litre total',
        'gas cylinder 903 ka saal me 8 cylinder kul',
        'internet 599 mahina 3 mahine ka plan kitna',
        'bijli unit 7 rupaye 180 unit bill kitna',
        'paani bill 300 mahina saal ka kitna',
        'dukaan kiraya 15000 mahina 2 saal kitna',
        'salary 45000 se 20 percent bachat kitni',
        'salary 45000 se 20% bachat kitni',
        '12000 ka phone 10 percent discount final price',
        '800 par 18 percent gst kul kitna dena',
        'gst 18 percent 5000 par kitna tax',
        '10000 udhaar 2500 wapas baki kitna',
        'roz kharcha 350 hafte ka kul kitna',
        'ek saal me 5000 mahina jama kul kitna hoga',
        '1 saal me 5000 mahina jama kul kitna hoga',
        '3 kilo tamatar 30 kilo aur 2 kilo pyaaz 35 kilo kul',
        '3 kg tamatar 30 kg aur 2 kg pyaaz 35 kg kul',
        'cheeni 42 kilo 5 kilo aur chai 200 kul bill',
        'note badlo 2000 ke 500 wale kitne note',
        '100 ke note 13 hai kul kitne rupaye',
        '225 ka vargmul nikalo', '5/8 ko decimal me badlo',
        '0.2 ko percent me badlo',
        '45 percent ko fraction me badlo',
        '45% ko fraction me badlo',
        'mode 2 3 3 5 3 kitna', 'prime hai ya nahi 29',
        'lcm 12 aur 18 ka', 'hcf 24 36 nikalo',
        'roman me 49 likho', '49 roman numeral me',
        'binary me 10 decimal kitna',
        '1010 binary decimal me kitna',
        'angle 45 degree kaisa kon hai', 'angle 45° kaisa kon hai',
        'nyun kon kitne degree tak hota',
        'adhik kon matlab kitne degree',
        'trikon do kon 50 60 teesra kitna',
        'ayat lambai 8 chaudai 5 parimap',
        'vrit vyas 14 trijya kitni',
        'x minus 7 barabar 15 x kitna',
        '3x barabar 27 x ki value', '3x = 27 x ki value',
        'marks 80 me se 64 percent', 'marks 80 me se 64%',
        'percent nikalo 64 out of 80', 'pahada 13 ka sunao',
        '1 se 50 tak yog kitna',
        'pehle 20 sankhyaon ka yog kitna',
        '2 ki ^ 10 kitna', 'tan 45° kitna',
        'kal kaun si tarikh hogi', 'abhi time kya hua hai',
        'is saal leap year hai kya',
        'april mahine me kitne din',
        'ek din me kitne minute hote',
        'pauna ghanta minute me kitna',
        '¾ ghanta minute me kitna',
        'raat 10 se subah 6 kitne ghante soya',
        'meri age 2005 me born kitni hogi',
        'somvaar se pehle kaun sa din',
        'monday se pehle kaun sa din',
        'march se pehle kaun sa mahina',
        'december ke baad saal kaun sa mahina aata',
        '170 cm feet inch me kitna', '5 ft 6 in cm me kitna',
        '150 pound kg me kitna', '10 km mile me kitna',
        '5 mile km me kitna', '2 acre square feet kitna',
        '1000 square feet acre me', '1000 ft² acre me',
        '2.5 litre ml me badlo', '2.5 L ml me badlo',
        '750 gram kilo me kitna', '750 g kilo me kitna',
        '100 °F celsius me kitna', '37 °C fahrenheit kitna',
        'speed 80 km ghanta 240 km kitna time lagega',
        'kamra 12 by 10 feet area kitna',
        'deewar 10 feet unchi 12 feet chaudi paint area',
        'akshar ginno sangam',
        'bade akshar me badlo hello world',
        'uppercase me likho sangam',
        'pasa phenko number batao',
        'random number 50 se 100 ke beech',
        '1 se 100 random number chuno',
        'namaskar sangam', 'good morning sangam',
        'shubh ratri sangam',
        'dhanyavaad sangam bahut madad hui',
        'tumhara naam kya hai sangam',
        'volume kam karo awaz', 'light mode lagao',
        'timer 25 minute ka lagao',
        'pomodoro timer 25 minute lagao',
        'reminder kal 9 baje meeting hai',
        'explain gravity']
    script = stubs + """
const m = await import('./mainfiles/frontend/js/features/chat/instant_commands.js');
console.log(JSON.stringify(""" + (json.dumps(cases)) + """
  .map((t) => m.isInstantCandidate(t))));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script], cwd=_ROOT,
        capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1]) == \
        [True] * (len(cases) - 1) + [False]
