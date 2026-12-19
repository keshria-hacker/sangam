"""FIX10-SEC (fix-and-perfect round 10, security): regression pins.

Defects found by the sweep and fixed here:
1. XML entity-expansion guards checked raw bytes for
   ``<!ENTITY`` — a UTF-16/UTF-32 feed or sitemap slipped past
   and still expanded in the parser; Office-package XML parts
   (docx/odt/xlsx members read directly, docgen edit) had no
   check at all.
2. Content-Disposition interpolated sender/user-chosen
   filenames raw: a non-Latin-1 name (Hindi attachment/folder/
   title) raised UnicodeEncodeError (500 on download) and
   CR/LF/quote characters could corrupt the header. Email
   attachments also served the sender-chosen content type.
3. CSV formula injection parity: web-extract table CSV
   (remote content), data-analysis dataset CSV and the
   everyday JSON/CSV tools wrote formula-shaped cells verbatim
   while the budget/spreadsheet exports already guarded them.
4. Secret scrub leaks: curl -u/--user user:pass, .netrc
   "password <value>", space-separated recovery codes, HTTP
   Digest response=, --pwd, dop_v1_/xoxe./xapp-/EAAC tokens.
5. An admin-lite PAT could install a custom OAuth connector
   naming arbitrary env vars (values POSTed to the manifest
   token_url on callback — secret exfiltration / SSRF) and
   act with stored OAuth tokens; manifest URLs could be plain
   http or carry credentials, and the token exchange was
   unpinned, uncapped and crashed (500) on a non-JSON reply.

SAFETY: synthetic secrets only; no network.
"""
from __future__ import annotations

import io
import os
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

import pytest  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _entity_xml(root="r", inner="&c;"):
    return (
        '<?xml version="1.0" encoding="UTF-16"?>'
        '<!DOCTYPE r [<!ENTITY a "xxxxxxxxxx">'
        '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">'
        '<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]>'
        f"<{root}>{inner}</{root}>")


# ---------------------------------------------------------------------------
# 1. XML entity expansion: encoding-aware + Office parts
# ---------------------------------------------------------------------------

def test_entity_guard_sees_every_encoding():
    from backend.xml_safety import has_entity_declaration

    xml = _entity_xml()
    for encoding in ("utf-8", "utf-16", "utf-16-le", "utf-16-be",
                     "utf-32", "utf-32-le", "utf-32-be"):
        assert has_entity_declaration(xml.encode(encoding)), encoding
    assert has_entity_declaration(xml)
    # A plain DOCTYPE (real ODF) and ordinary XML still pass.
    assert not has_entity_declaration(
        b'<?xml version="1.0"?><!DOCTYPE office:document-content '
        b'PUBLIC "-//OpenOffice.org//DTD OfficeDocument 1.0//EN" '
        b'"office.dtd"><office:document-content/>')
    assert not has_entity_declaration(b"<r>plain &amp; simple</r>")


def test_utf16_feed_and_sitemap_refused():
    from backend.kb_sync import WatchedFolderError, parse_feed_entries
    from backend.url_seeder import SeederError, parse_sitemap

    feed = (
        '<?xml version="1.0" encoding="UTF-16"?>'
        '<!DOCTYPE rss [<!ENTITY a "xxxxxxxxxx">'
        '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>'
        "<rss><channel><item><title>&b;</title>"
        "<link>https://example.invalid/</link></item>"
        "</channel></rss>")
    with pytest.raises(WatchedFolderError):
        parse_feed_entries(feed.encode("utf-16"))
    with pytest.raises(SeederError):
        parse_sitemap(_entity_xml("urlset").encode("utf-16"))


def test_office_xml_parts_refuse_entities():
    from backend.skills.docgen import edit_document
    from backend.spreadsheet import SpreadsheetError, import_ods
    from backend.xml_safety import XmlEntityError, parse_xml_no_entities

    with pytest.raises(XmlEntityError):
        parse_xml_no_entities(_entity_xml().encode("utf-16"))

    # ODS whose content.xml declares entities: refused, not expanded.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("content.xml", _entity_xml(
            "office:document-content").encode("utf-16"))
    with pytest.raises(SpreadsheetError):
        import_ods(buf.getvalue())

    # Docgen edit of a docx whose document.xml declares entities.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", _entity_xml().encode("utf-8"))
    with pytest.raises(ValueError):
        edit_document("docx", buf.getvalue(), "x", "y")


# ---------------------------------------------------------------------------
# 2. Content-Disposition: unicode / CRLF filenames
# ---------------------------------------------------------------------------

def test_content_disposition_unicode_and_crlf():
    from backend.api_routes.common import content_disposition
    from fastapi.responses import Response

    for name in ("रिपोर्ट.pdf", "报告.pdf", 'a\r\nSet-Cookie: evil=1',
                 'a"b\\c.pdf', "", "  ", ".hidden"):
        header = content_disposition(name)
        # Must encode as a real header (the old code 500'd here).
        resp = Response(content=b"x",
                        headers={"Content-Disposition": header})
        raw = dict(resp.raw_headers)[b"content-disposition"]
        assert b"\r" not in raw and b"\n" not in raw
        assert header.startswith('attachment; filename="')
        assert "filename*=UTF-8''" in header
    assert "filename*=UTF-8''%E0%A4%B0" in content_disposition(
        "रिपोर्ट.pdf")


