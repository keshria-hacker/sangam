"""P15-STRESS — DNS-rebinding TOCTOU pinning + redirect/bound edges.

Failing-first: before the fix, ``validate_url`` resolved the host and
httpx resolved it again at connect time (rebinding window), the
artifact external import followed redirects to unvalidated hosts via
urllib, CalDAV/telemetry validated only at save time, and the skill
importer read upstream files unbounded.
"""

from __future__ import annotations

import asyncio
import socket
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from backend import ingest_url
from backend.ingest_url import IngestUrlError, get_capped, validate_url

PUBLIC = "93.184.216.34"
PUBLIC2 = "93.184.216.35"


def _fake_dns(monkeypatch, mapping):
    """mapping: host -> list of IP strings (or an exception)."""
    calls = []

    def fake_getaddrinfo(host, port, *args, **kwargs):
        calls.append(host)
        result = mapping[host]
        if isinstance(result, Exception):
            raise result
        return [
            (socket.AF_INET6 if ":" in ip else socket.AF_INET,
             socket.SOCK_STREAM, 6, "", (ip, 0))
            for ip in result
        ]

    monkeypatch.setattr(ingest_url.socket, "getaddrinfo", fake_getaddrinfo)
    return calls


class _FakeResponse:
    def __init__(self, status=200, body=b"hello", headers=None):
        self.status_code = status
        self.headers = headers or {"content-type": "text/plain"}
        self._body = body

    async def aiter_bytes(self):
        yield self._body


class _FakeStream:
    def __init__(self, client, args, kwargs):
        self._client = client
        self._args = args
        self._kwargs = kwargs

    async def __aenter__(self):
        self._client.requests.append((self._args, self._kwargs))
        outcome = self._client.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    async def __aexit__(self, *exc):
        return False


class _FakeClient:
    def __init__(self, outcomes, requests, client_kwargs):
        self.outcomes = outcomes
        self.requests = requests
        self.client_kwargs = client_kwargs

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def aclose(self):
        return None

    def stream(self, *args, **kwargs):
        return _FakeStream(self, args, kwargs)


def _fake_async_client(monkeypatch, outcomes):
    requests: list = []
    client_kwargs: list = []

    def factory(**kwargs):
        client_kwargs.append(kwargs)
        return _FakeClient(outcomes, requests, client_kwargs)

    monkeypatch.setattr(ingest_url, "async_client", factory)
    return requests, client_kwargs


# ---------------------------------------------------------------- pinning

def test_get_capped_connects_to_validated_ip_with_host_and_sni(monkeypatch):
    calls = _fake_dns(monkeypatch, {"example.com": [PUBLIC]})
    requests, client_kwargs = _fake_async_client(
        monkeypatch, [_FakeResponse()])
    status, _headers, body = asyncio.run(get_capped(
        "https://example.com/docs/page?x=1", max_bytes=1000,
        headers={"User-Agent": "test"}))
    assert (status, body) == (200, b"hello")
    # Resolved exactly once: no second resolution for httpx to rebind.
    assert calls == ["example.com"]
    (args, kwargs), = requests
    assert args[0] == "GET"
    assert args[1] == f"https://{PUBLIC}/docs/page?x=1"
    assert kwargs["headers"]["Host"] == "example.com"
    assert kwargs["headers"]["User-Agent"] == "test"
    assert kwargs["extensions"]["sni_hostname"] == "example.com"
    # A proxy would re-resolve the name and defeat pinning.
    assert client_kwargs[0]["trust_env"] is False
    assert client_kwargs[0]["follow_redirects"] is False


def test_get_capped_preserves_nondefault_port_and_ipv6_brackets(monkeypatch):
    _fake_dns(monkeypatch, {"example.com": ["2606:2800:21f:cb07:6820:80da:af6b:8b2c"]})
    requests, _ = _fake_async_client(monkeypatch, [_FakeResponse()])
    asyncio.run(get_capped("http://example.com:8080/a", max_bytes=10))
    (args, kwargs), = requests
    assert args[1] == "http://[2606:2800:21f:cb07:6820:80da:af6b:8b2c]:8080/a"
    assert kwargs["headers"]["Host"] == "example.com:8080"


def test_get_capped_tries_next_validated_address_on_connect_failure(monkeypatch):
    _fake_dns(monkeypatch, {"example.com": [PUBLIC, PUBLIC2]})
    requests, _ = _fake_async_client(monkeypatch, [
        httpx.ConnectError("refused"), _FakeResponse(body=b"second")])
    status, _h, body = asyncio.run(get_capped(
        "https://example.com/", max_bytes=100))
    assert (status, body) == (200, b"second")
    assert [r[0][1] for r in requests] == [
        f"https://{PUBLIC}/", f"https://{PUBLIC2}/"]


