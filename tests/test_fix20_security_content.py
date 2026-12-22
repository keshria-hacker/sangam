"""FIX20-SEC/CONTENT (fix-and-perfect round 20): regression pins.

Defects found by the sweep and fixed here:
1. Pair page XSS: the hand-typed device name was interpolated into
   ``innerHTML`` on the pre-auth /pair page — markup in the name
   would run in the page about to receive the device session.
   The name now lands via ``textContent``.
2. Secret scrub prose forms: "my password is X", "the api key is
   X", "your OTP is 123456" rode through both scrub lists (only
   colon/equals/space forms were known; the space form cannot
   cross "is"). Values must still look secret-shaped (digit), so
   "password is required" survives. Notion ``ntn_`` tokens are
   alphanumeric, not digits-only as the pattern assumed.
3. PII: Indian PAN and UPI handles (name@okhdfcbank — no dotted
   TLD, so the e-mail pattern never matched) were not redacted.
4. Content drift: ARCHITECTURE/OPERATOR_RUNBOOK said 75 Alembic
   revisions, head f7sec1a2b3c4 (measured: 77, head
   f17spd1a2b3c4); EPICS language arithmetic said 13 full + 9 core
   (i18n.js: 12 scheduled + English full, 10 core); README
   "Latest milestone" still said round 8 at round 19; Knowledge
   copy still said "ingest" to beginners.

White-box unauth sweep (recorded in FIX20-SEC.md): 1,357
method+path routes, 1,332 answered 401 unauthenticated, 7
intended public 200s, rest 404/422 capability/validation.

SAFETY: synthetic secrets only, built dynamically; no network.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_ROOT / rel).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. Pair page device-name XSS
# ---------------------------------------------------------------------------

def test_pair_device_name_lands_as_text_not_markup():
    src = _read("mainfiles/frontend/js/features/auth/pair.js")
    assert "data-pair-device-name" in src
    assert ".textContent =" in src
    # The typed name must never be interpolated into an HTML string.
    assert "${nameInput.value" not in src
    assert "${guessDeviceName()}" not in src


# ---------------------------------------------------------------------------
# 2. Secret scrub prose forms + Notion shape, both lists
# ---------------------------------------------------------------------------

def test_scrub_prose_is_forms_both_lists():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    secret = "Sup3r" + "Secret" + "Pass123"
    key = "abcd" * 6 + "0123456789"
    cases = [
        f"my password is {secret}",
        f"the password is: {secret}",
        f"passwd is {secret}",
        f"the api key is {key}",
        f"access token is {key}",
        f"secret is {key}",
        "your OTP is 482913",
        "pin is 4829",
        "verification code is 482913",
        "ntn_" + "1234567890" + "abcd" * 6 + "0123456789",
    ]
    for text in cases:
        for scrub in (redact_secrets, redact_error_message):
            out = scrub(text)
            assert secret not in out, (text, out)
            assert key not in out, (text, out)
            assert "482913" not in out and "4829" not in out.replace(
                "482913", ""), (text, out)
            assert "ntn_1234" not in out, (text, out)


def test_scrub_prose_false_positives_survive():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    for text in (
        "password is required",
        "token is invalid",
        "the secret is that we practise",
        "api key is missing from settings",
        "pin is required to continue",
        "otp is sent to your phone",
    ):
        assert redact_secrets(text) == text
        assert redact_error_message(text) == text


# ---------------------------------------------------------------------------
# 3. PII: PAN + UPI
# ---------------------------------------------------------------------------

def test_pii_pan_and_upi_redacted():
    from backend.response_events import redact_secrets_and_pii

    pan = "ABCDE" + "1234" + "F"
    assert pan not in redact_secrets_and_pii(f"my PAN is {pan} ok")
    upi = "someone" + "@" + "okhdfcbank"
    assert upi not in redact_secrets_and_pii(f"pay to {upi} please")
    # Non-UPI @ forms survive.
    for text in ("user@host", "@app.route('/x')"):
        assert redact_secrets_and_pii(text) == text


# ---------------------------------------------------------------------------
# 4. Content drift
# ---------------------------------------------------------------------------

def test_alembic_chain_docs_match_measured_tree():
    versions = _ROOT / "mainfiles/backend/migrations/versions"
    revs, downs = {}, set()
    for path in versions.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        m = re.search(r"""^revision[^=]*=\s*['"]([^'"]+)['"]""", text, re.M)
        d = re.search(
            r"""^down_revision[^=]*=\s*(?:['"]([^'"]+)['"]|None|\(([^)]*)\))""",
            text, re.M)
        if m:
            revs[m.group(1)] = path.name
        if d:
            if d.group(1):
                downs.add(d.group(1))
            if d.group(2):
                downs.update(re.findall(r"""['"]([^'"]+)['"]""", d.group(2)))
    heads = [r for r in revs if r not in downs]
    assert len(heads) == 1
    arch = _read("ARCHITECTURE.md")
    runbook = _read("docs/OPERATOR_RUNBOOK.md")
    for doc in (arch, runbook):
        assert f"{len(revs)} revisions" in doc
        assert heads[0] in doc


def test_epics_language_counts_match_i18n():
    epics = _read("docs/planning/EPICS.md")
    assert "13 full + 9 core" not in epics
    assert "12 scheduled languages and English" in epics
    assert "other 10 carry a core pack" in epics
    # EPICS totals still sum from the stories themselves.
    stories = re.findall(r"^### E\d+-S\d+ · (\d+) points", epics, re.M)
    assert len(stories) == 90
    assert sum(int(p) for p in stories) == 761


def test_readme_latest_milestone_is_current_round():
    readme = _read("README.md")
    # FIX21-SEC: pin follows the round-20 seam.
    # FIX24-SEC: pin follows the round-23 seam (stale at base).
    # After-round-50 README: current state section, no milestone wall.
    assert "round 50 is complete" in readme
    assert "729 Implemented / 4 Partially" in readme


def test_knowledge_copy_plain_words():
    src = _read("mainfiles/frontend/js/features/knowledge/knowledge.js")
    assert "Page ingested" not in src
    assert "ingest a page first" not in src
    assert "re-ingested" not in src
