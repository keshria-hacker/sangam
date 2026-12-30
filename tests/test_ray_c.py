"""Round AY lane C: defensive preview naming, query-secret
redaction, credential fill hiding, robots spellings,
fix-verify honesty, tracker blocking, batch canonical dedupe.
Defensive only; no offensive tooling, no anti-detect evasion.

Reproduced before the fix (fresh beyond RAX-C/judge): nested
*_url/*_endpoint and returnTo landings, a fresh set of
user/room hosts, and labelled/fetch destination spellings
named no recipient; a fresh set of health/financial query
values rode verbatim; a fresh set of health/financial fill
fields showed values; a backslash full-address robots rule
and a percent-encoded dollar rule were dropped, and fresh
delay/rate spellings were dropped or misread; fix-verify
brace/semicolon/comma annotations, repaired/working/shipped
state, branch/date annotations, a checked-box mark and
DONE/FIXED labels read as a different file; a fresh set of
tracker hosts loaded; query/path sub-delim spellings and
scheme-less/protocol-relative batch spellings fetched twice.

Triaged rejects (pinned): bare source/ref/origin/page/path/
route/go/proxy/fallback preview params and form/poll/event
capability ids stay unnamed, prose mentioning an address
stays ordinary; ordinary fill fields (username/nickname/
honorific/transaction-currency, postal pin-code) stay
readable; robots %2F stays encoded data (not a separator),
a word/sleep delay, a fraction and a sum stay unrecognised;
fix-verify unchecked-box/TODO and (test)/(v2)/(copy)/(old)
stay different-file; batch semicolon-query, duplicate-pair,
double-slash, tracking-param, duplicate-order and
bare-vs-empty spellings stay distinct; functional hosts and
a content CDN stay loadable.
"""
from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.agent_runtime.approval import AsyncApprovalChannel  # noqa: E402
from backend.browser_agent import build_fill_plan  # noqa: E402
from backend.crawl_job import robots_allowed, robots_crawl_delay  # noqa: E402
from backend.security_engagement import fix_verification_record  # noqa: E402
from backend.web_extract import extract_urls  # noqa: E402

LONG = "x" * 600
E = "evil" + ".example"
G = "good" + ".example"
S = "SEC" + "RETVAL123"


def _preview(args):
    return AsyncApprovalChannel().defer(
        "run", "send_thing", args).args_preview


def test_nested_url_endpoint_landings():
    for name in (
            "returnTo", "jump_url", "landing_url",
            "webhook_endpoint", "notify_endpoint",
            "ping_endpoint", "postback_url", "forward_url",
            "outbound_url", "external_url", "remote_url",
            "host_url", "site_url", "domain_url",
            "server_url", "service_url", "app_url",
            "login_url", "checkout_url", "payment_url",
            "invite_url", "join_url", "share_url",
            "profile_url", "account_url", "user_url",
            "group_url", "channel_url", "room_url",
            "meeting_url", "chat_url", "message_url"):
        preview = _preview(
            {"body": LONG,
             "zzz": f"https://{G}/x?{name}=https://{E}/y"})
        assert E in preview, (name, preview)
        assert "unreadable" not in preview, (name, preview)
    # Ambiguous/internal bare params stay unnamed (RAX judge).
    for name in ("source", "ref", "origin", "page", "path",
                 "route", "go", "proxy", "fallback"):
        preview = _preview(
            {"body": LONG,
             "zzz": f"https://{G}/x?{name}=https://{E}/y"})
        assert E not in preview, (name, preview)


