"""
mdns.py — mDNS / DNS-SD discovery for LAN mode (stdlib only).

Why stdlib: ``zeroconf`` is not installed in Sangam's venv, and adding a
dependency for one feature is out of scope for this batch. This module
therefore implements the smallest honest subset of mDNS itself:

- Advertisement: a Sangam instance announces
  ``<instance>._sangam._tcp.local.`` (PTR + SRV + TXT + A records) on the
  link-local multicast group 224.0.0.251:5353 with TTL=1, so packets
  never leave the LAN segment.
- Discovery: a listener thread parses PTR/SRV/TXT/A records from other
  hosts and exposes currently visible peers with a last-seen timestamp;
  peers expire after ``PEER_TTL_S``.

Honest scope, stated plainly:
- This is advertisement + peer observation, NOT a full mDNS responder:
  it does not answer queries for other services, does not do conflict
  resolution for duplicate instance names, and does not implement
  DNS-SD browsing of arbitrary service types.
- If UDP port 5353 cannot be bound (already in use, restricted), the
  module degrades to advertisement-only: announcements are still sent
  (from an ephemeral source port) but no peers can be observed, and
  :func:`mdns_status` says so explicitly instead of pretending discovery
  works. QR re-scan remains the fallback discovery path.
- Everything is OFF unless the caller passes ``enabled=True`` (the
  devices route passes the LAN_ENABLED settings flag). Nothing here
  binds, sends, or listens on its own at import time.
"""
from __future__ import annotations

import socket
import struct
import threading
import time
from dataclasses import dataclass, field

MDNS_GROUP = "224.0.0.251"
MDNS_PORT = 5353
SERVICE_TYPE = "_sangam._tcp.local."
MDNS_HOSTNAME = "sangam.local"  # P7-2b rediscovery name
PEER_TTL_S = 120.0
ANNOUNCE_INTERVAL_S = 20.0

_TYPE_PTR = 12
_TYPE_TXT = 16
_TYPE_A = 1
_TYPE_SRV = 33
_CLASS_IN = 1


def instance_name(hostname: str | None = None) -> str:
    """DNS-SD instance name: 'Sangam-<hostname>' with unsafe chars stripped."""
    host = (hostname or socket.gethostname() or "host").strip()
    safe = "".join(c if (c.isalnum() or c in "-_") else "-" for c in host) or "host"
    return f"Sangam-{safe}"


def local_advertisement(port: int, ips: list[str] | None = None,
                        hostname: str | None = None) -> dict:
    """The advertisement this instance would publish (pure function, no I/O)."""
    return {
        "service_type": SERVICE_TYPE,
        "instance": instance_name(hostname),
        "port": int(port),
        "ips": list(ips or []),
        "txt": {"version": "1", "path": "/pair"},
        "hostname": MDNS_HOSTNAME,
    }


# ---------------------------------------------------------------------------
# Minimal DNS packet building / parsing (enough for our own records)
# ---------------------------------------------------------------------------

def _encode_name(name: str) -> bytes:
    out = b""
    for label in name.rstrip(".").split("."):
        raw = label.encode("utf-8")
        out += bytes([len(raw)]) + raw
    return out + b"\x00"


def _decode_name(data: bytes, offset: int) -> tuple[str, int]:
    """Decode a DNS name, raising ValueError on any malformed shape.

    FIX25-BE: a compression pointer to itself (or a pointer cycle)
    spun this loop forever at 100% CPU in the listener thread — one
    crafted LAN packet permanently killed peer discovery and burned
    a core. Pointers must land inside the packet, may not repeat an
    offset, and are capped; labels obey the 63-byte DNS limit and
    the whole name the 255-byte limit. Callers already treat
    ValueError as "malformed packet, ignore it".
    """
    labels: list[str] = []
    jumped = False
    end = offset
    seen_pointers: set[int] = set()
    total = 0
    while True:
        if offset >= len(data):
            raise ValueError("dns name runs past packet end")
        length = data[offset]
        if length == 0:
            offset += 1
            if not jumped:
                end = offset
            break
        if length & 0xC0 == 0xC0:  # compression pointer
            if offset + 1 >= len(data):
                raise ValueError("truncated compression pointer")
            pointer = ((length & 0x3F) << 8) | data[offset + 1]
            if pointer >= len(data) or pointer in seen_pointers \
                    or len(seen_pointers) >= 16:
                raise ValueError("bad compression pointer")
            seen_pointers.add(pointer)
            if not jumped:
                end = offset + 2
            jumped = True
            offset = pointer
            continue
        if length > 63:  # reserved label types / oversize label
            raise ValueError("bad dns label length")
        offset += 1
        if offset + length > len(data):
            raise ValueError("dns label runs past packet end")
        total += length + 1
        if total > 255:
            raise ValueError("dns name too long")
        labels.append(data[offset:offset + length].decode("utf-8", errors="replace"))
        offset += length
    return ".".join(labels), end


