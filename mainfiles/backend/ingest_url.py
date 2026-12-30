"""
ingest_url.py — Phase 2 remainder: ingest a public web page as a document.

Safety is the whole point of this module: fetching a user-supplied URL
server-side is an SSRF vector, so the guard below runs *before* any
request is made:

* Only ``http``/``https`` URLs, with a hostname (no bare IPs in the
  path, no credentials in the URL).
* The hostname is resolved and *every* returned address is checked:
  literal and resolved IPs that are private, loopback, link-local,
  reserved, multicast or unspecified are rejected. This covers both
  ``http://127.0.0.1/...`` and DNS rebinding to a private address
  (a DNS name resolving to both a public and a private address is
  rejected because the private one is in the list).
* P15-STRESS: the connection is *pinned* to a validated address.
  The request URL's host is replaced with the checked IP, the
  original name rides in the ``Host`` header, and TLS SNI +
  certificate hostname verification use the original name
  (httpcore's ``sni_hostname`` extension) — so there is no second
  DNS resolution for a rebinding answer to exploit, and no TLS
  bypass. Env proxies are not used for pinned fetches: a proxy
  would re-resolve the name and defeat the pin. If connecting to
  one validated address fails, the next validated address is tried.
* No redirects are followed: a 3xx response is rejected rather than
  chased to a possibly-private destination.
* 15s timeout, 2 MB body cap, and only ``text/html`` / ``text/plain``
  content types are accepted.

HTML is reduced to text with a stdlib-only stripper (tags removed,
entities unescaped, whitespace collapsed). It is not a full reader
mode — boilerplate (nav, footers) may survive — and that limit is
stated in the endpoint response, not hidden.
"""

from __future__ import annotations

import asyncio
import hashlib
import html as html_lib
import ipaddress
import re
import socket
from contextlib import asynccontextmanager
from dataclasses import dataclass
from urllib.parse import parse_qsl, quote, urlencode, urlparse, urlunsplit

import httpx

from .config import http_fetch_timeout, settings
from .http_client import async_client, sync_client  # P9-PERF: shared SSL context

MAX_BODY_BYTES = 2_000_000
# SG-0591 (D-CQ-5): the fetch timeout's single home is
# settings.HTTP_FETCH_TIMEOUT_SECONDS; this name stays so existing
# importers (knowledge_routes, crawl_job) keep working.
FETCH_TIMEOUT_SECONDS = settings.HTTP_FETCH_TIMEOUT_SECONDS


class IngestUrlError(ValueError):
    """Rejected URL or failed fetch; the message is safe to return."""


class BodyTooLarge(ValueError):
    """A streamed response body exceeded its byte cap (P9-BACKEND).

    Raised mid-stream, as soon as the cap is crossed — the previous
    ``resp.content[:cap + 1]`` pattern downloaded the whole body into
    memory first, so the cap bounded nothing against a hostile or
    broken server streaming gigabytes.
    """


async def read_capped(resp, max_bytes: int) -> bytes:
    """Read a streaming httpx response, aborting past ``max_bytes``."""
    body = bytearray()
    async for chunk in resp.aiter_bytes():
        body += chunk
        if len(body) > max_bytes:
            raise BodyTooLarge(
                f"Response body exceeds {max_bytes} byte limit")
    return bytes(body)


async def get_capped(url: str, *, max_bytes: int,
                     headers: dict | None = None,
                     timeout: float | None = None):
    """SSRF-validated, no-redirect GET with a streaming body cap.

    Returns ``(status_code, headers, body)``; ``body`` is read only
    for a 200 (other statuses return ``b""`` — callers map the status
    themselves). Raises IngestUrlError for a rejected URL,
    BodyTooLarge past the cap, and httpx errors for transport
    failures, so each caller keeps its own error mapping.
    """
    target = await resolve_url_async(url)
    async with pinned_stream(
            target, "GET", headers=headers or {},
            timeout=timeout if timeout is not None else http_fetch_timeout(),
    ) as resp:
        if resp.status_code != 200:
            return resp.status_code, resp.headers, b""
        return resp.status_code, resp.headers, await read_capped(resp, max_bytes)


# RAK-C: special ranges Python's is_global still calls public
# but the browser driver's isPublicIp refuses (the two are
# meant to mirror): PCP anycast 192.0.0.9/10, ORCHIDv2
# 2001:20::/28 and documentation 3fff::/20. One judgement.
_NON_PUBLIC_NETWORKS = tuple(ipaddress.ip_network(net) for net in (
    "192.0.0.0/24", "2001:20::/28", "3fff::/20",
    # RAN-C: site-local fec0::/10 and the deprecated 6to4 relay
    # anycast 192.88.99.0/24 read public here while the browser
    # driver's isPublicIp refused both — one judgement.
    "fec0::/10", "192.88.99.0/24"))


def _is_public_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    # RAK-C: an IPv4-mapped IPv6 address is the IPv4 host it
    # embeds — ::ffff:8.8.8.8 read private here while the
    # driver judged it public (and ::ffff:127.0.0.1 stays
    # refused by the embedded judgement).
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    if any(ip.version == net.version and ip in net
           for net in _NON_PUBLIC_NETWORKS):
        return False
    # P13-STRESS: is_global is the IANA special-registry test — the
    # old flag list let CGNAT shared space (100.64.0.0/10, where ISP /
    # cloud-internal services live) through as "public".
    return ip.is_global and not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