def test_recipient_hosts_fresh():
    hosts = [
        ("bitbucket" + ".org/eviluser", "eviluser"),
        ("codepen" + ".io/eviluser", "eviluser"),
        ("replit" + ".com/@eviluser", "eviluser"),
        ("glitch" + ".com/@eviluser", "eviluser"),
        ("huggingface" + ".co/eviluser", "eviluser"),
        ("kaggle" + ".com/eviluser", "eviluser"),
        ("leetcode" + ".com/eviluser", "eviluser"),
        ("hackerrank" + ".com/eviluser", "eviluser"),
        ("mixcloud" + ".com/eviluser", "eviluser"),
        ("audiomack" + ".com/eviluser", "eviluser"),
        ("letterboxd" + ".com/eviluser", "eviluser"),
        ("deviantart" + ".com/eviluser", "eviluser"),
        ("artstation" + ".com/eviluser", "eviluser"),
        ("sketchfab" + ".com/eviluser", "eviluser"),
        ("odysee" + ".com/@evilchan", "evilchan"),
        ("dailymotion" + ".com/eviluser", "eviluser"),
        ("zomato" + ".com/eviluser", "eviluser"),
        ("cal" + ".com/eviluser", "eviluser"),
        ("meetup" + ".com/evilgroup", "evilgroup"),
        ("luma" + ".com/eviluser", "eviluser"),
        ("unsplash" + ".com/@eviluser", "eviluser"),
        ("pexels" + ".com/@eviluser", "eviluser"),
        ("gamejolt" + ".com/@eviluser", "eviluser"),
        ("discord" + ".com/channels/evilguild/evilchan",
         "evilguild"),
        ("discord" + ".com/users/eviluser", "eviluser"),
        ("slack" + ".com/team/evilteam", "evilteam"),
        ("github" + ".com/orgs/evilorg", "evilorg"),
        ("codesandbox" + ".io/u/eviluser", "eviluser"),
        ("codeforces" + ".com/profile/eviluser", "eviluser"),
        ("spotify" + ".com/user/eviluser", "eviluser"),
        ("genius" + ".com/artists/evilartist", "evilartist"),
        ("last" + ".fm/user/eviluser", "eviluser"),
        ("strava" + ".com/athletes/evilathlete",
         "evilathlete"),
        ("flickr" + ".com/photos/eviluser", "eviluser"),
        ("steamcommunity" + ".com/id/eviluser", "eviluser"),
        ("rumble" + ".com/c/evilchan", "evilchan"),
        ("etsy" + ".com/people/eviluser", "eviluser"),
        ("ebay" + ".com/usr/eviluser", "eviluser"),
        ("amazon" + ".com/shop/evilshop", "evilshop"),
        ("eventbrite" + ".com/o/evilorg", "evilorg"),
        ("itch" + ".io/profile/eviluser", "eviluser"),
        ("pixabay" + ".com/users/eviluser-123", "eviluser"),
        ("alltrails" + ".com/members/eviluser", "eviluser"),
        ("untappd" + ".com/user/eviluser", "eviluser"),
        ("500px" + ".com/p/eviluser", "eviluser"),
        ("metacafe" + ".com/channels/evilchan", "evilchan"),
        ("tripadvisor" + ".com/Profile/eviluser", "eviluser"),
    ]
    for path, needle in hosts:
        preview = _preview({"body": LONG, "zzz": "https://" + path})
        assert needle in preview, (path, preview)
    # Form/poll/event capability ids stay unnamed.
    for path, needle in (
            ("typeform" + ".com/to/evilform", "evilform"),
            ("doodle" + ".com/poll/evilpoll", "evilpoll"),
            ("partiful" + ".com/e/evilparty", "evilparty")):
        preview = _preview({"body": LONG, "zzz": "https://" + path})
        assert needle not in preview, (path, preview)


def test_labelled_and_fetch_destinations():
    cases = [
        f"href=https://{E}/x",
        f"src=https://{E}/x",
        f"action=https://{E}/x",
        f"href: https://{E}/x",
        f"Location: https://{E}/x",
        f"url: https://{E}/x",
        f"destination: https://{E}/x",
        f"fetch('https://{E}/x')",
        f'fetch("https://{E}/x")',
        f"axios.get('https://{E}/x')",
    ]
    for value in cases:
        preview = _preview({"body": LONG, "zzz": value})
        assert E in preview, (value, preview)
        assert "unreadable" not in preview, (value, preview)
    # Prose merely mentioning an address stays ordinary.
    preview = _preview(
        {"body": LONG,
         "zzz": f"see https://{E}/x for the details please"})
    assert E not in preview, preview


