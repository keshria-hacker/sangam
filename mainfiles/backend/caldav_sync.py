"""caldav_sync.py — P8-GAP-2 CalDAV two-way sync (RFC 4791 shape, ideas only).

The owner supplies a calendar *collection* URL + username/password
(password Fernet-encrypted, never returned/logged). Sync is manual:
REPORT calendar-query pulls remote objects (href+ETag+ICS), local
events push with PUT (If-None-Match / If-Match), locally deleted
linked events DELETE remotely. An ETag mismatch is a reported
conflict — the remote copy is never silently overwritten, and a
locally-changed event is never silently overwritten by a pull.
SSRF guard: public hosts only (ingest_url.validate_url), https only
except loopback http for a local test server the owner runs. Server-
supplied hrefs are pinned to the collection origin (P9-BACKEND): a
REPORT reply naming another host must not receive the owner's Basic
credentials, event ICS (PUT), or a DELETE.
"""
from __future__ import annotations

import hashlib
import uuid
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from urllib.parse import urljoin, urlparse

from sqlalchemy import select

from .calendar_events import (CalendarError, CalendarEvent, export_ics,
                              normalise_event_payload, parse_ics)

# P40-PERF: tables live in the light caldav_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .caldav_models import (  # noqa: F401,E402
    CalDavAccount,
    CalDavLink,
)

NS = {"d": "DAV:", "c": "urn:ietf:params:xml:ns:caldav"}
MAX_REPORT_BYTES = 5_000_000  # same bound as iCal feeds (P9-STRESS)
MAX_REPORT_OBJECTS = 2000
REPORT_BODY = ('<?xml version="1.0" encoding="utf-8"?>'
               '<c:calendar-query xmlns:d="DAV:" '
               'xmlns:c="urn:ietf:params:xml:ns:caldav">'
               '<d:prop><d:getetag/><c:calendar-data/></d:prop>'
               '<c:filter><c:comp-filter name="VCALENDAR">'
               '<c:comp-filter name="VEVENT"/></c:comp-filter></c:filter>'
               '</c:calendar-query>')


class CalDavError(ValueError):
    """Authored plain sentence, safe to show the person as-is."""
    pass


_STATUS_WORDS = {
    401: ("The calendar server did not accept the username "
          "or password. Check them and try syncing again."),
    403: ("The calendar server refused access to this "
          "calendar. Check that this account is allowed to "
          "use it, then try syncing again."),
    404: ("That calendar could not be found on the server. "
          "Check the calendar address and try syncing again."),
    410: ("That calendar could not be found on the server. "
          "Check the calendar address and try syncing again."),
    429: ("The calendar server asked Sangam to wait before "
          "syncing again. Try again in a little while."),
}


def _plain_status(status: int) -> str:
    """P51B113-A: a server refusal in plain words, with the next
    step — never the raw status code or method name."""
    if status in _STATUS_WORDS:
        words = _STATUS_WORDS[status]
    elif 300 <= status < 400:
        words = ("The calendar server sent Sangam to a different "
                 "address, so syncing stopped for safety. Check "
                 "the calendar address and try again.")
    elif status >= 500:
        words = ("The calendar server had a problem, so syncing "
                 "did not finish. Try again later.")
    else:
        words = ("The calendar server would not complete the "
                 "sync. Check the calendar address, username "
                 "and password, then try again.")
    return words + " Your saved events were kept."

def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def validate_collection_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        raise CalDavError(
            "Paste the calendar address first — it usually starts "
            "with https:// — then choose Connect again.")
    try:
        parsed = urlparse(url)
        hostname = parsed.hostname
        has_login = bool(parsed.username or parsed.password)
    except ValueError:
        # P51B113-A: a malformed address used to escape as a bare
        # ValueError (a 500 at the route), not a plain refusal.
        raise CalDavError(
            "That calendar address could not be read. Paste the "
            "full address your calendar service gave you, then "
            "choose Connect again.") from None
    if has_login:
        raise CalDavError(
            "Keep the username and password out of the calendar "
            "address — type them in their own boxes instead, "
            "then choose Connect again.")
    if parsed.scheme == "http" and hostname in ("localhost", "127.0.0.1", "::1"):
        return url if url.endswith("/") else url + "/"
    if parsed.scheme != "https" or not hostname:
        raise CalDavError(
            "Paste a calendar address that starts with https://. "
            "A plain http:// address only works for a calendar "
            "server running on this same computer.")
    from .ingest_url import IngestUrlError, validate_url  # noqa: PLC0415
    try:
        validate_url(url)
    except IngestUrlError:
        # The guard's own wording speaks of ingestion; never
        # echo it (or the typed address) to the person.
        raise CalDavError(
            "That calendar address cannot be used safely from "
            "Sangam. Check the address, or use the public "
            "https:// address your calendar service gave you.") from None
    return url if url.endswith("/") else url + "/"


