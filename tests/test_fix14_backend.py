"""FIX14 hunt — backend/code correctness + security (fix round 14).

Defects fixed here (base 0fc7bf11, FIX13 final):
1. Email header injection / plain errors: a CRLF subject, display
   name, attachment filename or content type saved happily, then
   EmailMessage raised a bare ValueError at send time (500).
   Corrupt recipient rows did the same.
2. ICS line injection: a bare CR in title/description/location/
   UID was not escaped, so export (and CalDAV push) carried an
   injected SUMMARY / whole VEVENT; a corrupt TZID could break
   out of the DTSTART line or crash the export.
3. YAML alias expansion (billion laughs) through every
   yaml.safe_load site, malformed OpenAPI spec shapes raising
   TypeError/RecursionError instead of a plain refusal.
4. One corrupt skill/pack/persona file (list frontmatter,
   non-UTF-8, unterminated frontmatter) crashed the loaders
   with AttributeError/UnicodeDecodeError/ValueError.
5. Git pathspec magic/globs bypassed the secret-file refusal:
   whole-repo/glob diffs leaked .env contents, commit_paths
   staged+committed .env via "*.env" / "."; crew and
   run-verification diffs rendered untracked secret files and
   followed symlinks out of the worktree.
6. Foreign chat import crashed on lone surrogates; connector
   manifest loopback check accepted 127.*.evil hosts and
   authorize_url broke on URLs already carrying a query/fragment.

No frontend change. Synthetic secrets only; no network.
"""
from __future__ import annotations

import base64
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ------------------------------------------------- 1. email headers
def _draft(**kw):
    base = dict(
        to_json=json.dumps(["a@example.com"]), cc_json="[]",
        subject="hi", body="x", in_reply_to=None, references=None,
        attachments_json="[]")
    base.update(kw)
    return SimpleNamespace(**base)


def test_email_crlf_headers_cannot_inject_or_crash():
    from backend.email_inbox import (
        EmailError, build_mime, normalise_draft_payload)

    acct = SimpleNamespace(
        from_name="Me\r\nBcc: evil@example.com",
        email_address="me@example.com")
    draft = _draft(
        subject="hi\r\nBcc: evil@example.com",
        in_reply_to="<x>\r\nBcc: evil@example.com",
        attachments_json=json.dumps([{
            "content_b64": base64.b64encode(b"x").decode(),
            "filename": "a\r\nContent-Type: text/html",
            "content_type": "text/plain\r\nX-Evil: 1"}]))
    rendered = build_mime(acct, draft).as_string()
    header_block = rendered.split("\n\n", 1)[0]
    assert "\nBcc:" not in header_block
    assert "\nX-Evil:" not in rendered
    assert "Subject: hi Bcc: evil@example.com" in rendered

    cleaned = normalise_draft_payload(
        {"to": ["a@example.com"], "subject": "hi\r\nBcc: x@y.z"})
    assert "\r" not in cleaned["subject"]
    assert "\n" not in cleaned["subject"]

    # Corrupt recipient row: plain EmailError, never ValueError.
    try:
        build_mime(acct, _draft(
            to_json=json.dumps(["a@example.com\r\nBcc: e@x.y"])))
    except EmailError:
        pass
    else:  # pragma: no cover
        raise AssertionError("corrupt recipient was accepted")


# ------------------------------------------------------- 2. ICS
def test_ics_cr_injection_and_corrupt_tzid():
    from backend.calendar_events import export_ics, parse_ics

    ev = SimpleNamespace(
        id="abc", external_uid="uid\rBEGIN:VEVENT\rSUMMARY:Injected",
        starts_at=datetime(2026, 1, 1, 10, tzinfo=UTC),
        ends_at=datetime(2026, 1, 1, 11, tzinfo=UTC),
        timezone="UTC\r\nX:Evil", all_day=False,
        title="Real\rSUMMARY:Fake", description="d\rLOCATION:Evil",
        location="L", recurrence_json=None, reminder_minutes_json=None)
    ics = export_ics([ev])
    assert "\rSUMMARY:Fake" not in ics
    assert "\rBEGIN:VEVENT\r" not in ics
    events = parse_ics(ics)["events"]
    assert len(events) == 1
    assert events[0]["title"] == "Real\nSUMMARY:Fake"
    assert events[0]["location"] == "L"