@dataclass(frozen=True)
class PinnedTarget:
    """A URL whose host was resolved once and every address checked.

    ``pinned_stream``/``pinned_request`` connect to one of
    ``addresses`` directly — the name is never resolved again, which
    is what closes the DNS-rebinding TOCTOU (P15-STRESS).
    """

    url: str
    scheme: str
    host: str
    port: int | None  # explicit port from the URL, if any
    addresses: tuple[str, ...]

    @property
    def _idna_host(self) -> str:
        try:
            return self.host.encode("idna").decode("ascii")
        except (UnicodeError, ValueError):
            return self.host

    def request_parts(self, address: str,
                      headers: dict | None) -> tuple[str, dict, dict]:
        """(pinned URL, headers with Host, httpx extensions) for one
        validated address. A caller-supplied Host header is preserved
        (virtual-host routing is the caller's choice; it cannot move
        the connection), but TLS SNI/certificate verification always
        use the URL's own hostname."""
        ip = ipaddress.ip_address(address)
        mapped = getattr(ip, "ipv4_mapped", None)
        if mapped is not None:
            ip = mapped
        netloc = f"[{ip}]" if ip.version == 6 else str(ip)
        if self.port is not None:
            netloc = f"{netloc}:{self.port}"
        parsed = urlparse(self.url)
        pinned_url = urlunsplit(
            (self.scheme, netloc, parsed.path or "/", parsed.query, ""))
        out_headers = dict(headers or {})
        if not any(k.lower() == "host" for k in out_headers):
            default_port = 443 if self.scheme == "https" else 80
            host_header = self._idna_host
            if ":" in host_header and not host_header.startswith("["):
                host_header = f"[{host_header}]"
            if self.port is not None and self.port != default_port:
                host_header = f"{host_header}:{self.port}"
            out_headers["Host"] = host_header
        return pinned_url, out_headers, {"sni_hostname": self._idna_host}


def resolve_url(url: str, *, allow_private: bool = False) -> PinnedTarget:  # noqa: PLR0912 — one branch per rejection
    """Validate a URL and resolve its host exactly once.

    Returns a PinnedTarget with every resolved address checked:
    public-only by default; ``allow_private`` (the user's own
    local/LAN tool server, explicitly opted in) still refuses
    link-local/reserved/multicast/unspecified addresses.
    Raises IngestUrlError on any rejection.
    """
    if not url or not isinstance(url, str):
        raise IngestUrlError("A URL is required")
    if len(url) > 8192:
        raise IngestUrlError("URL is too long")
    # Control chars / backslashes parse differently across URL
    # parsers (urlparse vs httpx) — refuse the ambiguity outright.
    if any(ord(ch) < 0x21 or ord(ch) == 0x7F for ch in url.strip()) \
            or "\\" in url:
        raise IngestUrlError("URL contains invalid characters")
    parsed = urlparse(url.strip())
    try:
        port = parsed.port
    except ValueError:
        raise IngestUrlError("URL port is invalid") from None
    if port is not None and not 1 <= port <= 65535:
        raise IngestUrlError("URL port is invalid")
    if parsed.scheme not in ("http", "https"):
        raise IngestUrlError("Paste a web address that starts with http:// or https://. Nothing was imported.")
    if parsed.username or parsed.password:
        raise IngestUrlError("That web address has a password inside it. Paste the address without a password. Nothing was imported.")
    host = parsed.hostname
    if not host:
        raise IngestUrlError("URL must have a hostname")
    # Literal IP: check directly, no DNS needed. (IngestUrlError is a
    # ValueError subclass, so the check must not sit inside the
    # try/except that treats ValueError as "not an IP".)
    try:
        ipaddress.ip_address(host)
        is_literal_ip = True
    except ValueError:
        is_literal_ip = False
    if is_literal_ip:
        addresses = (host,)
    else:
        try:
            infos = socket.getaddrinfo(host, None)
        except socket.gaierror:
            raise IngestUrlError("Hostname could not be resolved") from None
        # Dedupe, preserving resolver order (preferred address first).
        addresses = tuple(dict.fromkeys(
            info[4][0] for info in infos if info[4]))
        if not addresses:
            raise IngestUrlError("Hostname could not be resolved")
    if allow_private:
        for addr in addresses:
            ip = ipaddress.ip_address(addr)
            # RAK-C: judge a mapped address by the IPv4 it
            # embeds — ::ffff:8.8.8.8 was refused as reserved
            # while ::ffff:169.254.x must stay refused.
            mapped = getattr(ip, "ipv4_mapped", None)
            if mapped is not None:
                ip = mapped
            if ip.is_link_local or ip.is_reserved or ip.is_multicast \
                    or ip.is_unspecified:
                raise IngestUrlError(
                    "URLs pointing at link-local or reserved addresses "
                    "cannot be fetched")
    elif not all(_is_public_ip(a) for a in addresses):
        raise IngestUrlError("That address points inside this computer or home network, so Sangam will not fetch it. Paste a public web address. Nothing was imported.")
    return PinnedTarget(url=url.strip(), scheme=parsed.scheme, host=host,
                        port=port, addresses=addresses)


def validate_url(url: str) -> str:
    """Validate a URL for server-side fetching. Returns the hostname.

    Raises IngestUrlError on any rejection. Callers that actually
    fetch should use ``resolve_url`` + ``pinned_stream`` so the
    checked addresses are the ones connected to; this wrapper stays
    for save-time validation.
    """
    return resolve_url(url).host


_LOCALHOST_NAMES = ("localhost", "127.0.0.1", "::1")


