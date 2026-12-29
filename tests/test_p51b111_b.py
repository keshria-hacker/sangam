"""P51B111-B: fresh chat/voice sweep twins + hijack.

Probe (138 phrases, Hinglish + English, typed and
dictated-then-chat) found 29 answered and 109 falling
through, incl. 1 hijack: "note wala note badal do
sangam" saved a note titled with the management order
(badal/do missing from the b110 root guards; it now
routes onward, creates nothing), and "alarm set karo
subah 5 baje uthna hai sangam" kept "sangam" in the
reminder title (root strip). 95 were fresh twins of
answered forms (bill/salary mahina, roz/ghanta/km
counts, kilo/litre/dozen price-first, study batao/
sangam orders, calendar facts, sangam-suffix units,
bare voice orders). The 15 remaining after the fix are
the blocked list: live price/match/weather, medical/
advice/prose, unknown/future, vessel size, and note/
reminder management orders with no instant path.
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


def test_money_twins():
    cases = {
        "bijli bill 900 mahina 6 mahine kul kitna": "(900)*(6)",
        "paani bill 200 mahina saal kul kitna": "(200)*12",
        "gas bill 500 mahina 4 mahine total batao": "(500)*(4)",
        "cook salary 6000 mahina saal kul kitna": "(6000)*12",
        "salary 45000 mahina saal kul kitna hoga": "(45000)*12",
        "kiraya 8000 mahina 11 mahine kul kitna": "(8000)*(11)",
        "doodh kharcha roz 60 30 din kul kitna": "(60)*(30)",
        "bus bhada roz 40 college 25 din kul kitna": "(40)*(25)",
        "chai 15 roz 30 din kul kitna": "(15)*(30)",
        "hostel kamra 300 roz 10 din kul kitna": "(300)*(10)",
        "mazdoor 500 roz 6 din kul kitna dena": "(500)*(6)",
        "mistri 800 roz 5 din kul kitna hua": "(800)*(5)",
        "plumber 400 ghanta 3 ghante kul kitna": "(400)*(3)",
        "taxi 25 km 12 km kul bhada kitna": "(25)*(12)",
        "rickshaw 15 km 8 km kul kitna hua": "(15)*(8)",
        "courier 80 packet 5 packet kul kitna": "(80)*(5)",
        "mithaas 600 kilo 2 kilo kul kitna hua": "(600)*(2)",
        "aam 120 kilo 3 kilo kul kitna dena": "(120)*(3)",
        "kela 60 dozen 2 dozen kul kitna hua": "(60)*(2)",
        "samosa 15 ka 10 samosa kul kitna": "(15)*(10)",
        "doodh 60 litre 2 litre kul kitna dena": "(60)*(2)",
        "doodh 60 L 2 L kul kitna dena": "(60)*(2)",
        "ghee 700 kilo 1 kilo kul kitna hua": "(700)*(1)",
        "cheeni 42 kg 5 kg kul kitna hua": "(42)*(5)",
        "kurta 1200 discount 25 percent dena kitna":
            "(1200)-((25/100)*(1200))",
        "kurta 1200 discount 25% dena kitna":
            "(1200)-((25/100)*(1200))",
        "ghadi 3000 par 15 percent chhoot ke baad kitna":
            "(3000)-((15/100)*(3000))",
        "fridge 24000 12 mahine kist har mahina kitna":
            "(24000)/(12)",
        "tv 36000 18 mahine emi mahina kitna padega":
            "(36000)/(18)",
        "karz 10000 byaaj 12 percent saal byaaj kitna":
            "(10000)*(12/100)",
        "fd jama 50000 byaaj 7 percent 2 saal kul byaaj "
        "kitna": "(50000)*(7/100)*(2)",
        "tuition fees 36000 saal mahina hisaab kitna":
            "(36000)/12",
        "metro bhada 50 aana jaana kul kitna": "(50)*2",
        "auto bhada 120 ek taraf dono taraf kul kitna":
            "(120)*2",
    }
    for text, expression in cases.items():
        assert p(text) == {"command": "calculate",
                           "expression": expression}, text
    assert p("party kharcha 5000 10 dost barabar hissa "
             "kitna") == {"command": "divided_among",
                          "amount": 5000.0, "people": 10}
    assert p("flat kiraya 18000 4 dost barabar hissa "
             "kitna") == {"command": "divided_among",
                          "amount": 18000.0, "people": 4}
    assert p("bike petrol 5 litre 250 km chali mileage "
             "kitna") == {"command": "mileage_calc",
                          "distance": 250.0, "fuel": 5.0}
    assert "= 5400" in _run(
        "bijli bill 900 mahina 6 mahine kul kitna")
    assert "50 km per litre" in _run(
        "bike petrol 5 litre 250 km chali mileage kitna")
    dictated = clean_dictation(
        "kurta barah sau discount pachchees percent dena kitna"
    )["text"]
    assert p(dictated) == {
        "command": "calculate",
        "expression": "(1200)-((25/100)*(1200))"}, dictated


def test_study_twins():
    assert p("18 aur 24 ka mahattam samapvartak batao") == {
        "command": "gcd_lcm", "kind": "gcd", "a": 18, "b": 24}
    assert p("6 aur 8 ka laghuttam samapvartya batao") == {
        "command": "gcd_lcm", "kind": "lcm", "a": 6, "b": 8}
    assert p("31 abhajya sankhya hai ya nahi") == {
        "command": "prime_check", "value": 31}
    assert "Yes, 31 is a prime" in _run(
        "31 abhajya sankhya hai ya nahi")
    assert p("marks 380 kul 400 percent kitna bana sangam") == {
        "command": "marks_percent", "got": 380.0, "total": 400.0}
    assert p("trikon ke kon 50 60 teesra kon batao") == {
        "command": "calculate", "expression": "180-(50)-(60)"}
    for text, kind in (
            ("vritt paridhi trijya 14 kitni hogi sangam",
             "circumference"),
            ("vritt kshetraphal trijya 10 kitna hoga sangam",
             "area_circle"),
            ("ghana aaytan bhuja 5 kitna hoga sangam",
             "volume_cube")):
        assert p(text)["kind"] == kind, text
    assert p("3x barabar 21 x kitna hoga sangam") == {
        "command": "calculate", "expression": "(21)/(3)"}
    assert p("x jod 7 barabar 20 x kitna hoga") == {
        "command": "calculate", "expression": "(20)-(7)"}
    assert p("bhinn 1/2 ko percent me badlo sangam") == {
        "command": "fraction_calc", "kind": "percent",
        "a": 1, "b": 2}
    assert p("0.25 ko percent me badlo sangam batao") == {
        "command": "calculate", "expression": "(0.25)*100"}
    assert p("lx ka matlab number kitna hai sangam") == {
        "command": "roman_value", "text": "LX"}
    assert "is 60" in _run("lx ka matlab number kitna hai sangam")
    assert p("tan 45 degree value kitna hoga sangam") == {
        "command": "trig", "kind": "tan", "degrees": 45.0}
    assert p("table sunao 17 ka sangam batao") == {
        "command": "times_table", "value": 17}
    assert p("9 ka pahada batao sangam jaldi") == {
        "command": "times_table", "value": 9}
    assert p("15 percent 200 ka kitna hota hai") == {
        "command": "calculate", "expression": "(15/100)*(200)"}
    assert p("ek se das tak jod kitna hota hai") == {
        "command": "calculate",
        "expression": "((1)+(10))*((10)-(1)+1)/2"}
    assert "= 55" in _run("ek se das tak jod kitna hota hai")


def test_date_unit_twins():
    assert p("kal konsa din hoga batao sangam") == {
        "command": "date", "offset_days": 1}
    assert p("aaj din kya hai sangam batao") == {
        "command": "date", "offset_days": 0}
    assert p("parso konsa din hoga sangam") == {
        "command": "date", "offset_days": 2}
    assert p("abhi time kya hai sangam batao") == {
        "command": "time"}
    for text, kind, shown in (
            ("hafte me kitne din hote hain sangam",
             "week_days", "7 days"),
            ("din me kitne ghante hote hain sangam",
             "day_hours", "24 hours"),
            ("ghante me kitne minute hote hain",
             "hour_minutes", "60 minutes"),
            ("minute me kitne second hote hain sangam",
             "minute_seconds", "60 seconds"),
            ("saal me kitne mahine me 31 din hote hain",
             "months_31_days", "7 months")):
        assert p(text) == {"command": "calendar_fact",
                           "kind": kind}, text
        assert shown in _run(text), text
    assert p("janm saal 2005 umar kitni hogi abhi sangam") == {
        "command": "age_year", "year": 2005}
    assert p("2028 leap year hai kya sangam batao") == {
        "command": "leap_year", "year": 2028}
    assert p("120 minute kitne ghante hue batao sangam") == {
        "command": "duration_split", "kind": "minute",
        "value": 120}
    assert p("14 din kitne hafte hue batao sangam") == {
        "command": "calculate", "expression": "(14)/7"}
    cases = {
        "5 inch cm me kitna hoga sangam": "(5)*2.54",
        "250 cm meter me kitna hoga sangam": "(250)/100",
        "3 meter feet me kitna hoga sangam": "(3)/0.3048",
        "2 ton kilo me kitna hota hai sangam": "(2)*1000",
        "750 ml litre me kitna hoga sangam": "(750)/1000",
        "750 ml L me kitna hoga sangam": "(750)/1000",
        "3 dozen kitne piece hote hain sangam": "(3)*12",
        "10 km meter me kitna hota hai sangam": "(10)*1000",
        "5000 meter km me kitna hoga sangam": "(5000)/1000",
        "6 feet inch me kitne hote hain sangam": "(6)*12",
        "60 inch feet me kitna hoga sangam": "(60)/12",
        "5 hectare square meter me kitna sangam": "(5)*10000",
        "10 kilo gram me kitna hota hai sangam": "(10)*1000",
        "10 kg gram me kitna hota hai sangam": "(10)*1000",
        "2 litre ml me kitna hoga sangam": "(2)*1000",
        "2 L ml me kitna hoga sangam": "(2)*1000",
        "36 inch feet me kitne hote hain": "(36)/12",
    }
    for text, expression in cases.items():
        assert p(text) == {"command": "calculate",
                           "expression": expression}, text
    assert p("plot 20 feet 50 feet kshetraphal kitna hoga "
             "sangam") == {"command": "geometry",
                           "kind": "area_rectangle",
                           "a": 20.0, "b": 50.0}


def test_text_voice_and_blocked():
    assert p("sikka uchhalo sangam batao") == {
        "command": "coin_flip"}
    assert p("coin toss karo sangam batao") == {
        "command": "coin_flip"}
    assert p("pranam sangam kaise ho tum") == {
        "command": "greeting", "kind": "status"}
    assert p("tum kaun ho sangam batao jaldi") == {
        "command": "greeting", "kind": "identity"}
    assert p("awaz tez karo sangam") == {
        "command": "os_unavailable"}
    assert p("awaz badhao sangam jaldi") == {
        "command": "os_unavailable"}
    assert p("mic chalu karo sangam") == {
        "command": "listening_status"}
    assert p("sunna shuru karo sangam") == {
        "command": "listening_status"}
    assert p("theme badlo sangam light karo") == {
        "command": "theme", "value": "light"}
    assert p("bolna band karo sangam abhi") == {
        "command": "spoken_replies", "value": False}
    assert p("chup karo sangam abhi jaldi") == {
        "command": "stop"}
    assert p("rukho sangam bolna band karo") == {
        "command": "stop"}
    alarm = p("alarm set karo subah 5 baje uthna hai sangam")
    assert alarm["command"] == "reminder"
    assert alarm["title"] == "uthna"
    assert alarm["due"] == {"kind": "next_at", "hour": 5,
                            "minute": 0}
    for text in ("note wala note hatao sangam",
                 "reminder wala reminder delete karo",
                 "note wala note mitao sangam",
                 "reminder wala reminder band karo sangam",
                 "note wala note badal do sangam",
                 "reminder wala reminder badal do sangam",
                 "aaj sona ka daam kitna hai sangam",
                 "kal match kaun jeetega sangam",
                 "mujhe bukhar hai konsi goli lu",
                 "mera dost kahan hai abhi sangam",
                 "ek katori chawal kitne gram hota hai",
                 "boss ko resign kaise bolu sangam",
                 "ek kavita likho sangam mere liye",
                 "meri kismat kab khulegi sangam",
                 "aaj hawa kaisi hai bahar sangam",
                 "explain photosynthesis"):
        assert p(text) is None, text
    # Controls: real note/reminder creates still work.
    assert p("note banao kal doodh lena hai") == {
        "command": "note", "text": "kal doodh lena hai"}
    assert p("reminder kal shaam 6 baje gym jaana hai")[
        "command"] == "reminder"
    assert p("yaad rakho kal meeting hai") == {
        "command": "note", "text": "kal meeting hai"}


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
        'bijli bill 900 mahina 6 mahine kul kitna',
        'paani bill 200 mahina saal kul kitna',
        'gas bill 500 mahina 4 mahine total batao',
        'cook salary 6000 mahina saal kul kitna',
        'salary 45000 mahina saal kul kitna hoga',
        'kiraya 8000 mahina 11 mahine kul kitna',
        'doodh kharcha roz 60 30 din kul kitna',
        'bus bhada roz 40 college 25 din kul kitna',
        'chai 15 roz 30 din kul kitna',
        'hostel kamra 300 roz 10 din kul kitna',
        'mazdoor 500 roz 6 din kul kitna dena',
        'mistri 800 roz 5 din kul kitna hua',
        'plumber 400 ghanta 3 ghante kul kitna',
        'taxi 25 km 12 km kul bhada kitna',
        'rickshaw 15 km 8 km kul kitna hua',
        'courier 80 packet 5 packet kul kitna',
        'mithaas 600 kilo 2 kilo kul kitna hua',
        'aam 120 kilo 3 kilo kul kitna dena',
        'kela 60 dozen 2 dozen kul kitna hua',
        'samosa 15 ka 10 samosa kul kitna',
        'doodh 60 litre 2 litre kul kitna dena',
        'doodh 60 L 2 L kul kitna dena',
        'ghee 700 kilo 1 kilo kul kitna hua',
        'cheeni 42 kg 5 kg kul kitna hua',
        'party kharcha 5000 10 dost barabar hissa kitna',
        'flat kiraya 18000 4 dost barabar hissa kitna',
        'kurta 1200 discount 25 percent dena kitna',
        'kurta 1200 discount 25% dena kitna',
        'ghadi 3000 par 15 percent chhoot ke baad kitna',
        'fridge 24000 12 mahine kist har mahina kitna',
        'tv 36000 18 mahine emi mahina kitna padega',
        'karz 10000 byaaj 12 percent saal byaaj kitna',
        'fd jama 50000 byaaj 7 percent 2 saal kul byaaj kitna',
        'tuition fees 36000 saal mahina hisaab kitna',
        'bike petrol 5 litre 250 km chali mileage kitna',
        'metro bhada 50 aana jaana kul kitna',
        'auto bhada 120 ek taraf dono taraf kul kitna',
        '18 aur 24 ka mahattam samapvartak batao',
        '6 aur 8 ka laghuttam samapvartya batao',
        '31 abhajya sankhya hai ya nahi',
        'marks 380 kul 400 percent kitna bana sangam',
        'trikon ke kon 50 60 teesra kon batao',
        'vritt paridhi trijya 14 kitni hogi sangam',
        'vritt kshetraphal trijya 10 kitna hoga sangam',
        'ghana aaytan bhuja 5 kitna hoga sangam',
        '3x barabar 21 x kitna hoga sangam',
        'x jod 7 barabar 20 x kitna hoga',
        'bhinn 1/2 ko percent me badlo sangam',
        '0.25 ko percent me badlo sangam batao',
        'lx ka matlab number kitna hai sangam',
        'tan 45 degree value kitna hoga sangam',
        'table sunao 17 ka sangam batao',
        '9 ka pahada batao sangam jaldi',
        '15 percent 200 ka kitna hota hai',
        'ek se das tak jod kitna hota hai',
        'kal konsa din hoga batao sangam',
        'aaj din kya hai sangam batao',
        'parso konsa din hoga sangam',
        'abhi time kya hai sangam batao',
        'hafte me kitne din hote hain sangam',
        'din me kitne ghante hote hain sangam',
        'ghante me kitne minute hote hain',
        'minute me kitne second hote hain sangam',
        'saal me kitne mahine me 31 din hote hain',
        'janm saal 2005 umar kitni hogi abhi sangam',
        '2028 leap year hai kya sangam batao',
        '120 minute kitne ghante hue batao sangam',
        '14 din kitne hafte hue batao sangam',
        '5 inch cm me kitna hoga sangam',
        '250 cm meter me kitna hoga sangam',
        '3 meter feet me kitna hoga sangam',
        '2 ton kilo me kitna hota hai sangam',
        '750 ml litre me kitna hoga sangam',
        '750 ml L me kitna hoga sangam',
        '3 dozen kitne piece hote hain sangam',
        '10 km meter me kitna hota hai sangam',
        '5000 meter km me kitna hoga sangam',
        '6 feet inch me kitne hote hain sangam',
        '60 inch feet me kitna hoga sangam',
        '5 hectare square meter me kitna sangam',
        '10 kilo gram me kitna hota hai sangam',
        '10 kg gram me kitna hota hai sangam',
        '2 litre ml me kitna hoga sangam',
        '2 L ml me kitna hoga sangam',
        '36 inch feet me kitne hote hain',
        'plot 20 feet 50 feet kshetraphal kitna hoga sangam',
        'sikka uchhalo sangam batao',
        'coin toss karo sangam batao',
        'pranam sangam kaise ho tum',
        'tum kaun ho sangam batao jaldi',
        'awaz tez karo sangam', 'awaz badhao sangam jaldi',
        'mic chalu karo sangam', 'sunna shuru karo sangam',
        'theme badlo sangam light karo',
        'bolna band karo sangam abhi',
        'chup karo sangam abhi jaldi',
        'rukho sangam bolna band karo',
        'alarm set karo subah 5 baje uthna hai sangam',
        'explain photosynthesis']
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