def test_query_values_redacted():
    queries = ["sugar_level", "haemoglobin", "hemoglobin", "platelet", "wbc_count", "rbc_count", "creatinine", "urea", "bilirubin", "tsh_level", "vitamin_d", "vitamin_b12", "ferritin", "esr", "crp_level", "hba1c", "fasting_sugar", "ppbs", "ecg_report", "mri_report", "ct_scan", "xray_report", "ultrasound", "biopsy_report", "pathology_report", "discharge_summary", "prescription_no", "pharmacy_bill", "hospital_bill", "surgeon_name", "anaesthesia", "anesthesia", "ventilator", "icu_bed", "ward_no", "bed_no", "ambulance_no", "organ_type", "plasma_donor", "platelet_donor", "bone_marrow", "stem_cell", "ivf_cycle", "delivery_date", "due_date", "menstrual_cycle", "ovulation", "menopause", "pap_smear", "endoscopy", "radiation", "immunotherapy", "vaccine_batch", "booster_dose", "covid_status", "dengue", "malaria", "typhoid", "jaundice", "pneumonia", "migraine", "vertigo", "tinnitus", "cataract", "glaucoma", "hearing_loss", "speech_therapy", "physiotherapy", "occupational_therapy", "psychotherapy", "counselling", "counseling", "rehab_center", "deaddiction", "suicide_risk", "self_harm", "eating_disorder", "sleep_apnea", "insomnia", "narcolepsy", "fibromyalgia", "arthritis", "osteoporosis", "gout", "hernia", "gallstone", "appendicitis", "pancreatitis", "cirrhosis", "fatty_liver", "crohn", "piles", "fissure", "fistula", "kidney_stone", "gall_bladder", "pituitary", "adrenal", "cortisol", "testosterone", "estrogen", "progesterone", "prolactin", "sperm_count", "semen_analysis", "infertility", "miscarriage", "stillbirth", "neonatal", "infant_weight", "birth_weight", "vaccination_due", "growth_chart", "developmental_delay", "speech_delay", "learning_disability", "dyslexia", "dyscalculia", "cerebral_palsy", "down_syndrome", "muscular_dystrophy", "multiple_sclerosis", "motor_neuron", "huntington", "cystic_fibrosis", "sickle_cell", "thalassemia", "haemophilia", "hemophilia", "payslip", "gratuity_amount", "pension_amount", "annuity_amount", "mutual_fund", "folio_number", "demat_account", "trading_account", "brokerage_id", "btc_address", "eth_address", "sol_address", "usdt_address", "two_factor", "dna_profile", "blood_sample", "tissue_sample", "lab_id", "sample_id", "specimen_id", "accession_number", "pathology_id", "radiology_id", "dicom_uid", "study_uid"]
    for query in queries:
        preview = _preview(
            {"note": f"https://{E}/x?{query}={S}&y=1"})
        assert S not in preview, (query, preview)
        assert E in preview, preview
    assert "tomato" in _preview({"destination": "tomato"})


