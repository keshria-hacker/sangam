"""P51B110-B: fresh chat/voice sweep twins + hijacks.

Probe (154 phrases, Hinglish + English, typed and
dictated-then-chat) found 30 answered and 124 falling
through, incl. 2 hijacks: "note wala note delete karo
sangam" saved a note and "reminder wala reminder band
karo" created a due-less reminder, both titled with the
management order (root guards in the bare note/reminder
grammars; they route onward, create nothing). 104 were
fresh twins of answered forms (library/mobile/internet
mahina, sabzi/auto/akhbaar roz, kilo/litre price-first,
discount/kist/byaaj, mahattam/laghuttam/abhajya,
geometry parimap/aaytan, calendar hafte-ghante/saal-din,
exact-factor units, sikka/coin sangam, set-karo
timer/alarm, bare voice orders). The 20 remaining are
the blocked list: live score/price/weather/share,
medical/advice/prose, vessel/handful size, month-weeks
unstated, naam-yaad, gana/joke prose, note/reminder/
title management orders with no instant path.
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
        "library membership 300 mahina 6 mahine kul kitna":
            "(300)*(6)",
        "mobile recharge 299 mahina saal kul kitna": "(299)*12",
        "internet bill 799 mahina 12 mahine total batao":
            "(799)*(12)",
        "bai salary 4000 mahina saal kul kitna": "(4000)*12",
        "sabzi kharcha roz 120 30 din kul kitna": "(120)*(30)",
        "auto bhada roz 80 school 22 din kul kitna": "(80)*(22)",
        "akhbaar 10 roz 30 din kul kitna": "(10)*(30)",
        "hotel kamra 2000 roz 3 din kul kitna": "(2000)*(3)",
        "parking 30 ghanta 5 ghante kul kitna": "(30)*(5)",
        "gas cylinder 900 ka 8 cylinder kul kitna": "(900)*(8)",
        "train ticket 450 ek 4 ticket kul kitna": "(450)*(4)",
        "movie ticket 250 ka 5 dost kul kitna hua": "(250)*(5)",
        "paani tanker 600 ka 4 tanker kul kitna": "(600)*(4)",
        "ande 70 dozen 3 dozen kul kitna": "(70)*(3)",
        "bijli unit 250 rate 7 unit kul bill kitna": "(250)*(7)",
        "dhaba khana 180 thali 4 thali kul kitna": "(180)*(4)",
        "maggi 14 ka ek 12 maggi kul kitna": "(14)*(12)",
        "pen 20 ka 10 pen kul paisa kitna": "(20)*(10)",
        "copy 60 ki 5 copy kul kitna hua": "(60)*(5)",
        "atta 45 kilo 10 kilo kul paisa kitna": "(45)*(10)",
        "atta 45 kg 10 kg kul paisa kitna": "(45)*(10)",
        "chini 45 kilo 2 kilo kul kitna hua": "(45)*(2)",
        "chai patti 400 kilo aadha kilo kitna paisa":
            "(400)*(0.5)",
        "tel 180 litre 3 litre kul kitna dena": "(180)*(3)",
        "petrol 105 litre 5 litre bharwaya kul kitna":
            "(105)*(5)",
        "petrol 105 L 5 L bharwaya kul kitna": "(105)*(5)",
        "diesel 92 litre 20 litre kul paisa kitna": "(92)*(20)",
        "shirt 1500 discount 20 percent dena kitna":
            "(1500)-((20/100)*(1500))",
        "shirt 1500 discount 20% dena kitna":
            "(1500)-((20/100)*(1500))",
        "jute 2000 par 10 percent chhoot ke baad kitna":
            "(2000)-((10/100)*(2000))",
        "mobile 18000 12 mahine kist har mahina kitna":
            "(18000)/(12)",
        "laptop 60000 24 mahine emi mahina kitna padega":
            "(60000)/(24)",
        "udhaar 5000 byaaj 2 percent mahina byaaj kitna":
            "(5000)*(2/100)/12",
        "bank jama 20000 byaaj 6 percent 3 saal kul byaaj "
        "kitna": "(20000)*(6/100)*(3)",
        "school fees 25000 saal mahina hisaab kitna":
            "(25000)/12",
        "hostel fees 60000 saal mahina kitna padega":
            "(60000)/12",
        "rickshaw bhada 60 aana jaana kul kitna": "(60)*2",
        "cab bhada 300 ek taraf dono taraf kul kitna": "(300)*2",
    }
    for text, expression in cases.items():
        assert p(text) == {"command": "calculate",
                           "expression": expression}, text
    assert p("gift 2400 ka 6 dost barabar hissa kitna") == {
        "command": "divided_among", "amount": 2400.0, "people": 6}
    assert p("kamra kiraya 12000 3 roommate barabar hissa "
             "kitna") == {"command": "divided_among",
                          "amount": 12000.0, "people": 3}
    assert p("car petrol 10 litre 150 km chali mileage "
             "kitna") == {"command": "mileage_calc",
                          "distance": 150.0, "fuel": 10.0}
    assert "= 1800" in _run(
        "library membership 300 mahina 6 mahine kul kitna")
    assert "15 km per litre" in _run(
        "car petrol 10 litre 150 km chali mileage kitna")
    dictated = clean_dictation(
        "shirt pandrah sau discount bees percent dena kitna"
    )["text"]
    assert p(dictated) == {
        "command": "calculate",
        "expression": "(1500)-((20/100)*(1500))"}, dictated


def test_study_twins():
    assert p("12 aur 18 ka mahattam samapvartak kitna") == {
        "command": "gcd_lcm", "kind": "gcd", "a": 12, "b": 18}
    assert p("4 aur 6 ka laghuttam samapvartya kitna") == {
        "command": "gcd_lcm", "kind": "lcm", "a": 4, "b": 6}
    assert p("29 abhajya sankhya hai kya") == {
        "command": "prime_check", "value": 29}
    assert "Yes, 29 is a prime" in _run(
        "29 abhajya sankhya hai kya")
    assert p("marks 450 kul 500 percent kitna bana") == {
        "command": "marks_percent", "got": 450.0, "total": 500.0}
    assert p("average nikalo 10 20 30 ka") == {
        "command": "calculate",
        "expression": "((10)+(20)+(30))/3"}
    assert p("trikon ke kon 60 70 teesra kon kitna") == {
        "command": "calculate", "expression": "180-(60)-(70)"}
    for text, kind in (
            ("vritt paridhi trijya 7 kitni hogi",
             "circumference"),
            ("vritt kshetraphal trijya 7 kitna hoga",
             "area_circle"),
            ("varg parimap bhuja 9 kitna hoga",
             "perimeter_square"),
            ("ghana aaytan bhuja 4 kitna hoga", "volume_cube")):
        assert p(text)["kind"] == kind, text
    assert p("ayat parimap lambai 10 chaudai 6 kitna") == {
        "command": "geometry", "kind": "perimeter_rectangle",
        "a": 10.0, "b": 6.0}
    assert "is 32" in _run("ayat parimap lambai 10 chaudai 6 "
                           "kitna")
    assert p("2x barabar 10 x kitna hoga") == {
        "command": "calculate", "expression": "(10)/(2)"}
    assert p("x jod 5 barabar 12 x kitna") == {
        "command": "calculate", "expression": "(12)-(5)"}
    assert p("bhinn 3/4 ko percent me badlo") == {
        "command": "fraction_calc", "kind": "percent",
        "a": 3, "b": 4}
    assert p("0.5 ko percent me badlo sangam") == {
        "command": "calculate", "expression": "(0.5)*100"}
    assert p("xl ka matlab number kitna hai") == {
        "command": "roman_value", "text": "XL"}
    assert p("cos 90 degree value kitna hoga") == {
        "command": "trig", "kind": "cos", "degrees": 90.0}
    assert p("table sunao 13 ka sangam") == {
        "command": "times_table", "value": 13}
    assert p("7 ka pahada batao sangam") == {
        "command": "times_table", "value": 7}


def test_date_unit_twins():
    assert p("kal konsa din hoga sangam") == {
        "command": "date", "offset_days": 1}
    assert p("aaj ki date kya hai sangam") == {
        "command": "date", "offset_days": 0}
    assert p("parso date kya hogi batao") == {
        "command": "date", "offset_days": 2}
    assert p("abhi samay kya hai sangam") == {"command": "time"}
    assert p("hafte me kitne ghante hote hain") == {
        "command": "calendar_fact", "kind": "week_hours"}
    assert "168 hours" in _run("hafte me kitne ghante hote hain")
    assert p("saal me kitne din hote hain sangam") == {
        "command": "calendar_fact", "kind": "year_days"}
    assert "366 in a leap year" in _run(
        "saal me kitne din hote hain sangam")
    assert p("janm saal 2000 umar kitni hogi abhi") == {
        "command": "age_year", "year": 2000}
    assert p("2024 leap year hai kya sangam") == {
        "command": "leap_year", "year": 2024}
    assert p("april mahine me kitne din hote hain") == {
        "command": "month_days", "month": "april", "year": None}
    assert p("june me kitne din hote hain sangam") == {
        "command": "month_days", "month": "june", "year": None}
    assert p("90 minute kitne ghante hue batao") == {
        "command": "duration_split", "kind": "minute",
        "value": 90}
    assert p("365 din kitne hafte hue batao") == {
        "command": "calculate", "expression": "(365)/7"}
    assert p("subah 9 se shaam 5 tak kitne ghante hue") == {
        "command": "time_diff", "start": 540, "end": 1020}
    assert p("raat 10 se subah 6 tak kitne ghante sone") == {
        "command": "time_diff", "start": 1320, "end": 360}
    assert "8 hours" in _run(
        "raat 10 se subah 6 tak kitne ghante sone")
    cases = {
        "10 inch cm me kitna hoga": "(10)*2.54",
        "100 cm meter me kitna hoga": "(100)/100",
        "2 meter feet me kitna hoga": "(2)/0.3048",
        "1 ton kilo me kitna hota hai": "(1)*1000",
        "500 ml litre me kitna hoga": "(500)/1000",
        "500 ml L me kitna hoga": "(500)/1000",
        "2 dozen kitne piece hote hain": "(2)*12",
        "5 km meter me kitna hota hai": "(5)*1000",
        "2000 meter km me kitna hoga": "(2000)/1000",
        "3 feet inch me kitne hote hain": "(3)*12",
        "72 inch feet me kitna hoga": "(72)/12",
        "1 acre square feet me kitna hota hai": "(1)*43560",
        "10 hectare square meter me kitna": "(10)*10000",
        "5 kilo gram me kitna hota hai": "(5)*1000",
        "5 kg gram me kitna hota hai": "(5)*1000",
    }
    for text, expression in cases.items():
        assert p(text) == {"command": "calculate",
                           "expression": expression}, text
    assert p("speed 60 km ghanta 30 minute doori kitni") == {
        "command": "sdt_calc", "kind": "distance",
        "a": 60.0, "b": 0.5}
    assert p("doori 120 km speed 40 samay kitna lagega") == {
        "command": "sdt_calc", "kind": "time",
        "a": 120.0, "b": 40.0}
    assert p("kamra lambai 12 feet chaudai 10 feet "
             "kshetraphal kitna")["kind"] == "area_rectangle"
    assert p("plot 30 feet 40 feet kshetraphal kitna hoga")[
        "kind"] == "area_rectangle"


def test_text_voice_and_blocked():
    assert p("sikka uchhalo sangam") == {"command": "coin_flip"}
    assert p("coin toss karo sangam") == {"command": "coin_flip"}
    assert p("shabd ulta karo sangam") == {
        "command": "reverse_text", "text": "sangam"}
    assert p("bada akshar me likho sangam") == {
        "command": "case_text", "kind": "uppercase",
        "text": "sangam"}
    assert p("chhota akshar me likho SANGAM") == {
        "command": "case_text", "kind": "lowercase",
        "text": "sangam"}
    assert p("namaskar sangam kaise ho") == {
        "command": "greeting", "kind": "status"}
    assert p("tum kaun ho sangam batao") == {
        "command": "greeting", "kind": "identity"}
    assert p("awaz kam karo sangam") == {
        "command": "os_unavailable"}
    assert p("awaz band karo sangam") == {
        "command": "os_unavailable"}
    assert p("mic band karo sangam") == {
        "command": "listening_status"}
    assert p("sunna band karo sangam") == {
        "command": "listening_status"}
    assert p("theme badlo sangam dark karo") == {
        "command": "theme", "value": "dark"}
    assert p("bolna shuru karo sangam") == {
        "command": "spoken_replies", "value": True}
    assert p("chup ho jao sangam abhi") == {"command": "stop"}
    assert p("ruk jao sangam bolna band") == {"command": "stop"}
    assert p("yaad rakho mera dost ravi hai") == {
        "command": "note", "text": "mera dost ravi hai"}
    timer = p("timer set karo 10 minute chai ke liye")
    assert timer["command"] == "reminder"
    assert timer["timer_seconds"] == 600
    assert timer["title"] == "chai"
    alarm = p("alarm set karo subah 6 baje uthna hai")
    assert alarm["command"] == "reminder"
    assert alarm["due"] == {"kind": "next_at", "hour": 6,
                            "minute": 0}
    assert alarm["title"] == "uthna"
    for text in ("mahine me kitne hafte hote hain",
                 "mera naam yaad hai kya sangam",
                 "ek gana sunao sangam",
                 "hasao mujhe sangam joke sunao",
                 "aaj cricket score kya hai sangam",
                 "aaj petrol ka daam kitna hai",
                 "bukhar me konsi dawai lu sangam",
                 "mera phone kahan rakha hai sangam",
                 "ek glass paani kitne ml hota hai",
                 "kal exam me kya aayega sangam",
                 "share bazaar aaj upar jayega kya",
                 "kal baarish hogi ya nahi batao",
                 "mujhe naukri kab milegi sangam",
                 "ek mutthi namak kitne gram hota hai",
                 "boss ko chhutti ke liye kya bolu",
                 "lambi kahani likho sangam mere liye",
                 "note wala note delete karo sangam",
                 "reminder wala reminder band karo",
                 "title wala title badal do sangam",
                 "meri salary badhegi kya sangam",
                 "explain gravity"):
        assert p(text) is None, text
    # Controls: real note/reminder creates still work.
    assert p("note banao kal bazaar jaana hai") == {
        "command": "note", "text": "kal bazaar jaana hai"}
    assert p("reminder kal subah 7 baje dawai leni hai")[
        "command"] == "reminder"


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
        'library membership 300 mahina 6 mahine kul kitna',
        'mobile recharge 299 mahina saal kul kitna',
        'internet bill 799 mahina 12 mahine total batao',
        'sabzi kharcha roz 120 30 din kul kitna',
        'auto bhada roz 80 school 22 din kul kitna',
        'akhbaar 10 roz 30 din kul kitna',
        'hotel kamra 2000 roz 3 din kul kitna',
        'parking 30 ghanta 5 ghante kul kitna',
        'gas cylinder 900 ka 8 cylinder kul kitna',
        'train ticket 450 ek 4 ticket kul kitna',
        'movie ticket 250 ka 5 dost kul kitna hua',
        'paani tanker 600 ka 4 tanker kul kitna',
        'ande 70 dozen 3 dozen kul kitna',
        'bijli unit 250 rate 7 unit kul bill kitna',
        'dhaba khana 180 thali 4 thali kul kitna',
        'maggi 14 ka ek 12 maggi kul kitna',
        'pen 20 ka 10 pen kul paisa kitna',
        'copy 60 ki 5 copy kul kitna hua',
        'atta 45 kilo 10 kilo kul paisa kitna',
        'atta 45 kg 10 kg kul paisa kitna',
        'chai patti 400 kilo aadha kilo kitna paisa',
        'tel 180 litre 3 litre kul kitna dena',
        'petrol 105 L 5 L bharwaya kul kitna',
        'diesel 92 litre 20 litre kul paisa kitna',
        'gift 2400 ka 6 dost barabar hissa kitna',
        'kamra kiraya 12000 3 roommate barabar hissa kitna',
        'shirt 1500 discount 20 percent dena kitna',
        'shirt 1500 discount 20% dena kitna',
        'jute 2000 par 10 percent chhoot ke baad kitna',
        'mobile 18000 12 mahine kist har mahina kitna',
        'laptop 60000 24 mahine emi mahina kitna padega',
        'udhaar 5000 byaaj 2 percent mahina byaaj kitna',
        'bank jama 20000 byaaj 6 percent 3 saal kul byaaj kitna',
        'school fees 25000 saal mahina hisaab kitna',
        'hostel fees 60000 saal mahina kitna padega',
        'car petrol 10 litre 150 km chali mileage kitna',
        'rickshaw bhada 60 aana jaana kul kitna',
        'cab bhada 300 ek taraf dono taraf kul kitna',
        '12 aur 18 ka mahattam samapvartak kitna',
        '4 aur 6 ka laghuttam samapvartya kitna',
        '29 abhajya sankhya hai kya',
        'marks 450 kul 500 percent kitna bana',
        'average nikalo 10 20 30 ka',
        'trikon ke kon 60 70 teesra kon kitna',
        'vritt paridhi trijya 7 kitni hogi',
        'vritt kshetraphal trijya 7 kitna hoga',
        'varg parimap bhuja 9 kitna hoga',
        'ayat parimap lambai 10 chaudai 6 kitna',
        'ghana aaytan bhuja 4 kitna hoga',
        '2x barabar 10 x kitna hoga', 'x jod 5 barabar 12 x kitna',
        'bhinn 3/4 ko percent me badlo',
        '0.5 ko percent me badlo sangam',
        'xl ka matlab number kitna hai',
        'cos 90 degree value kitna hoga',
        'table sunao 13 ka sangam', '7 ka pahada batao sangam',
        'kal konsa din hoga sangam', 'aaj ki date kya hai sangam',
        'parso date kya hogi batao', 'abhi samay kya hai sangam',
        'hafte me kitne ghante hote hain',
        'saal me kitne din hote hain sangam',
        'janm saal 2000 umar kitni hogi abhi',
        '2024 leap year hai kya sangam',
        'april mahine me kitne din hote hain',
        'june me kitne din hote hain sangam',
        '90 minute kitne ghante hue batao',
        '365 din kitne hafte hue batao',
        'subah 9 se shaam 5 tak kitne ghante hue',
        'raat 10 se subah 6 tak kitne ghante sone',
        '10 inch cm me kitna hoga', '100 cm meter me kitna hoga',
        '2 meter feet me kitna hoga',
        '1 ton kilo me kitna hota hai',
        '500 ml litre me kitna hoga', '500 ml L me kitna hoga',
        '2 dozen kitne piece hote hain',
        '5 km meter me kitna hota hai',
        '2000 meter km me kitna hoga',
        '3 feet inch me kitne hote hain',
        '72 inch feet me kitna hoga',
        '1 acre square feet me kitna hota hai',
        '10 hectare square meter me kitna',
        '5 kilo gram me kitna hota hai',
        '5 kg gram me kitna hota hai',
        'speed 60 km ghanta 30 minute doori kitni',
        'doori 120 km speed 40 samay kitna lagega',
        'kamra lambai 12 feet chaudai 10 feet kshetraphal kitna',
        'plot 30 feet 40 feet kshetraphal kitna hoga',
        'sikka uchhalo sangam', 'coin toss karo sangam',
        'namaskar sangam kaise ho', 'tum kaun ho sangam batao',
        'awaz kam karo sangam', 'awaz band karo sangam',
        'mic band karo sangam', 'sunna band karo sangam',
        'theme badlo sangam dark karo', 'bolna shuru karo sangam',
        'chup ho jao sangam abhi', 'ruk jao sangam bolna band',
        'shabd ulta karo sangam', 'bada akshar me likho sangam',
        'chhota akshar me likho SANGAM',
        'yaad rakho mera dost ravi hai',
        'timer set karo 10 minute chai ke liye',
        'alarm set karo subah 6 baje uthna hai',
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
