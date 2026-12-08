"""SG-0652 authorized browser downloads (2026-12-03 batch).

The route is the authoritative gate: every navigate/download URL is
validated (scheme, credentials, host, allowlist) before anything runs,
and download actions are fetched server-side into
<profile_root>/<run.id>/downloads/ — never forwarded to the driver.
Saved files are listed/served owner-checked only, as octet-stream
with no-store + nosniff.

All tests use a fake driver and a fake fetcher only — no Chromium, no
network to untrusted hosts, no real 25 MB blob (oversize is proven
with a fake Content-Length / a small streaming cap). Fixtures copy
tests/test_sg0656_browser_access_detection.py (_api_client with a
tmp_path DB, _auth with Bearer + CSRF, second user for cross-account
checks).
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
import urllib.request
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest
from backend.browser_agent import (
    BrowserActionError,
    BrowserResult,
    run_browser_actions,
    validate_actions,
)
from backend.security_guardrails import (
    DOWNLOAD_FETCHERS,
    _DownloadRedirectHandler,
    fetch_download,
    sanitize_download_filename,
    validate_download_url,
)

PATTERNS = ["*.example.com"]
PDF_URL = "https://app.example.com/files/report.pdf"
PDF_BYTES = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n"
HTML_BYTES = b"<html><head><title>x</title></head><body>hi</body></html>"
CSV_BYTES = b"a,b\n1,2\n"


# ------------------------------------------------------- pure validators

def test_validate_download_url_allows_allowlisted_http_and_https():
    assert validate_download_url("https://app.example.com/files/report.pdf", PATTERNS)
    assert validate_download_url("http://app.example.com/files/report.pdf", PATTERNS)
    # D-BR-7 (2026-12-05): a bare host pattern admits only the scheme
    # default port — the :8443 URL needs the pinned pattern now.
    with pytest.raises(ValueError, match="out of scope"):
        validate_download_url("https://app.example.com:8443/files/report.pdf", PATTERNS)
    assert validate_download_url(
        "https://app.example.com:8443/files/report.pdf", ["*.example.com:8443"])


def test_validate_download_url_rejects_ftp_on_allowlisted_host():
    # check_scope alone would pass ftp:// on an allowlisted host — the
    # scheme rule here is what blocks it.
    with pytest.raises(ValueError, match="scheme must be http or https"):
        validate_download_url("ftp://app.example.com/files/report.pdf", PATTERNS)


def test_validate_download_url_rejects_credentials_in_url():
    with pytest.raises(ValueError, match="must not contain credentials"):
        validate_download_url("https://user:secret@app.example.com/files/report.pdf", PATTERNS)
    with pytest.raises(ValueError, match="must not contain credentials"):
        validate_download_url("https://user@app.example.com/files/report.pdf", PATTERNS)


def test_validate_download_url_rejects_out_of_scope_and_missing_host():
    with pytest.raises(ValueError, match="out of scope"):
        validate_download_url("https://evil.example.org/files/report.pdf", PATTERNS)
    with pytest.raises(ValueError, match="out of scope"):
        validate_download_url("https://example.com/files/report.pdf", PATTERNS)  # apex, not *.example.com
    with pytest.raises(ValueError, match="must contain a host"):
        validate_download_url("https:///files/report.pdf", PATTERNS)
    with pytest.raises(ValueError, match="scheme must be http or https"):
        validate_download_url("app.example.com/files/report.pdf", PATTERNS)
    with pytest.raises(ValueError, match="scheme must be http or https"):
        validate_download_url("javascript:alert(1)", PATTERNS)


def test_sanitize_download_filename():
    assert sanitize_download_filename("report.PDF") == "report.PDF"
    assert sanitize_download_filename("my report (final).pdf") == "my_report_final_.pdf"
    assert sanitize_download_filename("a/b/c/data.csv") == "data.csv"
    for bad in ("", "..", ".pdf", "noext", "evil.exe", "script.js", "run.sh",
                "archive.zip", "page.html", "pic.svg", "code.py"):
        with pytest.raises(ValueError):
            sanitize_download_filename(bad)


# --------------------------------------------------------- fetch_download

def _pdf_fetch(url, patterns):
    return ({"content-type": "application/pdf",
             "content-length": str(len(PDF_BYTES))}, io.BytesIO(PDF_BYTES))


def test_fetch_download_saves_file_with_metadata(tmp_path):
    dest = tmp_path / "downloads"
    saved = fetch_download(PDF_URL, dest, PATTERNS, fetcher=_pdf_fetch)
    assert saved == {"filename": "report.pdf", "size_bytes": len(PDF_BYTES),
                     "content_type": "application/pdf", "source_url": PDF_URL}
    target = dest / "report.pdf"
    assert target.is_file()
    assert target.read_bytes() == PDF_BYTES
    # No temp file is left behind.
    assert [p.name for p in dest.iterdir()] == ["report.pdf"]


def test_fetch_download_content_disposition_fallback_filename(tmp_path):
    def fetch(url, patterns):
        return ({"content-type": "text/csv",
                 "content-disposition": 'attachment; filename="data.csv"'},
                io.BytesIO(CSV_BYTES))

    saved = fetch_download("https://app.example.com/download?id=7",
                           tmp_path / "downloads", PATTERNS, fetcher=fetch)
    assert saved["filename"] == "data.csv"
    assert (tmp_path / "downloads" / "data.csv").read_bytes() == CSV_BYTES


def test_fetch_download_rejects_oversize_content_length(tmp_path):
    def fetch(url, patterns):
        return ({"content-type": "application/pdf",
                 "content-length": "999999999"}, io.BytesIO(PDF_BYTES))

    dest = tmp_path / "downloads"
    with pytest.raises(ValueError, match="exceeds .* byte cap"):
        fetch_download(PDF_URL, dest, PATTERNS, fetcher=fetch)
    assert not dest.exists() or not list(dest.iterdir())


def test_fetch_download_rejects_oversize_stream(tmp_path):
    def fetch(url, patterns):
        return ({"content-type": "text/plain"}, (b"x" * 6 for _ in range(3)))

    dest = tmp_path / "downloads"
    with pytest.raises(ValueError, match="exceeds .* byte cap"):
        fetch_download("https://app.example.com/files/notes.txt", dest, PATTERNS,
                       max_bytes=10, fetcher=fetch)
    # Aborted mid-stream: no partial file is persisted.
    assert not list(dest.iterdir())


def test_fetch_download_rejects_disallowed_extension_without_fetching(tmp_path):
    called = []

    def fetch(url, patterns):
        called.append(url)
        return ({"content-type": "application/pdf"}, io.BytesIO(PDF_BYTES))

    dest = tmp_path / "downloads"
    with pytest.raises(ValueError, match="extension not allowed"):
        fetch_download("https://app.example.com/files/tool.exe", dest, PATTERNS,
                       fetcher=fetch)
    assert called == []  # extension gate fires before any fetch
    assert not dest.exists() or not list(dest.iterdir())


def test_fetch_download_rejects_mime_mismatch(tmp_path):
    def fetch(url, patterns):
        return ({"content-type": "text/html",
                 "content-length": str(len(PDF_BYTES))}, io.BytesIO(PDF_BYTES))

    with pytest.raises(ValueError, match="Content-Type .* does not match"):
        fetch_download(PDF_URL, tmp_path / "downloads", PATTERNS, fetcher=fetch)


def test_fetch_download_rejects_html_bytes_despite_pdf_claims(tmp_path):
    # Type confusion: declared application/pdf, but the bytes are HTML.
    def fetch(url, patterns):
        return ({"content-type": "application/pdf",
                 "content-length": str(len(HTML_BYTES))}, io.BytesIO(HTML_BYTES))

    dest = tmp_path / "downloads"
    with pytest.raises(ValueError, match="detected as text/html"):
        fetch_download(PDF_URL, dest, PATTERNS, fetcher=fetch)
    assert not list(dest.iterdir())


def test_redirect_handler_revalidates_each_hop_and_caps_redirects():
    handler = _DownloadRedirectHandler(PATTERNS)
    req = urllib.request.Request(PDF_URL)
    nxt = handler.redirect_request(req, None, 302, "Found", {},
                                   "https://app.example.com/files/other.pdf")
    assert isinstance(nxt, urllib.request.Request)
    # A redirect to ftp:// on an allowlisted host is blocked per hop.
    with pytest.raises(ValueError, match="scheme must be http or https"):
        handler.redirect_request(req, None, 302, "Found", {},
                                 "ftp://app.example.com/files/report.pdf")
    # And to an out-of-scope host.
    with pytest.raises(ValueError, match="out of scope"):
        handler.redirect_request(req, None, 302, "Found", {},
                                 "https://evil.example.org/files/report.pdf")
    # More than 5 hops is refused.
    handler = _DownloadRedirectHandler(PATTERNS)
    for _ in range(5):
        handler.redirect_request(req, None, 302, "Found", {},
                                 "https://app.example.com/files/other.pdf")
    with pytest.raises(ValueError, match="more than 5"):
        handler.redirect_request(req, None, 302, "Found", {},
                                 "https://app.example.com/files/other.pdf")


# ------------------------------------------------------------ browser agent

def test_validate_actions_accepts_download_shape_and_patterns_gate_urls():
    clean = validate_actions(
        [{"action": "download", "url": PDF_URL}], patterns=PATTERNS)
    assert clean == [{"action": "download", "url": PDF_URL}]
    with pytest.raises(BrowserActionError):
        validate_actions([{"action": "navigate", "url": "ftp://app.example.com/x.pdf"}],
                         patterns=PATTERNS)
    with pytest.raises(BrowserActionError):
        validate_actions([{"action": "download"}], patterns=PATTERNS)


def test_run_browser_actions_never_forwards_download_to_driver(tmp_path):
    def fake_runner(payload, driver, timeout):
        raise AssertionError("driver must never receive a download action")

    with pytest.raises(BrowserActionError, match="never sent to the driver"):
        run_browser_actions("automation", [{"action": "download", "url": PDF_URL}],
                            tmp_path, driver_runner=fake_runner)


# ------------------------------------------------------------ route level

def _api_client(tmp_path, monkeypatch):
    """Test app + TestClient on a tmp_path DB. Returns (client, app) so
    a cross-account test can build a second client on the same app
    (each TestClient keeps its own cookie jar, and the auth cookie wins
    over the Bearer header — one shared client cannot be two users)."""
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sg0652.db")
    monkeypatch.setenv("SANGAM_BROWSER_PROFILE_ROOT", str(tmp_path / "profiles"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    app = create_app()
    return TestClient(app), app


def _create_second_user():
    """Registration is single-account (register 403s once a user
    exists), so the second account is inserted directly, following
    tests/test_design_ownership.py."""
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _insert():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username="sg0652_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_insert())


def _auth(client, username="sg0652_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _make_run(client, headers):
    client.post("/api/security/allowlist", json={"host_pattern": "*.example.com"},
                headers=headers)
    r = client.post("/api/security/runs",
                    json={"target": "https://app.example.com", "tool_class": "recon",
                          "browser_automation_approved": True}, headers=headers)
    assert r.status_code == 201, r.text
    run_id = r.json()["id"]
    client.post(f"/api/security/runs/{run_id}/approve", json={}, headers=headers)
    return run_id


def _route_fake_fetch(monkeypatch, mapping):
    """Fake DOWNLOAD_FETCHERS['download']: mapping URL -> (headers, bytes)."""
    def fake_fetch(url, patterns):
        headers, body = mapping[url]
        return headers, io.BytesIO(body)

    monkeypatch.setitem(DOWNLOAD_FETCHERS, "download", fake_fetch)


def test_download_action_succeeds_listed_and_served(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    _route_fake_fetch(monkeypatch, {PDF_URL: (
        {"content-type": "application/pdf",
         "content-length": str(len(PDF_BYTES))}, PDF_BYTES)})
    import backend.api_routes.security_routes as routes

    def fake_run(mode, actions, profile_dir, **kwargs):
        raise AssertionError("download-only request must not run the driver")

    monkeypatch.setattr(routes, "run_browser_actions", fake_run)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation",
                              "actions": [{"action": "download", "url": PDF_URL}]},
                        headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["downloads"] == [{"filename": "report.pdf",
                                      "size_bytes": len(PDF_BYTES),
                                      "source_url": PDF_URL}]
        assert body["results"] == []
        # Organized under <profile_root>/<run.id>/downloads/.
        saved = tmp_path / "profiles" / run_id / "downloads" / "report.pdf"
        assert saved.is_file()
        assert saved.read_bytes() == PDF_BYTES
        # Listed under the run, with no server-local path leaked.
        listed = client.get(f"/api/security/runs/{run_id}/downloads", headers=h)
        assert listed.status_code == 200, listed.text
        assert listed.json() == {"run_id": run_id, "downloads": [
            {"filename": "report.pdf", "size_bytes": len(PDF_BYTES)}]}
        assert "stored_path" not in listed.text
        assert "profiles" not in listed.text
        # Served to the owner as octet-stream, no-store + nosniff.
        served = client.get(f"/api/security/runs/{run_id}/downloads/report.pdf", headers=h)
        assert served.status_code == 200, served.text
        assert served.headers["content-type"].startswith("application/octet-stream")
        assert served.headers["cache-control"] == "private, no-store"
        assert served.headers["x-content-type-options"] == "nosniff"
        assert served.content == PDF_BYTES
        # The save is audited (filename + source URL only).
        audit = client.get(f"/api/security/runs/{run_id}/audit", headers=h).json()["audit"]
        rows = [a for a in audit if a["action"] == "browser.download_saved"]
        assert len(rows) == 1
        assert "report.pdf" in rows[0]["summary"]
        assert "app.example.com/files/report.pdf" in rows[0]["summary"]


def test_downloads_list_empty_before_any_download(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.get(f"/api/security/runs/{run_id}/downloads", headers=h)
        assert r.status_code == 200, r.text
        assert r.json() == {"run_id": run_id, "downloads": []}
        assert "stored_path" not in r.text


def test_ftp_navigate_and_credentialed_download_rejected_403_no_file(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes

    def fake_run(mode, actions, profile_dir, **kwargs):
        raise AssertionError("rejected request must not run the driver")

    monkeypatch.setattr(routes, "run_browser_actions", fake_run)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        # ftp:// on an allowlisted host: the scheme rule blocks it.
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "navigate",
                             "url": "ftp://app.example.com/files/report.pdf"}]},
                        headers=h)
        assert r.status_code == 403, r.text
        # Credentialed download URL is blocked too.
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "download",
                             "url": "https://user:secret@app.example.com/files/report.pdf"}]},
                        headers=h)
        assert r.status_code == 403, r.text
        # Out-of-scope navigate is blocked as well.
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "navigate",
                             "url": "https://evil.example.org/files/report.pdf"}]},
                        headers=h)
        assert r.status_code == 403, r.text
        downloads_dir = tmp_path / "profiles" / run_id / "downloads"
        assert not downloads_dir.exists() or not list(downloads_dir.iterdir())


def test_oversize_and_disallowed_type_rejected_no_file(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    oversize_url = "https://app.example.com/files/huge.pdf"
    exe_url = "https://app.example.com/files/tool.exe"
    _route_fake_fetch(monkeypatch, {
        oversize_url: ({"content-type": "application/pdf",
                        "content-length": "999999999"}, PDF_BYTES),
        exe_url: ({"content-type": "application/octet-stream",
                   "content-length": "4"}, b"MZxx"),
    })
    import backend.api_routes.security_routes as routes

    def fake_run(mode, actions, profile_dir, **kwargs):
        raise AssertionError("rejected request must not run the driver")

    monkeypatch.setattr(routes, "run_browser_actions", fake_run)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "download", "url": oversize_url}]},
                        headers=h)
        assert r.status_code == 422, r.text
        assert "byte cap" in r.text
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "download", "url": exe_url}]},
                        headers=h)
        assert r.status_code == 422, r.text
        assert "extension not allowed" in r.text
        downloads_dir = tmp_path / "profiles" / run_id / "downloads"
        assert not downloads_dir.exists() or not list(downloads_dir.iterdir())
        audit = client.get(f"/api/security/runs/{run_id}/audit", headers=h).json()["audit"]
        rows = [a for a in audit if a["action"] == "browser.download_rejected"]
        assert len(rows) == 2
        assert all(len(a["summary"]) <= 200 for a in rows)


def test_other_account_cannot_serve_download_and_unauthenticated_401(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    client, app = _api_client(tmp_path, monkeypatch)
    other_client = TestClient(app)
    anon_client = TestClient(app)  # never logs in: no cookie, no Bearer
    _route_fake_fetch(monkeypatch, {PDF_URL: (
        {"content-type": "application/pdf",
         "content-length": str(len(PDF_BYTES))}, PDF_BYTES)})
    import backend.api_routes.security_routes as routes

    monkeypatch.setattr(routes, "run_browser_actions",
                        lambda mode, _actions, _profile_dir, **_kw: BrowserResult(
                            mode=mode, results=[], screenshot_paths=[]))
    with client, other_client:
        h_owner = _auth(client, "sg0652_owner")
        _create_second_user()
        h_other = _auth(other_client, "sg0652_other")
        run_id = _make_run(client, h_owner)
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation",
                              "actions": [{"action": "download", "url": PDF_URL}]},
                        headers=h_owner)
        assert r.status_code == 200, r.text
        # Another account gets 404 (not 403) on list and serve.
        assert other_client.get(f"/api/security/runs/{run_id}/downloads",
                                headers=h_other).status_code == 404
        assert other_client.get(f"/api/security/runs/{run_id}/downloads/report.pdf",
                                headers=h_other).status_code == 404
        # Unauthenticated gets 401 (a fresh client carries no session cookie).
        assert anon_client.get(f"/api/security/runs/{run_id}/downloads").status_code == 401
        assert anon_client.get(
            f"/api/security/runs/{run_id}/downloads/report.pdf").status_code == 401
        # The owner still gets 200.
        assert client.get(f"/api/security/runs/{run_id}/downloads/report.pdf",
                          headers=h_owner).status_code == 200
        # Path traversal in the filename is a 404, never a file outside.
        assert client.get(f"/api/security/runs/{run_id}/downloads/..%2F..%2Fsecret",
                          headers=h_owner).status_code == 404


def test_mixed_download_and_navigate_keeps_download_out_of_driver(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    _route_fake_fetch(monkeypatch, {PDF_URL: (
        {"content-type": "application/pdf",
         "content-length": str(len(PDF_BYTES))}, PDF_BYTES)})
    import backend.api_routes.security_routes as routes

    seen = {}

    def fake_run(mode, actions, profile_dir, **kwargs):
        seen["actions"] = actions
        return BrowserResult(mode=mode, results=[
            {"action": "navigate", "ok": True,
             "url": "https://app.example.com", "title": "Home"}],
            screenshot_paths=[])

    monkeypatch.setattr(routes, "run_browser_actions", fake_run)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "navigate", "url": "https://app.example.com"},
                            {"action": "download", "url": PDF_URL}]},
                        headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["downloads"][0]["filename"] == "report.pdf"
        assert r.json()["results"][0]["action"] == "navigate"
        # The driver saw only the navigate action — never the download.
        assert seen["actions"] == [{"action": "navigate",
                                    "url": "https://app.example.com"}]