def resolve_configured_url(url: str) -> PinnedTarget:
    """Resolve a user-configured server URL (CalDAV, telemetry
    collector) at *use* time: https must still resolve public-only
    (DNS may have changed since it was saved), plain http is allowed
    only for a localhost name that still resolves to loopback."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme == "http" and parsed.hostname in _LOCALHOST_NAMES:
        target = resolve_url(url, allow_private=True)
        if not all(ipaddress.ip_address(a).is_loopback
                   for a in target.addresses):
            raise IngestUrlError(
                "That localhost address no longer resolves to this "
                "machine; refusing to send credentials there")
        return target
    if parsed.scheme != "https" or not parsed.hostname:
        raise IngestUrlError(
            "Server address must be https:// (http only for localhost)")
    return resolve_url(url)


# FIX33-D: resolve_url blocks in socket.getaddrinfo — a slow or
# dead DNS server stalled the whole event loop (every chat stream)
# for the resolver timeout on each fetch/validate from async code.
# Async callers use these threadpool twins; the checked addresses
# and every rejection are identical.
async def resolve_url_async(url: str, *,
                            allow_private: bool = False) -> PinnedTarget:
    return await asyncio.to_thread(
        resolve_url, url, allow_private=allow_private)


async def validate_url_async(url: str) -> str:
    return (await resolve_url_async(url)).host


async def resolve_configured_url_async(url: str) -> PinnedTarget:
    return await asyncio.to_thread(resolve_configured_url, url)


@asynccontextmanager
async def pinned_stream(target: PinnedTarget, method: str, *,  # noqa: PLR0913 — one kwarg per request facet
                        headers: dict | None = None,
                        content=None, json=None, data=None, params=None, auth=None,
                        timeout=None, **client_kwargs):
    """Stream a request to a validated address; never re-resolves.

    Tries each validated address in resolver order when connecting
    fails (the request was not sent yet, so retrying the next
    address is safe for any method). Redirects are never followed
    and env proxies are bypassed unless the caller explicitly passes
    ``trust_env`` — a proxy would re-resolve the name and defeat
    the pin (and would verify TLS against the IP, not the name).
    """
    client_kwargs.setdefault("trust_env", False)
    client_kwargs.pop("follow_redirects", None)
    last_error: Exception | None = None
    for address in target.addresses:
        pinned_url, out_headers, extensions = target.request_parts(
            address, headers)
        client = async_client(
            timeout=timeout if timeout is not None else http_fetch_timeout(),
            follow_redirects=False, **client_kwargs)
        await client.__aenter__()
        stream = client.stream(
            method, pinned_url, headers=out_headers, content=content,
            json=json, data=data, params=params, auth=auth,
            extensions=extensions)
        try:
            resp = await stream.__aenter__()
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            last_error = exc
            await client.__aexit__(None, None, None)
            continue
        except BaseException:
            await client.__aexit__(None, None, None)
            raise
        try:
            yield resp
        finally:
            await stream.__aexit__(None, None, None)
            await client.__aexit__(None, None, None)
        return
    assert last_error is not None  # addresses is never empty
    raise last_error


async def pinned_request(target: PinnedTarget, method: str, *,
                         max_bytes: int | None = None, **kwargs):
    """Non-streaming pinned request; returns an httpx.Response whose
    body was read under ``max_bytes`` when given (BodyTooLarge past
    the cap, mid-stream)."""
    async with pinned_stream(target, method, **kwargs) as resp:
        body = (await read_capped(resp, max_bytes)
                if max_bytes is not None else await resp.aread())
        return httpx.Response(resp.status_code, headers=resp.headers,
                              content=body)


def pinned_get_sync(url: str, *, headers: dict | None = None,
                    timeout: float = 10.0,
                    max_bytes: int) -> tuple[int, object, bytes]:
    """Sync public-only pinned GET (artifact external import).

    Returns ``(status, headers, body)``; body is read only for a 2xx
    and capped mid-stream (BodyTooLarge). Redirects are not
    followed — the caller reports the 3xx honestly."""
    target = resolve_url(url)
    last_error: Exception | None = None
    for address in target.addresses:
        pinned_url, out_headers, extensions = target.request_parts(
            address, headers)
        try:
            with sync_client(timeout=timeout, follow_redirects=False,
                             trust_env=False) as client, client.stream(
                    "GET", pinned_url, headers=out_headers,
                    extensions=extensions) as resp:
                if not 200 <= resp.status_code < 300:
                    return resp.status_code, resp.headers, b""
                body = bytearray()
                for chunk in resp.iter_bytes():
                    body += chunk
                    if len(body) > max_bytes:
                        raise BodyTooLarge(
                            f"Response body exceeds {max_bytes} byte limit")
                return resp.status_code, resp.headers, bytes(body)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            last_error = exc
            continue
    assert last_error is not None
    raise last_error


# P24-EXTRACT-RAG: one decoder for every fetched/uploaded text body.
# Before this, web_extract decoded with the declared charset while
# knowledge ingest, the crawler, workflow http_fetch and uploaded
# plain-text files all forced UTF-8 — a windows-1252 page (smart
# quotes, café) came in as replacement-character soup on those paths
# and was then indexed that way, so search could never find the
# words as written. The label rules follow browsers (WHATWG):
# iso-8859-1 / latin1 / us-ascii labels mean windows-1252, because
# the bytes in the 0x80-0x9F range on real pages are smart quotes
# and dashes, not the control characters strict latin-1 gives.
_CP1252_LABELS = frozenset({
    "iso-8859-1", "iso8859-1", "iso88591", "latin1", "latin-1",
    "us-ascii", "ascii", "ansi_x3.4-1968",
    "windows-1252", "cp1252", "cp-1252",
    # P37-EXTRACT-RAG: the remaining WHATWG latin-1 labels;
    # strict iso8859-1 turned smart quotes into controls.
    "iso-ir-100", "csisolatin1", "iso8859", "iso-8859",
    "csascii", "iso-ir-6", "ansi_x3.4-1986", "iso_646.irv:1991",
    "iso646-us", "us", "ibm819", "cp819",
})
# P27-EXTRACT-RAG: WHATWG encoding labels Python's codec registry
# does not know (or knows differently), mapped to the decoder
# browsers use. Without this, a windows-31j page decoded as cp1252
# soup and was indexed that way; gb2312 bytes are really GBK.
# utf-7 is a replacement encoding in browsers — honouring it let a
# declared charset rewrite "+AOk-" into "é", so it is treated as
# no declaration at all.
_CHARSET_ALIASES = {
    "windows-31j": "cp932", "shift-jis": "cp932", "sjis": "cp932",
    "ms932": "cp932", "x-sjis": "cp932",
    # P30-EXTRACT-RAG: the WHATWG decoders for these labels are
    # the superset codecs — GB18030 for gbk/gb2312, windows-949
    # for euc-kr, Big5-HKSCS for big5. The strict codecs turned
    # superset-only characters into replacement soup.
    "gb2312": "gb18030", "gb_2312": "gb18030",
    "gb_2312-80": "gb18030", "gbk": "gb18030",
    "iso-ir-58": "gb18030", "chinese": "gb18030",
    "csiso58gb231280": "gb18030",
    "x-mac-cyrillic": "mac_cyrillic", "x-mac-ukrainian": "mac_cyrillic",
    "ks_c_5601-1987": "cp949", "ksc5601": "cp949",
    "ksc_5601": "cp949", "windows-949": "cp949",
    "euc-kr": "cp949", "cseuckr": "cp949",
    "big5": "big5hkscs", "big5-hkscs": "big5hkscs",
    "cn-big5": "big5hkscs", "csbig5": "big5hkscs",
    "iso-8859-8-i": "iso8859_8", "iso-8859-8-e": "iso8859_8",
    "utf-7": "", "csiso2022kr": "iso2022_kr",
    # P37-EXTRACT-RAG: labels Python's registry does not
    # know (gb-18030 decoded as Arabic soup through the
    # recovery scorer; windows-932/x-mac-roman fell back).
    "gb-18030": "gb18030", "windows-932": "cp932",
    "windows-874": "cp874", "x-mac-roman": "mac_roman",
    "x-euc-jp": "euc_jp", "unicode-1-1-utf-8": "utf-8",
    "csunicode": "utf-16-le", "unicode": "utf-16-le",
}
_CHARSET_SNIFF_BYTES = 65_536


def charset_from_content_type(content_type: str) -> str:
    """Declared charset of a Content-Type header (quotes and
    spaces around "=" tolerated — P27: "charset = windows-1252"
    was silently ignored and the body decoded as UTF-8 soup)."""
    match = re.search(r"charset\s*=\s*[\"']?([\w.-]+)", content_type or "",
                      re.IGNORECASE)
    return match.group(1) if match else ""


def _utf16_without_bom(body: bytes) -> str:
    """Detect BOM-less UTF-16 by its NUL pattern (P27-EXTRACT-RAG).

    A UTF-16LE text body has a NUL in nearly every odd byte and
    printable bytes in the even ones (BE mirrored); UTF-8/cp1252
    text essentially never contains NULs at all. Returns the codec
    name or "" — only a strong pattern counts, so binary bodies
    and ordinary text are untouched."""
    sample = body[:4096]
    if len(sample) < 32:
        return ""
    pairs = len(sample) // 2
    odd_nuls = sum(1 for i in range(1, pairs * 2, 2) if sample[i] == 0)
    even_nuls = sum(1 for i in range(0, pairs * 2, 2) if sample[i] == 0)
    if odd_nuls > pairs * 0.9 and even_nuls < pairs * 0.05:
        return "utf-16-le"
    if even_nuls > pairs * 0.9 and odd_nuls < pairs * 0.05:
        return "utf-16-be"
    return ""


def _wide_without_bom(body: bytes) -> str:
    """Detect BOM-less UTF-16/32 beyond the ASCII NUL pattern
    (P28-EXTRACT-RAG).

    The P27 pattern only fires when nearly every high byte is
    NUL — true for Latin text, false for Hindi/CJK UTF-16 (high
    byte 0x09/0x4E) and for UTF-32. A text body containing NULs
    is not UTF-8/cp1252 text at all, so when NULs are present
    each wide codec is tried on the sample and scored by how
    much of it decodes to real characters; only a clear winner
    counts, so binary bodies stay untouched."""
    import unicodedata  # noqa: PLC0415 — stdlib, local

    sample = body[:4096]
    if len(sample) < 32 or sample.count(b"\x00") < 2:
        return _utf16_without_bom(body)
    scores = []
    for codec, unit in (("utf-32-le", 4), ("utf-32-be", 4),
                        ("utf-16-le", 2), ("utf-16-be", 2)):
        trimmed = sample[:len(sample) - len(sample) % unit]
        text = trimmed.decode(codec, errors="replace")
        if not text:
            continue
        # Weighted: a wrong-endian reading also decodes to real
        # characters (Hindi UTF-16LE read as BE is braille/CJK/
        # symbols), so letters/marks/numbers/punctuation and
        # ordinary spaces score full, symbols and exotic spaces
        # (the BE reading of a space is U+2000) score little.
        def weight(ch: str) -> float:
            if ch in " \t\n\r":
                return 1.0
            category = unicodedata.category(ch)
            if category[0] in "LMNP":
                return 1.0
            if category == "Zs":
                return 0.3
            if category[0] == "S":
                return 0.1
            return 0.0

        scores.append(
            (sum(weight(ch) for ch in text) / len(text), codec))
    scores.sort(reverse=True)
    if scores and scores[0][0] >= 0.95 and (
            len(scores) == 1 or scores[0][0] - scores[1][0] >= 0.05):
        return scores[0][1]
    return _utf16_without_bom(body)


# P29-EXTRACT-RAG: legacy bytes under a utf-8 (or missing)
# declaration used to fall back to windows-1252 unconditionally,
# so a Shift_JIS/GBK/Big5/EUC-KR/cp1251/cp1256/cp874 page whose
# charset header lied (or was absent) was indexed as soup and
# search could never find its words. Candidates are scored by
# how much of the reading is common letters of one script;
# only a clear winner over the cp1252 reading counts, and a
# reading whose accented letters are a minority (genuine
# French/German/Spanish cp1252) is never second-guessed.
_COMMON_HAN = frozenset(
    "的一是了人我在有他这为之大来以个中上们到说国和地也子时道出而要于就"
    "下得可你年生自会那后能对着事其里所去行过家十用发天如然作方成者多"
    "日都三小军二无同么经法当起与好看学进种将还分此心前面又定见只主没"
    "公从們個為來時國說產裡後麼這點開關門問間頭實當現將還進過運遠連選"
    "邊那裡還繁體測試文章內容氣園日本語天気今日良文章")
_COMMON_HANGUL = frozenset(
    "이가을를은는에의하로도에서와과한하다입니다것수있는사람우리오늘날씨"
    "좋습니다한국어문장테스트")
_COMMON_SCRIPT = {
    "cyrillic": frozenset("аеёиоуыэюяонтсрвлкмдпугзбчйхжш"),
    "greek": frozenset("αειοτνρσπυκμλδγβφωήάέίόύώϊϋς"),
    "hebrew": frozenset("הויתלמנאבשרדקעפצחטסגכזםןףץך"),
    "arabic": frozenset("المنهيورتبعدسفقكجحخضغطظزذثشصؤئءآأإةى"),
    "thai": frozenset("ารนเอยงกมวดตสบปทหลคชพฟะิีึืุู่้๊๋็ัแโใไฤำๆฯ"),
    # P30-EXTRACT-RAG: central/east-European and Turkish
    # letters are common Latin too — without them a Czech
    # cp1250 body scored as Cyrillic soup and was "recovered"
    # into the wrong script.
    "latin": frozenset(
        "éàèùçäöüßáíóúñâêîôûëïÿæœøå"
        "šžčřěňďťľĺŕőűşğışiāēīōūăâîșțąćęłńśźżőű"),
}
_LEGACY_CANDIDATES = (
    "cp932", "gb18030", "big5hkscs", "cp949", "euc_jp",
    "cp1251", "cp1256", "cp1255", "cp1253", "cp874",
    "koi8_r", "cp1250", "cp1254", "cp1257", "mac_roman",
)


_SCRIPT_RANGES = (
    (0x4E00, 0x9FFF, "han"), (0x3040, 0x30FF, "kana"),
    (0xAC00, 0xD7AF, "hangul"), (0x0400, 0x04FF, "cyrillic"),
    (0x0600, 0x06FF, "arabic"), (0x0590, 0x05FF, "hebrew"),
    (0x0370, 0x03FF, "greek"), (0x0E00, 0x0E7F, "thai"),
    (0x00C0, 0x024F, "latin"),
)


def _script_bucket(ch: str) -> str:
    code = ord(ch)
    for low, high, bucket in _SCRIPT_RANGES:
        if low <= code <= high:
            return bucket
    return "other"


def _decode_score(  # noqa: PLR0911, PLR0912 — one branch per script family
        text: str) -> tuple[float, int]:
    """(score, non-ASCII count) for one candidate reading."""
    import unicodedata  # noqa: PLC0415 — stdlib, local

    score = 0.0
    nonascii = 0
    buckets: dict[str, int] = {}
    for i, ch in enumerate(text):
        code = ord(ch)
        if code < 128:
            if not (ch.isprintable() or ch in "\t\n\r"):
                score -= 5
            continue
        nonascii += 1
        bucket = _script_bucket(ch)
        category = unicodedata.category(ch)
        if ch.isalpha() or category[0] == "M":
            buckets[bucket] = buckets.get(bucket, 0) + 1
        if 0xE000 <= code <= 0xF8FF:
            score -= 5  # private use: a wrong multibyte reading
        elif 0xFF66 <= code <= 0xFF9F:
            score -= 2  # halfwidth kana soup
        elif ch in _COMMON_HAN or ch in _COMMON_HANGUL:
            score += 3
        elif bucket == "kana":
            score += 2
        elif bucket in _COMMON_SCRIPT:
            if ch.lower() in _COMMON_SCRIPT[bucket]:
                # Caseless scripts (Arabic/Hebrew/Thai) score as
                # lowercase; a capital common letter scores less.
                score += 3 if ch.islower()                     or ch.lower() == ch.upper() else 1.5
            elif ch.isalpha() or category[0] == "M":
                score += 0.5
            else:
                score -= 0.5
        elif bucket in ("han", "hangul"):
            score += 0.5  # a rare character, not a common one
        elif ch in "。、，！？：；「」『』・ー…—–‘’“”«»":
            score += 1.5
        elif category[0] == "P":
            score -= 0.5
        elif category[0] == "S":
            score -= 1
        else:
            score -= 2
        if ch.isupper() and i > 0 and text[i - 1].isalpha():
            score -= 2.5  # capitals inside a word: mojibake
    total = sum(buckets.values())
    if total:
        significant = {b for b, c in buckets.items()
                       if c >= max(2, 0.2 * total)}
        # Han+kana is ordinary Japanese; any other script mix
        # is a wrong reading (GBK read as EUC-KR, and kin).
        if len(significant) > 1 and significant != {"han", "kana"}:
            dominant = max(buckets, key=buckets.get)
            score -= 0.7 * sum(
                c for b, c in buckets.items()
                if b in significant and b != dominant)
    return score, nonascii


def _legacy_recovery(body: bytes,
                     baseline_codec: str = "cp1252",
                     margin: float = 0.15) -> str | None:
    """The legacy reading of a body that is not valid UTF-8, or
    None when the baseline reading remains the honest fallback.

    P30-EXTRACT-RAG: the baseline can be a declared legacy
    charset, not only windows-1252 — legacy bytes under a
    different legacy declaration (EUC-JP declared Shift_JIS,
    Big5 declared GBK, cp1251 declared windows-1252) were
    indexed as soup. The declared reading is only displaced by
    a clear winner (a wider margin than the undeclared case),
    and the minority-accent guard still protects genuine
    western text."""
    sample = body[:16_384]
    baseline = sample.decode(baseline_codec, errors="replace")
    base_score, base_nonascii = _decode_score(baseline)
    letters = sum(1 for ch in baseline if ch.isalpha())
    nonascii_letters = sum(
        1 for ch in baseline if ord(ch) > 127 and ch.isalpha())
    broken = baseline.count("\ufffd") >= 5
    if base_nonascii < 10 or not letters \
            or (nonascii_letters / letters < 0.35
                and not broken):
        # Too little evidence, or accented letters are a
        # minority — genuine western cp1252, never second-guessed.
        return None
    base_per = base_score / base_nonascii
    best: tuple[float, str] | None = None
    for codec in _LEGACY_CANDIDATES:
        if codec == baseline_codec:
            continue
        text = None
        for trim in range(4):
            try:
                text = sample[:len(sample) - trim].decode(codec)
                break
            except (UnicodeDecodeError, LookupError):
                continue
        if text is None:
            continue
        score, nonascii = _decode_score(text)
        if nonascii < 10:
            continue
        per = score / nonascii
        if per >= 1.4 and per > base_per + margin and (
                best is None or per > best[0]):
            best = (per, codec)
    if best is None:
        return None
    return body.decode(best[1], errors="replace")


def _iso2022_recovery(body: bytes) -> str | None:
    """Decode an undeclared ISO-2022 body by its escape
    designators (P30-EXTRACT-RAG).

    ESC $ B / ESC ( J is unambiguously Japanese, ESC $ ) C
    Korean, ESC $ ) A/G Chinese — no other encoding emits
    these sequences in text. Without this the body came in as
    escape-sequence soup and search found none of its words."""
    sample = body[:65_536]
    if b"\x1b" not in sample:
        return None
    codec = ""
    if b"\x1b$B" in sample or b"\x1b$(B" in sample \
            or b"\x1b$(D" in sample or b"\x1b(J" in sample \
            or b"\x1b(I" in sample:
        codec = "iso2022_jp"
    elif b"\x1b$)C" in sample:
        codec = "iso2022_kr"
    elif b"\x1b$)A" in sample or b"\x1b$)G" in sample \
            or b"\x1b$(A" in sample or b"\x1b$(G" in sample:
        codec = "iso2022_cn"
    if not codec:
        return None
    text = body.decode(codec, errors="replace")
    if "\x1b" in text or not any(ord(ch) > 127 for ch in text):
        return None
    return text



def decode_body(  # noqa: PLR0911, PLR0912, PLR0915 — one branch per decoding rule
        body: bytes, declared_charset: str = "") -> str:
    """Decode a text body with its own charset when known.

    Order: BOM, declared charset, an HTML <meta charset> / XML
    declaration sniffed from the head bytes, then UTF-8. A body
    declared UTF-8 that is not valid UTF-8 is re-decoded as
    windows-1252 (the encoding such pages almost always are)
    instead of replacement-character soup; other charsets keep
    their own replacement behaviour so e.g. a damaged Shift_JIS
    page is not mangled into cp1252 gibberish.

    P27-EXTRACT-RAG: WHATWG labels resolve through
    _CHARSET_ALIASES, spaces around "=" sniff correctly, a
    BOM-less UTF-16 body is recognised by its NUL pattern, and a
    utf-16/utf-32 declaration over a body with no NUL pattern
    that is valid UTF-8 is a lying declaration — honouring it
    produced CJK soup, so the UTF-8 reading wins.
    P28-EXTRACT-RAG: BOM-less UTF-16 in non-Latin scripts and
    BOM-less UTF-32 are recognised by decode scoring (their high
    bytes are not NUL), a wide body wins over a lying utf-8
    declaration, and a single-byte declaration over a body that
    is valid UTF-8 with mojibake markers under that declaration
    (cafÃ©) is likewise lying — the UTF-8 reading wins. Genuine
    single-byte bytes are not valid UTF-8 and are untouched.
    P29-EXTRACT-RAG: the same lying-declaration rule covers
    legacy multibyte charsets (UTF-8 under a Shift_JIS/GBK/
    EUC-KR/Big5 declaration, Hindi under iso-8859-1, Russian
    under cp1251), and legacy bytes under a utf-8/missing
    declaration are recovered by scored candidate readings
    instead of unconditional windows-1252 soup — genuine
    western cp1252 (accented letters a minority) is untouched.
    """
    import codecs  # noqa: PLC0415 — stdlib, local to keep top tidy

    if body.startswith(codecs.BOM_UTF8):
        return body.decode("utf-8-sig", errors="replace")
    if body.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return body.decode("utf-32", errors="replace")
    if body.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return body.decode("utf-16", errors="replace")

    def resolve(label: str) -> str:
        label = label.strip().strip("\"'").lower()
        if label == "x-user-defined":
            # P31-EXTRACT-RAG: WHATWG x-user-defined is its own
            # encoding (0x80-0x9F map to U+F780-U+F79F), not
            # windows-1252 — decoding it as cp1252 invented
            # smart quotes the page never published.
            return "x-user-defined"
        if label in _CP1252_LABELS:
            return "cp1252"
        if label in _CHARSET_ALIASES:
            return _CHARSET_ALIASES[label]
        if not label:
            return ""
        try:
            codecs.lookup(label)
        except (LookupError, ValueError):
            return ""
        return label

    charset = resolve(declared_charset or "")
    if not charset:
        head = body[:_CHARSET_SNIFF_BYTES].decode("ascii", errors="ignore")
        match = (re.search(r"<meta[^>]+charset\s*=\s*[\"']?([\w.-]+)",
                           head, re.IGNORECASE)
                 or re.search(r"<\?xml[^>]+encoding\s*=\s*[\"']([\w.-]+)",
                              head, re.IGNORECASE))
        charset = resolve(match.group(1)) if match else ""
        if not charset:
            # No declaration anywhere: a BOM-less UTF-16 body
            # would otherwise come in as NUL soup.
            charset = _wide_without_bom(body) or "utf-8"
    if charset == "x-user-defined":
        return "".join(
            chr(0xF700 + byte) if 0x80 <= byte <= 0x9F
            else chr(byte) for byte in body)
    wide = _wide_without_bom(body)
    if wide and charset.replace("_", "-") not in (
            "utf-16", "utf-16-le", "utf-16-be",
            "utf-32", "utf-32-le", "utf-32-be"):
        # NUL-bearing wide text under a utf-8/single-byte
        # declaration is NUL soup if the declaration is honoured.
        charset = wide
    if charset.replace("_", "-") in (
            "utf-16", "utf-16-le", "utf-16-be",
            "utf-32", "utf-32-le", "utf-32-be") \
            and not wide and b"\x00" not in body[:4096]:
        try:
            return body.decode("utf-8")
        except UnicodeDecodeError:
            pass  # declaration may be right after all; fall through
    if charset.replace("_", "-") not in ("utf-8", "utf8") \
            and not charset.startswith("iso2022"):
        try:
            utf8_text = body.decode("utf-8")
        except UnicodeDecodeError:
            utf8_text = ""
        nonascii = sum(ord(ch) > 127 for ch in utf8_text)
        if nonascii >= 6:
            # A whole body that is valid UTF-8 with real
            # non-ASCII content is UTF-8, whatever legacy
            # charset it declares: genuine Shift_JIS/GBK/cp1251
            # bytes do not accidentally form valid UTF-8
            # sequences throughout (P29-EXTRACT-RAG).
            return utf8_text
        if utf8_text and nonascii >= 2 and charset.startswith((
                "cp125", "windows-125", "iso8859", "iso-8859",
                "latin", "koi8", "mac")):
            declared_text = body.decode(charset, errors="replace")
            # UTF-8 lead+continuation bytes seen through a
            # single-byte lens (cafÃ©, à¤¹, Ð°), generalised
            # from the P28 Ã/Â-only markers. P30-EXTRACT-RAG:
            # the cp1251 lens reads the pair as Г©/Ð° — a
            # Cyrillic capital plus a Latin-1 symbol.
            if re.search(r"[Â-ô][\u0080-\u00bf]|â€"
                         r"|[ÐÑÃÂВГ][\u0080-\u00ff]",
                         declared_text):
                return utf8_text
    if charset.replace("_", "-") in ("utf-8", "utf8"):
        iso2022 = _iso2022_recovery(body)
        if iso2022 is not None:
            return iso2022
    try:
        text = body.decode(charset)
    except (UnicodeDecodeError, LookupError, ValueError):
        if charset.replace("_", "-") in ("utf-8", "utf8"):
            recovered = _legacy_recovery(body)
            if recovered is not None:
                return recovered
            return body.decode("cp1252", errors="replace")
        # P30-EXTRACT-RAG: a declared legacy charset the bytes
        # do not even decode under is lying; a scored candidate
        # reading beats replacement soup.
        recovered = _legacy_recovery(
            body, baseline_codec=charset, margin=0.5)
        if recovered is not None:
            return recovered
        return body.decode(charset, errors="replace")
    if charset.replace("_", "-") not in ("utf-8", "utf8") \
            and not charset.startswith(("iso2022", "utf-16",
                                        "utf-32")) \
            and sum(ord(ch) > 127 for ch in text[:16_384]) >= 10:
        # P30-EXTRACT-RAG: decodable but wrong — EUC-JP bytes
        # decode as halfwidth soup under Shift_JIS, Big5 as
        # mixed kana/Han under GBK. Only a clear scored winner
        # displaces the declared reading.
        recovered = _legacy_recovery(
            body, baseline_codec=charset, margin=0.5)
        if recovered is not None:
            return recovered
    return text


_TAG_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def html_to_text(body: str) -> str:
    """Strip script/style/tags, unescape entities, collapse whitespace."""
    text = _TAG_RE.sub(" ", body)
    text = _HTML_TAG_RE.sub(" ", text)
    text = html_lib.unescape(text)
    return _WS_RE.sub(" ", text).strip()


def _idna_host(host: str) -> str:
    """Punycode form of a Unicode host (münchen.de ==
    xn--mnchen-3ya.de for dedupe); ASCII hosts pass through."""
    host = host.rstrip(".")
    if host.isascii():
        return host
    try:
        return host.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        return host


def slug_from_url(url: str) -> str:
    """A readable filename for an ingested page, e.g. example.com-docs-guide.

    P21-EXTRACT: the slug is the dedupe key for ingested/extracted
    pages, so it must distinguish pages the readable part cannot:
    a query string (``?id=1`` vs ``?id=2`` — different pages that
    used to dedupe into whichever was saved first) or a path long
    enough to be truncated. Those get a short hash of the
    normalised URL appended; plain short URLs keep the historical
    readable slug byte-for-byte.

    P26-EXTRACT-RAG: a tracking-only query no longer hashes (the
    same page shared from a newsletter dedupes with the plain
    URL), and a non-Latin path no longer slugs to the bare host —
    हिंदी and मराठी pages collided into one dedupe key, so the
    second import silently returned the first page.

    P27-EXTRACT-RAG: the readable slug joins path segments with
    "-", so a segment that itself contains "-" (or ".", "~", any
    non-alphanumeric) collides with a different page: /a-b and
    /a/b shared one slug, as did /guide.html and /guide-html —
    the second import silently returned the first page. Those
    paths get the disambiguating hash; plain alphanumeric
    segment paths keep the historical slug byte-for-byte.
    """
    parsed = urlparse(url)
    host = _idna_host((parsed.hostname or "page").lower())
    # P27-EXTRACT-RAG: readable part from the canonical path, so
    # a percent-encoded UTF-8 path and the same path raw slug
    # identically (the hash already agreed; the prefix did not).
    raw_path = urlparse(normalize_url(url)).path or parsed.path or ""
    path = re.sub(r"[^a-zA-Z0-9]+", "-", raw_path.strip("/")).strip("-")
    name = f"{host}-{path}" if path else host
    segments = [s for s in raw_path.split("/") if s]
    lossy = any(not segment.isalnum() or not segment.isascii()
                for segment in segments)
    if "?" in normalize_url(url) or len(name) > 80 or lossy:
        digest = hashlib.sha256(
            normalize_url(url).encode("utf-8")).hexdigest()[:8]
        name = f"{name[:71]}-{digest}"
    return (name[:80] or "page") + ".txt"


# Query parameters that identify the click, not the page
# (P26-EXTRACT-RAG). Deliberately not "ref"/"source"/"page"/"id":
# those change the content on real sites.
_TRACKING_PARAMS = frozenset({
    "fbclid", "gclid", "dclid", "gclsrc", "msclkid", "yclid",
    "twclid", "li_fat_id", "igshid", "mc_cid", "mc_eid", "_ga",
    "_gl", "vero_id", "wickedid", "hsa_acc", "hsa_cam",
    "hsa_grp", "hsa_ad", "hsa_src", "hsa_tgt", "hsa_kw",
    "hsa_mt", "hsa_net", "hsa_ver", "__hstc", "__hssc", "__hsfp",
    "hsctatracking", "mkt_tok", "rb_clickid", "s_cid",
})
_UNRESERVED = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_PERCENT_RE = re.compile(r"%([0-9A-Fa-f]{2})")


def _canonical_path(path: str) -> str:
    """Percent-normalise (decode unreserved, uppercase the rest —
    %2F stays encoded, it is data not a separator) and remove dot
    segments, per RFC 3986 §6.2.2.

    P27-EXTRACT-RAG: a percent-encoded UTF-8 path and the same
    path written raw are one page (share links encode, browsers
    show raw); decode percent byte runs that form valid UTF-8
    for non-ASCII characters. Invalid byte runs stay encoded and
    distinct."""
    def _percent(match: re.Match) -> str:
        char = chr(int(match.group(1), 16))
        return char if char in _UNRESERVED else "%" + match.group(1).upper()

    path = _PERCENT_RE.sub(_percent, path or "/")

    def _utf8_run(match: re.Match) -> str:
        raw = bytes(int(h, 16) for h in re.findall(
            r"%([0-9A-F]{2})", match.group(0)))
        try:
            decoded = raw.decode("utf-8")
        except UnicodeDecodeError:
            return match.group(0)
        # Only non-ASCII characters decode: an encoded ASCII
        # reserved char (%2F, %3F) is data and stays encoded.
        if all(ord(ch) > 127 for ch in decoded):
            return decoded
        return match.group(0)

    path = re.sub(r"(?:%[0-9A-F]{2})+", _utf8_run, path)
    segments: list[str] = []
    for segment in path.split("/"):
        if segment == ".":
            continue
        if segment == "..":
            if segments:
                segments.pop()
            continue
        segments.append(segment)
    out = "/".join(segments)
    if not out.startswith("/"):
        out = "/" + out
    if len(out) > 1:
        out = out.rstrip("/") or "/"
    return out


def normalize_url(url: str) -> str:
    """Canonical form for dedupe: lowercase scheme/host (IDN in
    punycode, trailing dot dropped), fragment stripped, default
    ports dropped, dot segments and percent-encoding normalised,
    tracking parameters removed and the remaining query sorted
    (P26-EXTRACT-RAG — the same page shared with utm/fbclid tags
    or a reordered query is one document, not three). Real query
    parameters are kept: they change the page. A URL that fails
    to parse is returned stripped. Dedupe only — fetching always
    uses the URL as given, SSRF/robots checks untouched."""
    try:
        parsed = urlparse((url or "").strip())
        scheme = (parsed.scheme or "https").lower()
        host = _idna_host((parsed.hostname or "").lower())
        if not host:
            return (url or "").strip()
        port = parsed.port
        if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
            port = None
        shown_host = f"[{host}]" if ":" in host else host
        netloc = f"{shown_host}:{port}" if port else shown_host
        out = f"{scheme}://{netloc}{_canonical_path(parsed.path)}"
        pairs = [
            (key, value)
            for key, value in parse_qsl(parsed.query,
                                        keep_blank_values=True)
            if not key.lower().startswith("utm_")
            and key.lower() not in _TRACKING_PARAMS
        ]
        if pairs:
            # P28-EXTRACT-RAG: sort by key only (stable), so
            # duplicate parameters keep their order — ?a=1&a=2
            # and ?a=2&a=1 are different pages where the first
            # value wins, and sorting pairs collided them.
            out += "?" + urlencode(
                sorted(pairs, key=lambda pair: pair[0]),
                quote_via=quote)
        return out
    except (ValueError, TypeError):
        return (url or "").strip()


async def fetch_page_text(url: str) -> tuple[str, str]:
    """SSRF-guarded fetch shared by the knowledge ingest endpoint and
    notebook ingest-on-add. Returns (plain text, content type).
    Raises IngestUrlError on rejection and ValueError/RuntimeError
    subclasses on fetch/extraction failure; callers translate those
    into HTTP statuses (or, for notebook add, a failed-ingest note
    that never blocks creating the source row)."""
    try:
        status, headers, body = await get_capped(
            url, max_bytes=MAX_BODY_BYTES,
            headers={"User-Agent": "Sangam/1.0 (+local-first)"})
    except BodyTooLarge:
        raise IngestUrlError("Page exceeds 2 MB ingestion limit") from None
    except IngestUrlError:
        raise
    except Exception as exc:  # noqa: BLE001 — network failure is a fetch failure
        raise RuntimeError(f"Could not fetch URL ({exc})") from exc
    if status in (301, 302, 303, 307, 308):
        raise IngestUrlError("Redirects are not followed for ingestion")
    if status != 200:
        raise RuntimeError(f"URL returned HTTP {status}")
    content_type = (headers.get("content-type") or "").lower()
    if "text/html" not in content_type and "text/plain" not in content_type:
        raise IngestUrlError(f"Unsupported content type: {content_type or 'unknown'}")
    decoded = decode_body(body, charset_from_content_type(content_type))
    text = html_to_text(decoded) if "text/html" in content_type \
        else decoded.strip()
    if not text:
        raise IngestUrlError("No readable text found on the page")
    return text, content_type


async def fetch_raw_bytes(url: str) -> bytes:
    """SSRF-guarded raw fetch for feed sync (P8-CONN-1): same guard,
    no-redirect and size-cap rules as fetch_page_text, but returns the
    body bytes for XML parsing. Only feed-ish content types accepted."""
    try:
        status, headers, body = await get_capped(
            url, max_bytes=MAX_BODY_BYTES,
            headers={"User-Agent": "Sangam/1.0 (+local-first)",
                     "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"})
    except BodyTooLarge:
        raise IngestUrlError("Feed exceeds 2 MB sync limit") from None
    except IngestUrlError:
        raise
    except Exception as exc:  # noqa: BLE001 — network failure is a fetch failure
        raise RuntimeError(f"Could not fetch feed ({exc})") from exc
    if status in (301, 302, 303, 307, 308):
        raise IngestUrlError("Redirects are not followed for feed sync")
    if status != 200:
        raise RuntimeError(f"Feed returned HTTP {status}")
    content_type = (headers.get("content-type") or "").lower()
    if not any(kind in content_type for kind in
               ("xml", "rss", "atom", "text/plain")):
        raise IngestUrlError(
            f"Unsupported feed content type: {content_type or 'unknown'}")
    return body