def account_out(a: CalDavAccount) -> dict:
    return {"id": a.id, "name": a.name, "collection_url": a.collection_url,
            "username": a.username, "enabled": bool(a.enabled),
            # FIX49-D: light list rows carry password_set from SQL.
            "password_set": bool(getattr(a, "password_set", None)
                                 if getattr(a, "password_set", None)
                                 is not None else a.password_encrypted),
            "last_synced_at": a.last_synced_at.isoformat() + "Z" if a.last_synced_at else None,
            "last_error": a.last_error}


def _ics_hash(text: str) -> str:
    # DTSTAMP changes every export; exclude it from change detection.
    stable = "\n".join(l for l in text.splitlines()
                       if not l.startswith("DTSTAMP"))
    return hashlib.sha256(stable.encode()).hexdigest()


def _same_origin(url: str, base_url: str) -> bool:
    """True only for the same scheme/host/port (default ports normalise,
    https == :443) and no embedded credentials on either side.
    P9-STRESS + P9-BACKEND unified at merge; argument order symmetric."""
    try:
        a, b = urlparse(url), urlparse(base_url)
        a_port = a.port or (443 if a.scheme == "https" else 80)
        b_port = b.port or (443 if b.scheme == "https" else 80)
    except ValueError:
        return False
    return (a.scheme == b.scheme
            and (a.hostname or "").lower() == (b.hostname or "").lower()
            and a_port == b_port
            and not a.username and not a.password
            and not b.username and not b.password)


def parse_report(xml_text: str, base_url: str) -> list[dict]:
    """[{href (absolute), etag, ics}] from a multistatus REPORT reply.

    P9-STRESS: bounded size/count, and hrefs must stay on the
    collection's origin — a server (or MITM/proxy) returning an
    absolute href to another host must never receive the account's
    credentials on the follow-up PUT/DELETE. Cross-origin objects
    are returned flagged so the caller reports them honestly.
    """
    if len(xml_text.encode("utf-8", "ignore")) > MAX_REPORT_BYTES:
        raise CalDavError("The calendar server sent more than "
                          "Sangam can read at once, so nothing was "
                          "synced. Try a smaller calendar, or sync "
                          "again later.")
    # FIX7-SEC: a CalDAV reply never needs ENTITY declarations.
    if "<!ENTITY" in xml_text.upper():
        raise CalDavError(
            "The calendar server sent a reply Sangam cannot "
            "safely read, so nothing was synced. Try syncing "
            "again later.")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        raise CalDavError(
            "The calendar server sent a reply Sangam could not "
            "read, so nothing was synced. Try syncing again "
            "later.") from None
    out = []
    for resp in root.iter(f"{{{NS['d']}}}response"):
        href = resp.findtext(f"{{{NS['d']}}}href") or ""
        etag = resp.findtext(f".//{{{NS['d']}}}getetag") or ""
        data = resp.findtext(f".//{{{NS['c']}}}calendar-data") or ""
        if href and data.strip():
            absolute = urljoin(base_url, href.strip())
            out.append({"href": absolute, "etag": etag.strip(),
                        "ics": data,
                        "cross_origin": not _same_origin(absolute, base_url)})
            if len(out) > MAX_REPORT_OBJECTS:
                raise CalDavError(
                    "The calendar server sent too many events at "
                    "once, so nothing was synced. Try a smaller "
                    "calendar, or sync again later.")
    return out