def test_sensitive_fill_fields_hidden():
    for selector in (
            "#blood-pressure", "#sugar-level", "#cholesterol",
            "#haemoglobin", "#hemoglobin", "#hba1c",
            "#ecg-report", "#mri-report", "#ct-scan",
            "#discharge-summary", "#pharmacy-bill",
            "#hospital-bill", "#icu-bed", "#ambulance",
            "#ivf", "#due-date", "#menstrual", "#menopause",
            "#prostate", "#mammogram", "#dialysis",
            "#chemotherapy", "#vaccine-batch", "#covid",
            "#dengue", "#malaria", "#hepatitis", "#pneumonia",
            "#asthma", "#epilepsy", "#migraine", "#cataract",
            "#glaucoma", "#speech-therapy", "#physiotherapy",
            "#psychotherapy", "#counselling", "#counseling",
            "#suicide", "#self-harm", "#eating-disorder",
            "#sleep-apnea", "#insomnia", "#arthritis",
            "#osteoporosis", "#hernia", "#gallstone",
            "#kidney-stone", "#testosterone", "#estrogen",
            "#sperm-count", "#infertility", "#miscarriage",
            "#abortion", "#vaccination", "#speech-delay",
            "#dyslexia", "#cerebral-palsy", "#down-syndrome",
            "#thalassemia", "#esi", "#folio", "#brokerage",
            "#btc-address", "#eth-address", "#pgp", "#vault",
            "#lab-id", "#sample-id"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": S}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    # Ordinary fields stay readable.
    for selector in ("#pin-code", "#search", "#customer-name",
                     "#city", "#state"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector
    for autocomplete in ("username", "nickname",
                         "honorific-prefix",
                         "transaction-currency", "tel", "email"):
        fill = build_fill_plan([{
            "action": "type", "selector": "#x7",
            "autocomplete": autocomplete,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", autocomplete


def test_robots_rule_spellings():
    backslash = chr(92)
    for txt, path in (
            ("User-agent: *\nDisallow: https:" + backslash * 2
             + "one.example" + backslash + "private\n",
             "/private"),
            ("User-agent: *\nDisallow: /a%24b\n", "/a$b"),
            ("User-agent: *\nDisallow: /a$b\n", "/a%24b")):
        assert not robots_allowed(txt, path), (txt, path)
    # %2F is encoded data, not a separator: it stays distinct.
    assert robots_allowed(
        "User-agent: *\nDisallow: %2Fprivate\n", "/private")
    # A different agent token stays a different group.
    assert robots_allowed(
        "User-agent: SangamBot\nDisallow: /private\n", "/private")


def test_robots_delay_spellings():
    for value, expected in (
            ("\u22655", 5.0), ("min. 5", 5.0),
            ("min: 5", 5.0), ("minimum: 5", 5.0),
            ("5 minimum seconds", 5.0),
            ("5 or more seconds", 5.0),
            ("each 5 seconds", 5.0),
            ("pause for 5 seconds", 5.0),
            ("delay of 5 seconds", 5.0),
            ("5 seconds!", 5.0), ("(5)", 5.0), ("[5]", 5.0),
            ("5 per request", 5.0), ("5/request", 5.0)):
        assert robots_crawl_delay(
            "User-agent: Sangam\nCrawl-delay: " + value + "\n"
        ) == expected, value
    for value, expected in (
            ("5 req per min", 12.0),
            ("5 reqs per minute", 12.0),
            ("5 req/min.", 12.0),
            ("5 RPM", 12.0), ("5 RPS", 0.2),
            ("5 hits per minute", 12.0),
            ("5 visits per minute", 12.0),
            ("5 fetches per minute", 12.0),
            ("5 pages per minute", 12.0),
            ("1 req / 5s", 5.0)):
        assert robots_crawl_delay(
            "User-agent: Sangam\nRequest-rate: " + value + "\n"
        ) == expected, value
    # Word/sleep/fraction/sum spellings stay unrecognised.
    for value in ("five seconds", "sleep 5", "5/10", "5 + 10"):
        assert robots_crawl_delay(
            "User-agent: Sangam\nCrawl-delay: " + value + "\n"
        ) is None, value


def _record(baseline, checked):
    return fix_verification_record(
        before_validated=1, after_validated=0,
        after_unvalidated=0,
        baseline_files=baseline, checked_file=checked)


def test_fix_verify_annotation_honesty():
    for checked in (
            "src/app.py {fixed}", "src/app.py; fixed",
            "src/app.py, fixed", "src/app.py (repaired)",
            "src/app.py (working)", "src/app.py (works)",
            "src/app.py (shipped)", "src/app.py (released)",
            "src/app.py (hotfix)", "src/app.py (bugfix)",
            "src/app.py (fix)", "src/app.py (okay)",
            "src/app.py (fine)", "src/app.py (good)",
            "src/app.py (main branch)",
            "src/app.py (branch main)",
            "src/app.py (on main)", "src/app.py (in main)",
            "src/app.py (2026-12-28)",
            "src/app.py @2026-12-28",
            "src/app.py (today)", "src/app.py (yesterday)",
            "\u2611 src/app.py", "src/app.py \u2611",
            "\u2714\ufe0f src/app.py",
            "DONE: src/app.py", "FIXED: src/app.py",
            "src/app.py FIXED"):
        record = _record(["src/app.py"], checked)
        assert record["verdict"] == "verified-fixed", checked
    record = _record(["src/app.py", "src/other.py"], "src/app.py")
    assert record["verdict"] != "verified-fixed", record
    for checked in ("- [ ] src/app.py", "[ ] src/app.py",
                    "TODO: src/app.py", "src/app.py (test)",
                    "src/app.py (v2)", "src/app.py (copy)",
                    "src/app.py (old)"):
        record = _record(["src/app.py"], checked)
        assert record["verdict"] == "different-file", checked


def test_tracker_hosts_blocked():
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match, "isTrackerHost helper not found"
    hosts = ["cdn." + host for host in (
        "adcolony" + ".com", "chartboost" + ".com",
        "ironsrc" + ".com", "unityads.unity3d" + ".com",
        "tapjoy" + ".com", "fyber" + ".com",
        "digitalturbine" + ".com", "loopme" + ".com",
        "ogury" + ".com", "ensighten" + ".com",
        "tagcommander" + ".com", "commandersact" + ".com",
        "atinternet" + ".com", "webtrends" + ".com",
        "piwik" + ".com", "openwebanalytics" + ".com",
        "adskeeper" + ".com", "contentad" + ".net",
        "monumetric" + ".com", "smaato" + ".com",
        "tealium" + ".com", "adform" + ".com",
        "indexexchange" + ".com", "openx" + ".com",
        "trafficjunky" + ".com", "teads" + ".com")]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('adcolony.com.evil.example')) "
              + "process.exit(3);\n"
              + "if (isTrackerHost('cdn.futurecdn.net')) "
              + "process.exit(4);\n"
              + "if (isTrackerHost('calendly.com')) "
              + "process.exit(5);\n"
              + "if (isTrackerHost('canva.com')) "
              + "process.exit(6);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


def test_batch_canonical_dedupe(monkeypatch):
    import backend.web_extract as wx

    page = ("<html><head><title>t</title></head><body><article><p>"
            + "word " * 60 + "</p></article></body></html>").encode()
    calls = []

    async def fake(url, max_bytes):
        calls.append(url)
        if url.endswith("/robots.txt"):
            return 404, {}, b""
        return 200, {"content-type": "text/html"}, page

    monkeypatch.setattr(wx, "_fetch_once", fake)

    def fetches(urls):
        calls.clear()
        out = asyncio.run(extract_urls(urls))
        assert all(e["ok"] for e in out), out
        pages = [c for c in calls
                 if not c.endswith("/robots.txt")]
        robots = [c for c in calls if c.endswith("/robots.txt")]
        return len(pages), len(robots)

    for pair in (
            ("https://one.example/a?x=a$b",
             "https://one.example/a?x=a%24b"),
            ("https://one.example/a?x=a@b",
             "https://one.example/a?x=a%40b"),
            ("https://one.example/a?x=a!b",
             "https://one.example/a?x=a%21b"),
            ("https://one.example/a?x=a'b",
             "https://one.example/a?x=a%27b"),
            ("https://one.example/a?x=a(b",
             "https://one.example/a?x=a%28b"),
            ("https://one.example/a?x=a)b",
             "https://one.example/a?x=a%29b"),
            ("https://one.example/a?x=a*b",
             "https://one.example/a?x=a%2Ab"),
            ("https://one.example/a?x=a,b",
             "https://one.example/a?x=a%2Cb"),
            ("https://one.example/a?x=a:b",
             "https://one.example/a?x=a%3Ab"),
            ("https://one.example/a?x=a/b",
             "https://one.example/a?x=a%2Fb"),
            ("https://one.example/a?x=a?b",
             "https://one.example/a?x=a%3Fb"),
            ("https://one.example/a,b",
             "https://one.example/a%2Cb"),
            ("https://one.example/a:b",
             "https://one.example/a%3Ab"),
            ("https://one.example/a;b",
             "https://one.example/a%3Bb"),
            ("https://one.example/a&b",
             "https://one.example/a%26b"),
            ("https://one.example/a=b",
             "https://one.example/a%3Db"),
            ("https:one.example/a",
             "https://one.example/a"),
            ("//one.example/a",
             "https://one.example/a")):
        assert fetches(list(pair)) == (1, 1), pair
    # Distinct spellings stay distinct.
    for pair in (
            ("https://one.example/a?x=1;y=2",
             "https://one.example/a?x=1&y=2"),
            ("https://one.example/a?x=1&x=1",
             "https://one.example/a?x=1"),
            ("https://one.example//a",
             "https://one.example/a"),
            ("https://one.example/a?x=1&utm_source=z",
             "https://one.example/a?x=1"),
            ("https://one.example/a?x=1&x=2",
             "https://one.example/a?x=2&x=1"),
            ("https://one.example/a?x",
             "https://one.example/a?x=")):
        pages, _robots = fetches(list(pair))
        assert pages == 2, pair