def _record(name: str, rtype: int, ttl: int, rdata: bytes) -> bytes:
    return (_encode_name(name) + struct.pack(">HHIH", rtype, _CLASS_IN, ttl, len(rdata))
            + rdata)


def build_announcement(instance: str, port: int, ips: list[str],
                       txt: dict[str, str] | None = None) -> bytes:
    """One mDNS response packet: PTR + SRV + TXT + A records."""
    service_instance = f"{instance}.{SERVICE_TYPE}"
    txt = txt or {"version": "1", "path": "/pair"}
    txt_data = b"".join(
        bytes([len(f"{k}={v}".encode())]) + f"{k}={v}".encode()
        for k, v in sorted(txt.items()))
    target = f"{instance}.local."
    answers = [
        _record(SERVICE_TYPE, _TYPE_PTR, 120, _encode_name(service_instance)),
        _record(service_instance, _TYPE_SRV, 120,
                struct.pack(">HHH", 0, 0, port) + _encode_name(target)),
        _record(service_instance, _TYPE_TXT, 120, txt_data),
    ]
    for ip in ips:
        try:
            answers.append(_record(target, _TYPE_A, 120, socket.inet_aton(ip)))
            # P7-2b: sangam.local A records in the announcement itself,
            # so OS resolvers cache the rediscovery name.
            answers.append(_record(MDNS_HOSTNAME + ".", _TYPE_A, 120, socket.inet_aton(ip)))
        except OSError:
            continue
    header = struct.pack(">HHHHHH", 0, 0x8400, 0, len(answers), 0, 0)
    return header + b"".join(answers)


def build_sangam_local_response(query: bytes, ips: list[str]) -> bytes | None:
    """Answer an mDNS A query for sangam.local (P7-2b rediscovery: a
    paired phone whose laptop IP changed re-points by name). Returns
    None for anything else — this is not a general responder."""
    try:
        if len(query) < 12 or not ips:
            return None
        qid, flags, qd, _an, _ns, _ar = struct.unpack(">HHHHHH", query[:12])
        if flags & 0x8000 or qd < 1:  # response, or no question
            return None
        name, offset = _decode_name(query, 12)
        if name.rstrip(".").lower() != MDNS_HOSTNAME:
            return None
        if offset + 4 > len(query):
            return None
        qtype, _qclass = struct.unpack(">HH", query[offset:offset + 4])
        if qtype not in (_TYPE_A, 255):  # A or ANY
            return None
        answers = []
        for ip in ips:
            try:
                answers.append(_record(MDNS_HOSTNAME + ".", _TYPE_A, 120,
                                       socket.inet_aton(ip)))
            except OSError:
                continue
        if not answers:
            return None
        question = query[12:offset + 4]
        header = struct.pack(">HHHHHH", qid, 0x8400, 1, len(answers), 0, 0)
        return header + question + b"".join(answers)
    except (struct.error, IndexError, ValueError):
        return None


