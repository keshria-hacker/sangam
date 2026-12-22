"""backend/media_fetch.py — Phase 16 P16-REF2: save a video/audio
from a link the user pastes, using a downloader already installed
on this computer.

Decision on merits (recorded in docs/planning/phase16/P16-REF2.md):
the downloader is an EXTERNAL binary, never vendored, never bundled,
never linked. Its core is public-domain (Unlicense) but the ready-made
executables its project publishes contain GPLv3+ code, and extractors
for a thousand sites change weekly — vendoring would freeze a stale,
licence-mixed copy inside Sangam. Invoking a program the user installed
themselves (the ffmpeg precedent, P16-CAPABILITY) keeps Sangam clean
and current, and degrades honestly when it is absent.

Safety bounds, all enforced here:
- only http/https links whose host resolves to public addresses
  (the ingest_url resolver; private/local/reserved refused). Q3:
  the downloader's own re-resolution/redirects used to be an SSRF
  TOCTOU residual — it now runs behind a local validating proxy
  (``_PinnedProxy``) that resolves every CONNECT/HTTP target,
  refuses any non-public address, and connects to the validated
  IP itself, so DNS rebinding cannot move a connection and a
  redirect to a private address is refused at fetch time.
  Residual, stated not hidden: a downloader path that ignores the
  proxy or speaks a non-HTTP protocol would bypass the pin; the
  config file that could arrange that is ignored
  (``--ignore-config``) and no external downloader is configured;
- one item only (--no-playlist), size cap, time cap, no browser
  cookies, no credentials, no caller-supplied flags ever;
- only media Sangam already accepts (mp4/m4a/mp3/webm/ogg/wav);
  anything else is refused and deleted, never saved.
Only save media you have the right to save; the note says so in UI.
"""
from __future__ import annotations

import contextlib
import re
import select
import shutil
import socket
import subprocess
import threading
from pathlib import Path
from .python_child import no_window_kwargs

_BINARY = "yt-dlp"
_MAX_BYTES = 500 * 1024 * 1024
_TIMEOUT_S = 900
_MODES = ("video", "audio")
_HEIGHTS = (360, 480, 720, 1080)
_EXT_MIME = {"mp4": "video/mp4", "webm": "video/webm", "m4a": "audio/mp4",
             "mp3": "audio/mpeg", "ogg": "audio/ogg", "wav": "audio/wav"}


class FetchError(ValueError):
    """Plain-language failure: tool missing, bad link, fetch failed."""


def capabilities() -> dict:
    path = shutil.which(_BINARY)
    return {
        "available": bool(path),
        "bundled": False,
        "runs_on": "this computer",
        "needs_ai_or_key": False,
        "modes": list(_MODES),
        "max_heights": list(_HEIGHTS),
        "note": (
            "Saving from a link runs on this computer with the "
            "downloader you installed. Only save media you have the "
            "right to save."
            if path else
            "The link downloader is not installed on this computer, so "
            "saving from a link is unavailable here. Install yt-dlp "
            "to enable it; Sangam does not bundle it and nothing was "
            "sent anywhere."),
    }


def _resolve_public(url: str) -> str:
    from .ingest_url import IngestUrlError, resolve_url  # noqa: PLC0415 — lazy: ingest pulls httpx stack

    try:
        resolve_url(url)
    except IngestUrlError as exc:
        raise FetchError(str(exc)) from exc
    return url.strip()


def validate_fetch_url(url: str) -> str:
    if not isinstance(url, str):
        raise FetchError("Paste one complete link, with no spaces.")
    url = url.strip()
    if not url or len(url) > 2000 or any(c.isspace() for c in url):
        raise FetchError("Paste one complete link, with no spaces.")
    if not re.match(r"^https?://", url, re.IGNORECASE):
        raise FetchError("The link must start with http:// or https://")
    return _resolve_public(url)


def validate_fetch(mode: str | None, max_height: int | None) -> tuple[str, int]:
    # P51B99-A: a non-string mode / non-numeric height raised
    # AttributeError/ValueError past the route's FetchError -> 422
    # mapping (a 500 for a plain bad fetch choice, e.g. from a
    # stored/retry job input). Refuse in plain language instead.
    if mode is not None and not isinstance(mode, str):
        raise FetchError("mode must be 'video' or 'audio'")
    mode = (mode or "video").strip().lower()
    if mode not in _MODES:
        raise FetchError("mode must be 'video' or 'audio'")
    if max_height is None or max_height == "":
        height = 720
    elif isinstance(max_height, bool) or not isinstance(
            max_height, (int, str)) \
            or (isinstance(max_height, str)
                and not max_height.strip().isdigit()):
        raise FetchError(
            "max_height must be one of " + ", ".join(map(str, _HEIGHTS)))
    else:
        height = int(max_height)
    if height not in _HEIGHTS:
        raise FetchError(
            "max_height must be one of " + ", ".join(map(str, _HEIGHTS)))
    return mode, height