def test_get_capped_all_addresses_fail_raises_connect_error(monkeypatch):
    _fake_dns(monkeypatch, {"example.com": [PUBLIC, PUBLIC2]})
    _fake_async_client(monkeypatch, [
        httpx.ConnectError("refused"), httpx.ConnectTimeout("slow")])
    with pytest.raises(httpx.HTTPError):
        asyncio.run(get_capped("https://example.com/", max_bytes=100))


def test_get_capped_rejects_mixed_public_private_resolution(monkeypatch):
    _fake_dns(monkeypatch, {"example.com": [PUBLIC, "10.0.0.5"]})
    requests, _ = _fake_async_client(monkeypatch, [_FakeResponse()])
    with pytest.raises(IngestUrlError):
        asyncio.run(get_capped("https://example.com/", max_bytes=100))
    assert requests == []


def test_caller_host_header_is_preserved(monkeypatch):
    _fake_dns(monkeypatch, {"example.com": [PUBLIC]})
    requests, _ = _fake_async_client(monkeypatch, [_FakeResponse()])
    asyncio.run(get_capped("https://example.com/", max_bytes=10,
                           headers={"Host": "vhost.example"}))
    (_args, kwargs), = requests
    assert kwargs["headers"]["Host"] == "vhost.example"
    # TLS still verifies against the URL host, not the vhost override.
    assert kwargs["extensions"]["sni_hostname"] == "example.com"


def test_validate_url_behaviour_unchanged(monkeypatch):
    _fake_dns(monkeypatch, {"example.com": [PUBLIC],
                            "cgnat.example": ["100.64.1.2"]})
    assert validate_url("https://example.com/x") == "example.com"
    with pytest.raises(IngestUrlError):
        validate_url("https://cgnat.example/")
    with pytest.raises(IngestUrlError):
        validate_url("http://127.0.0.1/admin")


# ------------------------------------------------- real socket + real TLS

class _Handler(BaseHTTPRequestHandler):
    seen_host = None

    def do_GET(self):  # noqa: N802 — stdlib handler name
        type(self).seen_host = self.headers.get("Host")
        body = b"pinned-ok"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_pinned_stream_real_http_connection_uses_ip_and_host_header(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        _fake_dns(monkeypatch, {"pinned.example": ["127.0.0.1"]})
        target = ingest_url.resolve_url(
            f"http://pinned.example:{port}/x", allow_private=True)

        async def fetch():
            async with ingest_url.pinned_stream(
                    target, "GET", timeout=5.0) as resp:
                return resp.status_code, await ingest_url.read_capped(resp, 100)

        status, body = asyncio.run(fetch())
        assert (status, body) == (200, b"pinned-ok")
        assert _Handler.seen_host == f"pinned.example:{port}"
    finally:
        server.shutdown()


def test_pinned_stream_real_https_verifies_certificate_against_hostname(
        monkeypatch, tmp_path):
    """Cert is for pinned.example; connecting to 127.0.0.1 must still
    verify (SNI + hostname check use the name, never an IP bypass)."""
    import datetime

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "pinned.example")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("pinned.example")]),
            critical=False)
        .sign(key, hashes.SHA256()))
    cert_path = tmp_path / "cert.pem"
    key_path = tmp_path / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption()))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert_path, key_path)
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        _fake_dns(monkeypatch, {"pinned.example": ["127.0.0.1"]})
        target = ingest_url.resolve_url(
            f"https://pinned.example:{port}/x", allow_private=True)
        client_ctx = ssl.create_default_context(cafile=str(cert_path))

        async def fetch():
            async with ingest_url.pinned_stream(
                    target, "GET", timeout=5.0, verify=client_ctx) as resp:
                return resp.status_code, await ingest_url.read_capped(resp, 100)

        status, body = asyncio.run(fetch())
        assert (status, body) == (200, b"pinned-ok")
    finally:
        server.shutdown()


# ------------------------------------------------------- configured servers

def test_resolve_configured_url_localhost_http_and_public_https(monkeypatch):
    _fake_dns(monkeypatch, {"collector.example": [PUBLIC],
                            "evil.example": ["192.168.1.10"],
                            "localhost": ["127.0.0.1"]})
    local = ingest_url.resolve_configured_url("http://localhost:4318/v1")
    assert local.addresses == ("127.0.0.1",)
    public = ingest_url.resolve_configured_url("https://collector.example/v1")
    assert public.addresses == (PUBLIC,)
    # DNS changed since save time to a LAN address: refused at use time.
    with pytest.raises(IngestUrlError):
        ingest_url.resolve_configured_url("https://evil.example/v1")
    with pytest.raises(IngestUrlError):
        ingest_url.resolve_configured_url("http://collector.example/v1")