def parse_mdns_packet(data: bytes) -> list[dict]:
    """Parse an mDNS packet's answer records into peer observations.

    Returns a list of peer dicts ``{instance, port, ips, txt, last_seen}``
    merged per service instance found in the packet. Malformed packets
    yield [] instead of raising — mDNS traffic is untrusted input.
    """
    peers: dict[str, dict] = {}
    try:
        if len(data) < 12:
            return []
        _id, _flags, qd, an, _ns, _ar = struct.unpack(">HHHHHH", data[:12])
        offset = 12
        for _ in range(qd):  # skip questions
            _name, offset = _decode_name(data, offset)
            offset += 4
        for _ in range(an):
            name, offset = _decode_name(data, offset)
            if offset + 10 > len(data):
                break
            rtype, _cls, _ttl, rdlen = struct.unpack(">HHIH", data[offset:offset + 10])
            offset += 10
            rdata_start = offset
            rdata = data[offset:offset + rdlen]
            offset += rdlen

            def _peer(inst: str) -> dict | None:
                # FIX25-BE: untrusted packet — bound peer count and
                # instance-name size so one packet cannot mint an
                # unbounded registry entry set.
                if not inst or len(inst) > 128:
                    return None
                found = peers.get(inst)
                if found is None and len(peers) < 256:
                    found = peers[inst] = {"instance": inst, "port": None,
                                           "ips": [], "txt": {}}
                return found

            if rtype == _TYPE_PTR:
                # Decode in the full packet: a compressed suffix
                # pointer refers to packet offsets, not rdata ones
                # (decoding rdata alone mangled such targets).
                target, _ = _decode_name(data, rdata_start)
                inst = target.removesuffix("." + SERVICE_TYPE).removesuffix("." + SERVICE_TYPE.rstrip("."))
                _peer(inst)
            elif rtype == _TYPE_SRV:
                if len(rdata) >= 6:
                    port = struct.unpack(">H", rdata[4:6])[0]
                    inst = name.removesuffix("." + SERVICE_TYPE).removesuffix("." + SERVICE_TYPE.rstrip("."))
                    peer = _peer(inst)
                    if peer is not None:
                        peer["port"] = port
            elif rtype == _TYPE_TXT:
                inst = name.removesuffix("." + SERVICE_TYPE).removesuffix("." + SERVICE_TYPE.rstrip("."))
                peer = _peer(inst)
                if peer is None:
                    continue
                i = 0
                while i < len(rdata) and len(peer["txt"]) < 16:
                    ln = rdata[i]
                    i += 1
                    chunk = rdata[i:i + ln].decode("utf-8", errors="replace")
                    i += ln
                    if "=" in chunk:
                        key, value = chunk.split("=", 1)
                        if key and len(key) <= 64:
                            peer["txt"][key] = value[:255]
            elif rtype == _TYPE_A:
                # A records are keyed by target host, not instance.
                # FIX25-BE: direct dict lookup — scanning every peer
                # per A record was quadratic on a crafted packet.
                host = name.removesuffix(".local").removesuffix(".local.")
                peer = peers.get(host)
                if peer is None or len(peer["ips"]) >= 8:
                    continue
                try:
                    ip = socket.inet_ntoa(rdata[:4])
                except OSError:
                    continue
                if ip not in peer["ips"]:
                    peer["ips"].append(ip)
    except (struct.error, IndexError, ValueError):
        return []
    now = time.time()
    for peer in peers.values():
        peer["last_seen"] = now
    return list(peers.values())


@dataclass
class _Peer:
    instance: str
    port: int | None = None
    ips: list[str] = field(default_factory=list)
    txt: dict = field(default_factory=dict)
    last_seen: float = 0.0