class _PinnedProxy:
    """Local HTTP proxy that pins every connection to a validated IP.

    yt-dlp is pointed at ``http://127.0.0.1:<ephemeral>``; for each
    CONNECT (https) or absolute-form request (http) the proxy
    resolves the target host itself, refuses the request unless
    EVERY resolved address is public, and connects to a validated
    address directly. The name is never resolved by the downloader,
    so there is no validate-then-re-resolve window, and redirects
    the downloader follows re-enter the proxy and are revalidated
    the same way. ``resolver``/``is_public`` are test seams only;
    production uses getaddrinfo + ingest_url's public test.
    """

    def __init__(self, *, resolver=None, is_public=None):
        self._resolver = resolver
        self._is_public = is_public
        self._listener: socket.socket | None = None
        self._clients: set[socket.socket] = set()
        self._lock = threading.Lock()
        self._sem = threading.Semaphore(32)
        self.port = 0

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self) -> _PinnedProxy:
        self._listener = socket.create_server(("127.0.0.1", 0))
        self._listener.settimeout(1.0)
        self.port = self._listener.getsockname()[1]
        threading.Thread(target=self._accept_loop, daemon=True).start()
        return self

    def __exit__(self, *exc) -> None:
        if self._listener is not None:
            self._listener.close()
            self._listener = None
        with self._lock:
            clients = list(self._clients)
        for sock in clients:
            with contextlib.suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)
            sock.close()

    def _accept_loop(self) -> None:
        while self._listener is not None:
            try:
                client, _ = self._listener.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            if not self._sem.acquire(blocking=False):
                client.close()
                continue
            with self._lock:
                self._clients.add(client)
            threading.Thread(
                target=self._handle, args=(client,), daemon=True).start()

    def _resolve_public(self, host: str) -> list[str]:
        if self._resolver is not None:
            addresses = list(self._resolver(host))
        else:
            infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
            addresses = list(dict.fromkeys(
                info[4][0] for info in infos if info[4]))
        is_public = self._is_public
        if is_public is None:
            from .ingest_url import _is_public_ip  # noqa: PLC0415

            is_public = _is_public_ip
        if not addresses or not all(is_public(a) for a in addresses):
            raise FetchError(f"refused non-public target {host!r}")
        return addresses

    def _connect(self, host: str, port: int) -> socket.socket:
        last: OSError | None = None
        for address in self._resolve_public(host):
            try:
                return socket.create_connection((address, port), timeout=30)
            except OSError as exc:
                last = exc
        raise FetchError(f"could not connect to {host!r}: {last}")

    @staticmethod
    def _read_head(client: socket.socket) -> tuple[bytes, bytes]:
        data = b""
        while b"\r\n\r\n" not in data and len(data) < 65536:
            chunk = client.recv(8192)
            if not chunk:
                break
            data += chunk
        head, _, rest = data.partition(b"\r\n\r\n")
        return head, rest

    @staticmethod
    def _tunnel(a: socket.socket, b: socket.socket) -> None:
        socks = [a, b]
        while True:
            try:
                readable, _, _ = select.select(socks, [], [], 60)
            except (OSError, ValueError):
                return
            if not readable:
                return
            for src in readable:
                try:
                    chunk = src.recv(65536)
                except OSError:
                    return
                if not chunk:
                    return
                dst = b if src is a else a
                try:
                    dst.sendall(chunk)
                except OSError:
                    return

    def _handle(self, client: socket.socket) -> None:
        upstream: socket.socket | None = None
        try:
            client.settimeout(30)
            head, rest = self._read_head(client)
            lines = head.decode("iso-8859-1").split("\r\n")
            parts = lines[0].split(" ") if lines else []
            if len(parts) != 3:
                client.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
                return
            method, target, _version = parts
            if method.upper() == "CONNECT":
                host, _, port_s = target.rpartition(":")
                host = host.strip("[]")
                # FIX4-SEC: an out-of-range port raised OverflowError
                # out of _handle (not in its except tuple), killing
                # the handler thread without a clean refusal.
                port = int(port_s) if port_s.isdigit() else 443
                if not 1 <= port <= 65535 or not host or "@" in host:
                    client.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
                    return
                upstream = self._connect(host, port)
                client.sendall(
                    b"HTTP/1.1 200 Connection Established\r\n\r\n")
                if rest:
                    upstream.sendall(rest)
            else:
                match = re.match(
                    r"^http://(\[[^\]]+\]|[^/:]+)(?::(\d+))?(/.*)?$",
                    target, re.IGNORECASE)
                if not match:
                    client.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
                    return
                host = match.group(1).strip("[]")
                port = int(match.group(2) or 80)
                if not 1 <= port <= 65535 or "@" in host:
                    client.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
                    return
                path = match.group(3) or "/"
                upstream = self._connect(host, port)
                kept = [ln for ln in lines[1:]
                        if not ln.lower().startswith("proxy-")]
                request = "\r\n".join(
                    [f"{method} {path} HTTP/1.1", *kept]).encode(
                        "iso-8859-1") + b"\r\n\r\n" + rest
                upstream.sendall(request)
            client.settimeout(None)
            upstream.settimeout(None)
            self._tunnel(client, upstream)
        except (FetchError, OSError, ValueError):
            with contextlib.suppress(OSError):
                client.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\n")
        finally:
            self._sem.release()
            with self._lock:
                self._clients.discard(client)
            for sock in (client, upstream):
                if sock is not None:
                    with contextlib.suppress(OSError):
                        sock.close()