# ------------------------------------------------------------ artifact import

def test_artifact_external_import_does_not_follow_redirect(monkeypatch):
    from backend.api_routes import artifacts_routes

    def fake_pinned_get_sync(url, **kwargs):
        return 302, {"location": "http://127.0.0.1/admin"}, b""

    monkeypatch.setattr(ingest_url, "pinned_get_sync", fake_pinned_get_sync)
    with pytest.raises(ValueError, match="redirect"):
        artifacts_routes._fetch_external("https://example.com/pic.png")


def test_artifact_external_import_rejects_private_dns(monkeypatch):
    from backend.api_routes import artifacts_routes

    _fake_dns(monkeypatch, {"example.com": ["10.0.0.9"]})
    with pytest.raises(ValueError):
        artifacts_routes._fetch_external("https://example.com/pic.png")


# ------------------------------------------------------------------ openapi

def test_openapi_fetch_spec_is_pinned(monkeypatch):
    from backend import openapi_tools

    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC, 0))]

    monkeypatch.setattr(ingest_url.socket, "getaddrinfo", fake_getaddrinfo)
    requests, client_kwargs = [], []

    def factory(**kwargs):
        client_kwargs.append(kwargs)
        return _FakeClient(
            [_FakeResponse(body=b'{"openapi":"3.0.0","info":{"title":"T",'
                                 b'"version":"1"},"paths":{}}')],
            requests, client_kwargs)

    monkeypatch.setattr(ingest_url, "async_client", factory)
    spec = asyncio.run(
        openapi_tools.fetch_spec("https://tools.example/spec.json"))
    assert spec["openapi"] == "3.0.0"
    (args, kwargs), = requests
    assert args[1] == f"https://{PUBLIC}/spec.json"
    assert kwargs["headers"]["Host"] == "tools.example"
    assert kwargs["extensions"]["sni_hostname"] == "tools.example"


# ------------------------------------------------------------ skill importer

def test_skill_importer_rejects_path_escaping_ref():
    from backend.skills.importer import github_fetcher

    with pytest.raises(ValueError):
        github_fetcher("owner", "repo", "skill", "../../other/main")


def test_skill_importer_bounds_upstream_file_size(monkeypatch):
    import io
    import json as json_lib

    from backend.skills import importer

    listing = json_lib.dumps(
        [{"type": "file", "name": "SKILL.md", "path": "skills/s/SKILL.md"}]
    ).encode()

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(req, timeout=None):
        if "api.github.com" in req.full_url:
            return Resp(listing)
        return Resp(b"x" * (importer.MAX_SKILL_FILE_BYTES + 1))

    monkeypatch.setattr(importer.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(ValueError, match="too large|exceeds|limit"):
        importer.github_fetcher("owner", "repo", "s", "main")


# ------------------------------------------- provider-returned download URLs

def test_image_provider_download_off_origin_private_rejected(monkeypatch):
    from backend.image_gen import engines

    _fake_dns(monkeypatch, {"cdn.example": ["169.254.169.254"]})
    with pytest.raises(RuntimeError):
        engines._download_provider_image(
            "https://cdn.example/img.png", "https://api.example")


def test_image_provider_download_same_origin_local_allowed(monkeypatch):
    from backend.image_gen import engines

    class Resp:
        status_code = 200
        headers = {"content-type": "image/png"}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def iter_bytes(self):
            yield b"png-bytes"

    class Client:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def stream(self, _method, url, **_kwargs):
            assert url == "http://127.0.0.1:7865/img.png"
            return Resp()

    monkeypatch.setattr(engines, "sync_client", lambda **_kw: Client())
    data, mime = engines._download_provider_image(
        "http://127.0.0.1:7865/img.png", "http://127.0.0.1:7865")
    assert (data, mime) == (b"png-bytes", "image/png")


def test_media_provider_download_off_origin_rebinding_rejected(monkeypatch):
    from backend import media_gen

    _fake_dns(monkeypatch, {"cdn.example": ["192.168.1.20"]})
    cfg = media_gen.GenConfig(
        kind="video", base_url="https://api.example", api_key="k", model="")
    job = media_gen.ProviderJob(
        provider_id="j1", status="completed",
        download_url="https://cdn.example/movie.mp4")
    with pytest.raises(media_gen.MediaGenError):
        media_gen.fetch_content(cfg, job)