class MdnsAdvertiser:
    """Advertise this instance and (when possible) observe peers.

    Thread-safe; start/stop are idempotent. Never starts unless
    ``enabled`` is True — callers wire this to LAN_ENABLED.
    """

    def __init__(self, port: int, ips: list[str] | None = None,
                 hostname: str | None = None):
        self.port = int(port)
        self.ips = list(ips or [])
        self.instance = instance_name(hostname)
        self._peers: dict[str, _Peer] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._listener: threading.Thread | None = None
        self.running = False
        self.listener_ok = False
        self.note = ""

    # -- lifecycle ------------------------------------------------------
    def start(self, enabled: bool) -> bool:
        """Start advertising iff enabled. Returns True iff advertising."""
        if not enabled:
            self.note = "mDNS off: LAN mode is not enabled"
            return False
        if self.running:
            return True
        self._stop.clear()
        self._thread = threading.Thread(target=self._announce_loop, daemon=True)
        self._thread.start()
        self._listener = threading.Thread(target=self._listen_loop, daemon=True)
        self._listener.start()
        self.running = True
        self.note = ("advertising + listening" if self.listener_ok else
                     "advertising only (port 5353 unavailable for listening; "
                     "QR re-scan remains the discovery fallback)")
        return True

    def stop(self) -> None:
        self._stop.set()
        self.running = False
        self.listener_ok = False

    # -- loops ----------------------------------------------------------
    def _announce_loop(self) -> None:
        packet = build_announcement(self.instance, self.port, self.ips)
        self._send(packet)  # announce immediately, then every interval
        while not self._stop.wait(ANNOUNCE_INTERVAL_S):
            self._send(packet)
        # One final goodbye is not sent: peers expire via PEER_TTL_S.

    def _send(self, packet: bytes) -> None:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)  # LAN only
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
                sock.sendto(packet, (MDNS_GROUP, MDNS_PORT))
        except OSError:
            pass  # best-effort: a failed announcement is not an app error

    def _listen_loop(self) -> None:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", MDNS_PORT))
            mreq = struct.pack("4sL", socket.inet_aton(MDNS_GROUP), socket.INADDR_ANY)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
            sock.settimeout(1.0)
        except OSError:
            self.listener_ok = False
            self.note = ("advertising only (port 5353 unavailable for listening; "
                         "QR re-scan remains the discovery fallback)")
            return
        self.listener_ok = True
        self.note = "advertising + listening"
        try:
            while not self._stop.is_set():
                try:
                    data, _addr = sock.recvfrom(65535)
                except socket.timeout:
                    continue
                except OSError:
                    break
                # P7-2b: answer sangam.local A queries (rediscovery).
                response = build_sangam_local_response(data, self.ips)
                if response is not None:
                    try:
                        sock.sendto(response, (MDNS_GROUP, MDNS_PORT))
                    except OSError:
                        pass
                    continue
                for obs in parse_mdns_packet(data):
                    if obs["instance"] == self.instance:
                        continue  # ignore our own announcements
                    with self._lock:
                        # FIX25-BE: expired peers were filtered on
                        # read but never deleted, and new instances
                        # were uncapped — a busy/hostile LAN grew
                        # this registry (and each peer's IP list)
                        # forever. Prune expired, cap at 256 peers
                        # (oldest-seen evicted), cap IPs per peer.
                        now = obs["last_seen"]
                        for stale in [k for k, p in self._peers.items()
                                      if now - p.last_seen > PEER_TTL_S]:
                            del self._peers[stale]
                        peer = self._peers.get(obs["instance"])
                        if peer is None:
                            while len(self._peers) >= 256:
                                oldest = min(self._peers.values(),
                                             key=lambda p: p.last_seen)
                                del self._peers[oldest.instance]
                            peer = _Peer(instance=obs["instance"])
                            self._peers[obs["instance"]] = peer
                        peer.port = obs["port"] or peer.port
                        peer.txt = obs["txt"] or peer.txt
                        for ip in obs["ips"]:
                            if ip not in peer.ips and len(peer.ips) < 8:
                                peer.ips.append(ip)
                        peer.last_seen = obs["last_seen"]
        finally:
            sock.close()

    # -- observation ------------------------------------------------------
    def visible_peers(self) -> list[dict]:
        """Peers seen within PEER_TTL_S (own instance excluded)."""
        now = time.time()
        with self._lock:
            for stale in [k for k, p in self._peers.items()
                          if now - p.last_seen > PEER_TTL_S]:
                del self._peers[stale]
            peers = list(self._peers.values())
        return [{
            "instance": p.instance,
            "service_type": SERVICE_TYPE,
            "port": p.port,
            "ips": list(p.ips),
            "txt": dict(p.txt),
            "last_seen": p.last_seen,
        } for p in peers]

    def status(self) -> dict:
        return {
            "running": self.running,
            "service_type": SERVICE_TYPE,
            "advertisement": local_advertisement(self.port, self.ips) if self.running else None,
            "peers": self.visible_peers(),
            "listener_ok": self.listener_ok,
            "note": self.note or "mDNS not started",
        }


# -- process-wide singleton (the devices route uses this) -------------------

_ADVERTISER: MdnsAdvertiser | None = None
_ADVERTISER_LOCK = threading.Lock()


def start_mdns(port: int, enabled: bool, ips: list[str] | None = None) -> MdnsAdvertiser | None:
    """Start (or reuse) the singleton advertiser. Returns None when disabled."""
    global _ADVERTISER
    with _ADVERTISER_LOCK:
        if not enabled:
            if _ADVERTISER is not None:
                _ADVERTISER.stop()
            return None
        if _ADVERTISER is None or _ADVERTISER.port != int(port):
            if _ADVERTISER is not None:
                _ADVERTISER.stop()
            _ADVERTISER = MdnsAdvertiser(int(port), ips=ips)
        _ADVERTISER.start(enabled=True)
        return _ADVERTISER


def mdns_status() -> dict:
    if _ADVERTISER is None:
        return {
            "running": False,
            "service_type": SERVICE_TYPE,
            "advertisement": None,
            "peers": [],
            "listener_ok": False,
            "note": "mDNS off: LAN mode is not enabled (or discovery was never started)",
        }
    return _ADVERTISER.status()


def stop_mdns() -> None:
    """Stop the singleton advertiser (LAN toggled off). Idempotent."""
    global _ADVERTISER
    with _ADVERTISER_LOCK:
        if _ADVERTISER is not None:
            _ADVERTISER.stop()