def _run_downloader(cmd: list[str]):
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              timeout=_TIMEOUT_S, check=False, **no_window_kwargs())
    except subprocess.TimeoutExpired:
        raise FetchError(
            "Saving from that link took too long and was stopped.") from None
    except OSError as exc:
        raise FetchError(f"Could not run the downloader: {exc}") from exc

def fetch_url(url: str, out_dir: Path, *, mode: str = "video",
              max_height: int = 720) -> dict:
    """Fetch one item into out_dir. Returns {path, filename, mime_type}."""
    mode, height = validate_fetch(mode, max_height)
    binary = shutil.which(_BINARY)
    if not binary:
        raise FetchError(capabilities()["note"])
    url = validate_fetch_url(url)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    template = str(out_dir / "fetched.%(ext)s")
    if mode == "audio":
        fmt = "bestaudio[ext=m4a]/bestaudio[ext=mp3]/bestaudio"
    else:
        fmt = (f"best[height<={height}][ext=mp4]/best[height<={height}]"
               f"/best[ext=mp4]/best")
    # Q3: --ignore-config so a user config cannot override the
    # proxy/flags below; all http(s) traffic goes through the
    # pinning proxy (see _PinnedProxy).
    with _PinnedProxy() as proxy:
        cmd = [binary, "--ignore-config", "--no-playlist",
               "--no-warnings", "--no-progress",
               "--socket-timeout", "30",
               "--proxy", proxy.url,
               "--max-filesize", str(_MAX_BYTES), "-f", fmt,
               "-o", template, "--", url]
        proc = _run_downloader(cmd)
    files = [p for p in sorted(out_dir.glob("fetched.*")) if p.is_file()]
    if proc.returncode != 0 or not files:
        for produced in files:
            produced.unlink(missing_ok=True)
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()
        detail = tail[-1][:300] if tail else "no file was produced"
        raise FetchError(f"Could not save from that link: {detail}")
    # P51B99-A: the largest produced file used to win outright, so
    # a bigger sidecar (fetched.mp4.part / fetched.en.vtt / an
    # unsupported .mkv) vetoed the valid media beside it, and an
    # audio-only fetch that landed as .webm/.mp4 was saved labelled
    # as video. Pick the largest file Sangam keeps for the chosen
    # mode; sidecars are refused and deleted, never saved.
    keep_exts = ("mp4", "webm") if mode == "video" \
        else ("m4a", "mp3", "ogg", "wav")
    candidates = [
        p for p in files
        if p.suffix.lstrip(".").lower() in keep_exts
        and 0 < p.stat().st_size <= _MAX_BYTES]
    if not candidates:
        largest = max(files, key=lambda p: p.stat().st_size)
        ext = largest.suffix.lstrip(".").lower()
        for produced in files:
            produced.unlink(missing_ok=True)
        raise FetchError(
            f"That link produced a .{ext or '?'} file, which Sangam "
            "does not keep. Try the audio-only choice instead.")
    path = max(candidates, key=lambda p: p.stat().st_size)
    for produced in files:
        if produced != path:
            produced.unlink(missing_ok=True)
    ext = path.suffix.lstrip(".").lower()
    return {"path": str(path), "filename": f"saved-from-link.{ext}",
            "mime_type": _EXT_MIME[ext], "mode": mode,
            "bytes": path.stat().st_size}