# ---------------------------------------------------------------------------
# 3. CSV formula injection parity
# ---------------------------------------------------------------------------

def test_csv_formula_cells_guarded_everywhere():
    from backend.data_analysis import ColumnInfo, Dataset, to_csv
    from backend.everyday import _format_csv, _format_json
    from backend.web_extract import _make_table

    evil = '=HYPERLINK("https://evil.invalid","x")'
    table = _make_table("", ["name", evil], [[evil, "+2+2"],
                                               ["-2+2", "@SUM(A1)"]])
    for line in table["csv"].splitlines():
        assert not line.startswith(("=", "+", "-", "@")), line
    assert "'=HYPERLINK" in table["csv"]
    # Records keep the true values; only the CSV text is guarded.
    assert table["rows"][0][0] == evil

    dataset = Dataset(
        columns=[ColumnInfo("name", "text"), ColumnInfo(evil, "text")],
        rows=[{"name": evil, evil: -5}, {"name": "ok", evil: "-5"}])
    out = to_csv(dataset)
    assert "'=HYPERLINK" in out and ",-5" in out  # numbers untouched
    assert "'-5" in out  # string formula shape guarded

    out = _format_json("to_csv", '[{"a": "=2+2", "b": 3}]')
    assert out["ok"] and "'=2+2" in out["output"]
    out = _format_csv("pretty", "a,b\n=2+2,3\n")
    assert out["ok"] and "'=2+2" in out["output"]


# ---------------------------------------------------------------------------
# 4. Secret scrub: newly covered shapes
# ---------------------------------------------------------------------------

def test_secret_scrub_new_shapes():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    secret = "ZQXW1234567890ABCDEF"
    samples = [
        f"curl -u admin:{secret} https://example.invalid/",
        f"curl --user admin:{secret} https://example.invalid/",
        f"machine example.invalid login u password {secret}",
        f"recovery code {secret}",
        f'Authorization: Digest username="u", response="{secret}"',
        f"tool --pwd {secret}",
        "dop_v1_" + "a1" * 32,
        f"xoxe.xoxp-1-{secret}",
        f"xapp-1-{secret}",
        f"EAACEdEose0cBA{secret}",
    ]
    for sample in samples:
        for scrub in (redact_secrets, redact_error_message):
            out = scrub(sample)
            assert secret not in out, (sample, out)
            assert "dop_v1_" not in out and "EAAC" not in out
            assert "xoxe" not in out and "xapp-" not in out
    # Ordinary words survive: no digit, no redaction.
    assert redact_secrets("password reset requested") == \
        "password reset requested"


# ---------------------------------------------------------------------------
# 5. Connectors: PAT scope + manifest validation
# ---------------------------------------------------------------------------

def test_pat_cannot_touch_connectors():
    from backend.account_security import pat_allows

    for method, path in (
            ("POST", "/api/connectors"),
            ("DELETE", "/api/connectors/github"),
            ("PUT", "/api/connectors/github/permissions"),
            ("POST", "/api/connectors/github/actions"),
            ("POST", "/api/connectors/github/import"),
            ("POST", "/api/v1/connectors")):
        assert not pat_allows(["admin-lite"], method, path), path
    # Read scope still reads (the scope's whole point).
    assert pat_allows(["read"], "GET", "/api/connectors")
    assert pat_allows(["admin-lite"], "GET", "/api/connectors")


def test_manifest_env_and_url_rules():
    from backend.connectors import validate_manifest

    good = {
        "name": "goodname", "label": "Good",
        "authorize_url": "https://provider.example.invalid/authorize",
        "token_url": "https://provider.example.invalid/token",
        "scopes": ["read"], "permissions": ["read"],
        "capabilities": ["search"],
        "client_id_env": "OAUTH_GOOD_CLIENT_ID",
        "client_secret_env": "OAUTH_GOOD_CLIENT_SECRET",
    }
    assert validate_manifest(good).name == "goodname"
    # Loopback http dev provider still registrable.
    assert validate_manifest({
        **good, "token_url": "http://127.0.0.1:9999/token",
        "authorize_url": "http://localhost:9999/authorize"})
    for patch in (
            {"client_secret_env": "MASTER_KEY"},
            {"client_secret_env": "OPENAI_API_KEY"},
            {"client_id_env": "OAUTH_GOOD_CLIENT_SECRET"},
            {"client_secret_env": "OAUTH_GOOD_CLIENT_ID"},
            {"token_url": "http://provider.example.invalid/token"},
            {"token_url": "https://user:pass@provider.example.invalid/t"},
            {"authorize_url": "http://169.254.169.254/latest/meta-data"},
    ):
        with pytest.raises(ValueError):
            validate_manifest({**good, **patch})
