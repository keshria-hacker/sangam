"""Round AL independent judge (did not build lanes C-F).

Fresh spellings beyond tests/test_ral_*.py, reproduced first:
- Approval preview: a backtick/brace-wrapped address read
  "(address unreadable)" under a named key and hid entirely
  under an unlisted key; a bare host carrying only a query or
  fragment, a bare IPv6 host, and a bare email address hid
  behind a long sibling; mailto: named no site at all; an
  exact address nested deeper than the walk hid silently.
- Browser fill plan showed confirm/reset codes and giftcard
  values (zip/promo codes stay readable).
- Robots Crawl-delay "+5", "5;" and "5 secs" was dropped.
- Fix-verify: "src/app.py:" and "src/app.py)" read as a
  different file from the baseline spelling.
- Paired phone could mint an offline score run and run the
  skill gate — attestation twins of the refused label/gate
  doors. Temperature-fit/report/slides stay ordinary.
- Tracker subresources still loaded from well-known ad
  hosts (adnxs/pubmatic/rubicon/openx/adsrvr/...).
- Voice subtitles: words edited while the file was made
  downloaded silently stale, unlike diagram/document exports.
- Settings search: "reduce flashing" and "reasoning" dead-
  ended beside Reduce motion / Show thinking; "share chat"
  missed Sharing & distribution.
- Disabled chat-branch row text sat at 4.49:1 through
  opacity .65 on the elevated ground (under AA).
Rejected after probing: batch //a vs /a and ?x= vs ?x are
genuinely different requests; temperature-fit and research
report/slides are read-only transforms; the 40px coarse
rules are overridden to 44px later in both sheets; repeated
keys/paging/totals on the other lists already refuse/page
honestly.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.agent_runtime.approval import AsyncApprovalChannel  # noqa: E402
from backend.browser_agent import build_fill_plan  # noqa: E402
from backend.crawl_job import robots_crawl_delay  # noqa: E402
from backend.effect_kernel import paired_device_allows  # noqa: E402
from backend.security_engagement import fix_verification_record  # noqa: E402

LONG = "x" * 600


def _preview(args):
    return AsyncApprovalChannel().defer(
        "run", "send_thing", args).args_preview


def test_wrapped_and_bare_addresses_name_the_host():
    for args in (
            {"body": LONG, "zzz": "`https://evil.example/x`"},
            {"body": LONG, "zzz": "{https://evil.example/x}"},
            {"body": LONG, "url": "`https://evil.example/x`"},
            {"body": LONG, "url": "{https://evil.example/x}"},
            {"body": LONG, "zzz": "evil.example?x=1"},
            {"body": LONG, "zzz": "evil.example#frag"},
            {"body": LONG, "zzz": "[2001:db8::1]:8080/x"},
            {"body": LONG, "zzz": "someone@evil.example"},
            {"body": LONG, "zzz": "mailto:someone@evil.example"}):
        preview = _preview(args)
        assert "evil.example" in preview or "2001:db8::1" in preview, \
            (args, preview)
        assert "unreadable" not in preview, (args, preview)
    # Ordinary values stay ordinary: no destination line.
    for args in ({"body": LONG, "file": "app.py"},
                 {"body": LONG, "note": "meet at 9? bring tea"},
                 {"body": LONG, "tag": "#frag"}):
        assert "Address(es)" not in _preview(args), args


def test_deeply_nested_exact_address_not_silent():
    node = {"zzz": "https://evil.example/x"}
    for _ in range(9):
        node = {"cfg": node}
    preview = _preview({"body": LONG, **node})
    assert "evil.example" in preview, preview


def test_confirm_reset_and_giftcard_values_hidden():
    for selector in ("#confirm-code", "#reset-code",
                     "#giftcard", "#giftcard-code"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    for selector in ("#zip-code", "#promo-code", "#gift",
                     "#confirm", "#reset"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector


def test_robots_delay_fresh_spellings():
    for spelling in ("+5", "5;", "5 secs", "5sec"):
        assert robots_crawl_delay(
            f"User-agent: *\nCrawl-delay: {spelling}\n") == 5.0, spelling


def test_fix_verify_trailing_punctuation():
    for checked in ("src/app.py:", "src/app.py)"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"], checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked


def test_paired_score_and_skill_gate_refused():
    for method, path in (
            ("POST", "/api/eval-suites/s1/score-offline"),
            ("POST", "/api/eval-depth/skill-gate")):
        assert not paired_device_allows(method, path), path
    # Read-only transforms and ordinary chat stay ordinary.
    for method, path in (
            ("POST", "/api/eval-suites/s1/temperature-fit"),
            ("POST", "/api/research/jobs/j1/report"),
            ("POST", "/api/research/jobs/j1/slides"),
            ("POST", "/api/chat/stream")):
        assert paired_device_allows(method, path), path


def test_tracker_hosts_blocked_fresh():
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match, "isTrackerHost helper not found"
    hosts = ["ib.adnxs.com", "ads.pubmatic.com",
             "fastlane.rubiconproject.com", "u.openx.net",
             "match.adsrvr.org", "js-sec.indexww.com",
             "pixel.mathtag.com", "idsync.rlcdn.com",
             "tags.bluekai.com", "z.moatads.com"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('adnxs.com.evil.example')) "
              + "process.exit(3);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


def test_voice_subtitles_name_stale_words():
    voice = (_FE / "js/features/voice/studio.js").read_text(
        encoding="utf-8")
    sub = voice.split("#vsDownloadSubtitles")[1]
    # The words sent are remembered and compared on return;
    # edits made meanwhile are named, not silently missing.
    assert "submittedSubtitles" in sub
    assert sub.index("submittedSubtitles") < sub.index("apiFetch")
    assert "earlier words" in sub


def test_settings_search_fresh_plain_words():
    schema = (_FE / "js/shared/settings_schema.js").read_text(
        encoding="utf-8")
    assert "flashing:" in schema and "flash:" in schema
    assert "reasoning:" in schema
    page = (_FE / "js/features/settings/settings_page.js").read_text(
        encoding="utf-8")
    distribution = page.split("id: 'distribution'")[1][:600]
    assert "share chat" in distribution


def test_disabled_branch_row_text_aa():
    style = (_FE / "css/style.css").read_text(encoding="utf-8")
    match = re.search(
        r"\.chat-branch-row:disabled\{[^}]*opacity:([0-9.]+)", style)
    assert match
    # .65 measured 4.49:1 (primary text on elevated-2, light);
    # the generic disabled floor is .75.
    assert float(match.group(1)) >= 0.75


def test_first_load_within_budget():
    sys.path.insert(0, str(_ROOT))
    from tests.test_ral_f import _first_load_gz

    assert _first_load_gz() <= 455_000