async def sync_account(db, account: CalDavAccount, *, transport=None) -> dict:
    """One manual two-way sync. Caller commits. Never raises for
    remote failures — recorded on the account and returned."""
    result = {"pulled": 0, "pushed": 0, "deleted_remote": 0,
              "deleted_local": 0, "conflicts": [], "errors": []}
    try:
        auth = (account.username, account.password())
    except Exception:  # noqa: BLE001 — recorded, not raised
        # P51B113-A: an unreadable saved password used to raise
        # out of sync (a raw 500); say it plainly instead.
        message = ("The saved password for this calendar could "
                   "not be read. Remove this calendar connection "
                   "and add it again with its username and "
                   "password. Your saved events were kept.")
        account.last_error = message
        result.update({"ok": False, "error": message})
        await db.flush()
        return result

    class _Client:
        """P15-STRESS: every request re-validates + pins the server
        address at use time (it was only checked when saved; DNS may
        have moved since). The injected transport is the test seam
        and bypasses pinning."""

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def request(self, method, url, **kw):
            if transport is not None:
                from .http_client import async_client  # noqa: PLC0415

                async with async_client(
                        timeout=30.0, auth=auth, follow_redirects=False,
                        transport=transport) as client:
                    return await client.request(method, url, **kw)
            from .ingest_url import pinned_request, resolve_configured_url_async  # noqa: PLC0415

            return await pinned_request(
                await resolve_configured_url_async(url), method, auth=auth,
                timeout=30.0, max_bytes=MAX_REPORT_BYTES + 1, **kw)

        async def put(self, url, **kw):
            return await self.request("PUT", url, **kw)

    try:
        async with _Client() as client:
            resp = await client.request(
                "REPORT", account.collection_url, content=REPORT_BODY,
                headers={"Depth": "1", "Content-Type": "application/xml"})
            if resp.status_code not in (200, 207):
                raise CalDavError(_plain_status(resp.status_code))
            remote = parse_report(resp.text, account.collection_url)
            usable = []
            cross_origin_hrefs = set()
            for obj in remote:
                if obj.get("cross_origin"):
                    cross_origin_hrefs.add(obj["href"])
                    result["errors"].append(
                        "One event was skipped because it pointed "
                        "to a different server, so your username "
                        "and password were not sent there.")
                else:
                    usable.append(obj)
            remote = usable
            links = {l.href: l for l in (await db.execute(select(CalDavLink).where(
                CalDavLink.account_id == account.id))).scalars().all()}
            # FIX11-PERF: preload every linked event in one read.
            # Pull, remote-delete and tombstone passes each did a
            # db.get per link (3 x N queries per sync), and push
            # scanned all links per event (O(events x links)).
            _linked_ids = [l.event_id for l in links.values()
                           if l.event_id]
            events_by_id: dict[str, CalendarEvent] = {}
            for _start in range(0, len(_linked_ids), 500):
                for _ev in (await db.execute(
                        select(CalendarEvent).where(
                            CalendarEvent.id.in_(
                                _linked_ids[_start:_start + 500]),
                        ))).scalars().all():
                    events_by_id[_ev.id] = _ev
            remote_hrefs = set(cross_origin_hrefs)
            # ---- pull ----
            for obj in remote:
                remote_hrefs.add(obj["href"])
                link = links.get(obj["href"])
                try:
                    parsed = parse_ics(obj["ics"])
                except Exception:  # noqa: BLE001 — one bad object
                    result["errors"].append(
                        "One event from the server could not be "
                        "read, so it was skipped.")
                    continue
                if not parsed["events"]:
                    result["errors"].append(
                        "One item from the server held no readable "
                        "event, so it was skipped.")
                    continue
                payload = parsed["events"][0]
                try:
                    normalise_event_payload(
                        {k: v for k, v in payload.items()
                         if k != "external_uid"})
                except Exception as exc:  # noqa: BLE001 — one bad object
                    # CalendarError sentences are authored plain
                    # (P51B112-F); anything else stays unshown.
                    reason = (str(exc) if isinstance(exc, CalendarError)
                              else "it could not be used as saved.")
                    result["errors"].append(
                        "One event from the server was skipped: "
                        + reason)
                    continue
                if link is not None and link.etag == obj["etag"]:
                    continue  # unchanged remotely
                if link is not None and link.event_id:
                    ev = events_by_id.get(link.event_id)
                    if ev is not None and _ics_hash(export_ics([ev])) != link.local_hash:
                        result["conflicts"].append(
                            {"href": obj["href"], "title": ev.title,
                             "reason": "changed both here and on the server"})
                        continue
                    if ev is not None:
                        values = normalise_event_payload(
                            {k: v for k, v in payload.items()
                             if k != "external_uid"})
                        for k, v in values.items():
                            setattr(ev, k, v)
                        link.etag = obj["etag"]
                        link.local_hash = _ics_hash(export_ics([ev]))
                        result["pulled"] += 1
                        continue
                # New remote object -> new local event.
                values = normalise_event_payload(
                    {k: v for k, v in payload.items() if k != "external_uid"})
                ev = CalendarEvent(user_id=account.user_id, source="caldav",
                                   external_uid=payload.get("external_uid"),
                                   **values)
                db.add(ev)
                await db.flush()
                if link is None:
                    link = CalDavLink(account_id=account.id,
                                      user_id=account.user_id, href=obj["href"])
                    db.add(link)
                    links[obj["href"]] = link
                link.event_id, link.etag = ev.id, obj["etag"]
                link.local_hash = _ics_hash(export_ics([ev]))
                events_by_id[ev.id] = ev
                result["pulled"] += 1
            # Remote deletions: linked, gone remotely, unchanged locally.
            # P9-STRESS: an empty REPORT while links exist is far more
            # likely a server/proxy glitch than "delete everything";
            # keep local events and say so instead of mass-deleting.
            if not remote and any(l.event_id for l in links.values()):
                result["errors"].append(
                    "The calendar server returned no events, but "
                    "this calendar has synced events before, so "
                    "your saved copies were kept and nothing was "
                    "deleted this time.")
                remote_hrefs = set(links)  # nothing counts as deleted
            for href, link in list(links.items()):
                if href in remote_hrefs or not link.event_id:
                    continue
                ev = events_by_id.get(link.event_id)
                if ev is not None and _ics_hash(export_ics([ev])) != link.local_hash:
                    result["conflicts"].append(
                        {"href": href, "title": ev.title,
                         "reason": "deleted on the server but changed here"})
                    continue
                if ev is not None:
                    await db.delete(ev)
                    events_by_id.pop(ev.id, None)
                    result["deleted_local"] += 1
                await db.delete(link)
                del links[href]
            await db.flush()
            # ---- push ----
            linked_event_ids = {l.event_id for l in links.values() if l.event_id}
            events = (await db.execute(select(CalendarEvent).where(
                CalendarEvent.user_id == account.user_id))).scalars().all()
            link_by_event = {l.event_id: l for l in links.values()
                             if l.event_id}
            for ev in events:
                if ev.source == "subscription":
                    continue  # read-only feeds never push
                ics = export_ics([ev])
                digest = _ics_hash(ics)
                link = link_by_event.get(ev.id)
                if link is not None and link.local_hash == digest:
                    continue
                if link is None:
                    href = urljoin(account.collection_url,
                                   f"sangam-{ev.id}.ics")
                    headers = {"Content-Type": "text/calendar",
                               "If-None-Match": "*"}
                else:
                    href = link.href
                    headers = {"Content-Type": "text/calendar",
                               "If-Match": link.etag} if link.etag else \
                        {"Content-Type": "text/calendar"}
                if not _same_origin(href, account.collection_url):
                    result["errors"].append(
                        "One event was not sent because its saved "
                        "link points to a different server, so "
                        "your username and password were not sent "
                        "there.")
                    continue
                put = await client.put(href, content=ics, headers=headers)
                if put.status_code == 412:
                    result["conflicts"].append(
                        {"href": href, "title": ev.title,
                         "reason": "server copy changed since last sync"})
                    continue
                if put.status_code not in (200, 201, 204):
                    result["errors"].append(_plain_status(
                        put.status_code))
                    continue
                if link is None:
                    link = CalDavLink(account_id=account.id,
                                      user_id=account.user_id, href=href)
                    db.add(link)
                    links[href] = link
                link.event_id = ev.id
                link_by_event[ev.id] = link
                link.etag = put.headers.get("etag", link.etag or "")
                link.local_hash = digest
                result["pushed"] += 1
            # Tombstones: locally deleted linked events.
            for href, link in list(links.items()):
                if link.event_id and link.event_id in linked_event_ids:
                    # event may have been deleted locally since linking
                    if link.event_id in events_by_id:
                        continue
                elif link.event_id:
                    continue
                if not _same_origin(href, account.collection_url):
                    result["errors"].append(
                        "One removed event could not be removed "
                        "on the server because its saved link "
                        "points to a different server, so your "
                        "username and password were not sent "
                        "there.")
                    continue
                headers = {"If-Match": link.etag} if link.etag else {}
                dele = await client.request("DELETE", href, headers=headers)
                if dele.status_code in (200, 204, 404):
                    await db.delete(link)
                    result["deleted_remote"] += 1
                elif dele.status_code == 412:
                    result["conflicts"].append(
                        {"href": href, "title": "",
                         "reason": "deleted here but changed on the server"})
                else:
                    result["errors"].append(_plain_status(
                        dele.status_code))
        account.last_synced_at = _now()
        account.last_error = None
        result["ok"] = True
    except Exception as exc:  # noqa: BLE001 — recorded, not raised
        # P51B113-A: last_error is shown to the person. Only
        # authored CalDavError sentences pass; a raw exception
        # can carry the address, username or password.
        if isinstance(exc, CalDavError):
            message = str(exc)
        else:
            message = ("That calendar could not be synced just "
                       "now. Check your internet connection and "
                       "the calendar address, then try again. "
                       "Your saved events were kept.")
        account.last_error = message
        result.update({"ok": False, "error": message})
    await db.flush()
    return result
