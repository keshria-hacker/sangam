"""connector_backends.py — P8-CONN-2 live data backends for OAuth connectors.

Shape, honestly: the user registers their OWN OAuth app with each
provider and puts its client id/secret in the env vars named by the
connector definition (OAUTH_<NAME>_CLIENT_ID/SECRET). Without them the
connector shows "Needs client credentials" and authorize answers 422 —
nothing is faked. With them, the existing OAuth framework stores the
token encrypted (ProviderKey hybrid property) and these backends serve
search/read/action against FIXED provider hosts only: no user-supplied
host ever reaches a request, so there is no SSRF surface. No redirects
are followed, bodies are capped, and the access token is sent only as
an Authorization header to that provider's fixed host — never returned
to the client, never logged.

Live legs are unexercised in tests (no real account); transports are
faked at the ``TRANSPORT_FACTORY`` seam against documented API shapes.
"""
from __future__ import annotations

import re
import time
from typing import Any
from urllib.parse import quote

from .http_client import sync_client  # P9-PERF: shared SSL context

MAX_BODY_CHARS = 100_000
MAX_RESULTS = 25
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/#-]{0,199}$")

#: Test seam: callable returning an httpx transport (or None for real).
TRANSPORT_FACTORY = None


class BackendError(Exception):
    """Provider failure; message is safe to surface (no token, no body)."""


def _client():

    transport = TRANSPORT_FACTORY() if TRANSPORT_FACTORY else None
    return sync_client(timeout=15.0, follow_redirects=False, transport=transport)


def _request(method: str, url: str, token: str, **kw: Any) -> Any:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    headers.update(kw.pop("headers", {}))
    try:
        with _client() as client:
            resp = client.request(method, url, headers=headers, **kw)
    except Exception as exc:  # noqa: BLE001 — mapped, token never in message
        raise BackendError(f"Provider request failed ({type(exc).__name__})") from None
    if resp.status_code in (401, 403):
        raise BackendError("Provider rejected the stored token — reconnect the service")
    if resp.status_code == 404:
        raise KeyError(url.rsplit("/", 1)[-1])
    if resp.status_code >= 400:
        raise BackendError(f"Provider answered HTTP {resp.status_code}")
    if len(resp.content) > 2_000_000:
        raise BackendError("Provider response too large")
    return resp


def _json(resp: Any) -> dict:
    try:
        data = resp.json()
    except ValueError:
        raise BackendError("Provider returned non-JSON") from None
    return data if isinstance(data, dict) else {}


def _item(item_id: str, title: str, body: str = "", kind: str = "item",
          archived: bool = False):
    from .connector_service import ConnectorItem

    return ConnectorItem(id=str(item_id)[:200], title=str(title or "(untitled)")[:300],
                         body=str(body or "")[:MAX_BODY_CHARS], kind=kind,
                         archived=archived)


def _check_id(item_id: str) -> str:
    if not _ID_RE.match(item_id or "") or ".." in item_id:
        raise BackendError("Invalid item id")
    return item_id


class _Base:
    name = ""

    def __init__(self, access_token: str):
        self._token = access_token

    def ping(self) -> bool:
        return bool(self._token)

    def perform_action(self, action: str, item_id: str):  # noqa: ARG002 — base stub
        raise ValueError(f"unknown action: {action}")


class GoogleBackend(_Base):
    """Drive search/read (+ Gmail message search) — read-only scopes."""

    name = "google"

    def search(self, query: str) -> list:
        q = query.replace("'", "\\'")[:200]
        drive_q = f"name contains '{q}' or fullText contains '{q}'" if q else "trashed = false"
        data = _json(_request(
            "GET", "https://www.googleapis.com/drive/v3/files", self._token,
            params={"q": drive_q, "pageSize": MAX_RESULTS,
                    "fields": "files(id,name,mimeType,description,modifiedTime)"}))
        items = [_item(f["id"], f.get("name"), f.get("description") or "",
                       kind="file") for f in data.get("files", []) if f.get("id")]
        if q:
            try:
                mail = _json(_request(
                    "GET", "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                    self._token, params={"q": q, "maxResults": 10}))
                for m in mail.get("messages", []):
                    if m.get("id"):
                        items.append(_item(f"mail:{m['id']}", "Gmail message",
                                           kind="message"))
            except BackendError:
                pass  # Drive results still stand; Gmail scope may be absent
        return items[:MAX_RESULTS]

    def read(self, item_id: str):
        if item_id.startswith("mail:"):
            mid = _check_id(item_id[5:])
            data = _json(_request(
                "GET", f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{quote(mid, safe="")}",
                self._token, params={"format": "metadata"}))
            headers = {h.get("name", ""): h.get("value", "")
                       for h in (data.get("payload") or {}).get("headers", [])}
            return _item(item_id, headers.get("Subject") or "Gmail message",
                         data.get("snippet") or "", kind="message")
        fid = _check_id(item_id)
        meta = _json(_request(
            "GET", f"https://www.googleapis.com/drive/v3/files/{quote(fid, safe="")}",
            self._token, params={"fields": "id,name,mimeType,description"}))
        body = meta.get("description") or ""
        if str(meta.get("mimeType", "")).startswith("application/vnd.google-apps"):
            try:
                resp = _request(
                    "GET", f"https://www.googleapis.com/drive/v3/files/{quote(fid, safe="")}/export",
                    self._token, params={"mimeType": "text/plain"})
                body = resp.text[:MAX_BODY_CHARS]
            except BackendError:
                pass
        return _item(fid, meta.get("name"), body, kind="file")


class SlackBackend(_Base):
    name = "slack"

    def search(self, query: str) -> list:
        data = _json(_request(
            "GET", "https://slack.com/api/search.messages", self._token,
            params={"query": query[:200], "count": MAX_RESULTS}))
        if not data.get("ok", True):
            raise BackendError(f"Slack error: {data.get('error', 'unknown')}")
        matches = (data.get("messages") or {}).get("matches", [])
        return [_item((m.get("channel") or {}).get("id") or m.get("ts", ""),
                       f"#{(m.get('channel') or {}).get('name', 'channel')}",
                       m.get("text") or "", kind="message")
                for m in matches if m.get("text") is not None][:MAX_RESULTS]

    def read(self, item_id: str):
        channel = _check_id(item_id)
        data = _json(_request(
            "GET", "https://slack.com/api/conversations.history", self._token,
            params={"channel": channel, "limit": 20}))
        if not data.get("ok", True):
            raise BackendError(f"Slack error: {data.get('error', 'unknown')}")
        lines = [str(m.get("text") or "") for m in reversed(data.get("messages", []))]
        return _item(channel, f"Slack channel {channel}", "\n".join(lines),
                     kind="channel")


class NotionBackend(_Base):
    name = "notion"
    _headers = {"Notion-Version": "2022-06-28", "Content-Type": "application/json"}

    def _title(self, page: dict) -> str:
        for prop in (page.get("properties") or {}).values():
            if isinstance(prop, dict) and prop.get("type") == "title":
                parts = prop.get("title") or []
                text = "".join(p.get("plain_text", "") for p in parts)
                if text:
                    return text
        return "Notion page"

    def search(self, query: str) -> list:
        data = _json(_request(
            "POST", "https://api.notion.com/v1/search", self._token,
            headers=self._headers,
            json={"query": query[:200], "page_size": MAX_RESULTS}))
        return [_item(p["id"], self._title(p), kind="page",
                      archived=bool(p.get("archived")))
                for p in data.get("results", []) if p.get("id")]

    def read(self, item_id: str):
        pid = _check_id(item_id)
        page = _json(_request(
            "GET", f"https://api.notion.com/v1/pages/{quote(pid, safe="")}",
            self._token, headers=self._headers))
        body = ""
        try:
            blocks = _json(_request(
                "GET", f"https://api.notion.com/v1/blocks/{quote(pid, safe="")}/children",
                self._token, headers=self._headers, params={"page_size": 100}))
            lines = []
            for block in blocks.get("results", []):
                kind = block.get("type", "")
                rich = (block.get(kind) or {}).get("rich_text") or []
                text = "".join(r.get("plain_text", "") for r in rich)
                if text:
                    lines.append(text)
            body = "\n".join(lines)
        except BackendError:
            pass
        return _item(pid, self._title(page), body, kind="page",
                     archived=bool(page.get("archived")))

    def perform_action(self, action: str, item_id: str):
        if action not in ("archive", "unarchive"):
            raise ValueError(f"unknown action: {action}")
        pid = _check_id(item_id)
        page = _json(_request(
            "PATCH", f"https://api.notion.com/v1/pages/{quote(pid, safe="")}",
            self._token, headers=self._headers,
            json={"archived": action == "archive"}))
        return _item(pid, self._title(page), kind="page",
                     archived=bool(page.get("archived")))


class MicrosoftBackend(_Base):
    """Microsoft 365 via Graph: OneDrive/SharePoint files + mail search."""

    name = "microsoft"

    def search(self, query: str) -> list:
        q = quote(query.replace("'", "''")[:200], safe="")  # FIX21-SEC: "/" stays encoded in the path
        items = []
        data = _json(_request(
            "GET", f"https://graph.microsoft.com/v1.0/me/drive/root/search(q='{q}')",
            self._token, params={"$top": MAX_RESULTS}))
        items += [_item(f"drive:{f['id']}", f.get("name"),
                        f.get("description") or "", kind="file")
                  for f in data.get("value", []) if f.get("id")]
        try:
            mail = _json(_request(
                "GET", "https://graph.microsoft.com/v1.0/me/messages",
                self._token, params={"$search": f'"{query[:200]}"', "$top": 10}))
            items += [_item(f"mail:{m['id']}", m.get("subject") or "Message",
                            m.get("bodyPreview") or "", kind="message")
                      for m in mail.get("value", []) if m.get("id")]
        except BackendError:
            pass
        return items[:MAX_RESULTS]

    def read(self, item_id: str):
        if item_id.startswith("mail:"):
            mid = _check_id(item_id[5:])
            data = _json(_request(
                "GET", f"https://graph.microsoft.com/v1.0/me/messages/{quote(mid, safe="")}",
                self._token))
            body = ((data.get("body") or {}).get("content") or "")[:MAX_BODY_CHARS]
            return _item(item_id, data.get("subject") or "Message", body,
                         kind="message")
        fid = _check_id(item_id.removeprefix("drive:"))
        data = _json(_request(
            "GET", f"https://graph.microsoft.com/v1.0/me/drive/items/{quote(fid, safe="")}",
            self._token))
        return _item(item_id, data.get("name"), data.get("description") or "",
                     kind="file")


class GitHubBackend(_Base):
    name = "github"

    def search(self, query: str) -> list:
        data = _json(_request(
            "GET", "https://api.github.com/search/issues", self._token,
            params={"q": query[:200], "per_page": MAX_RESULTS},
            headers={"Accept": "application/vnd.github+json"}))
        items = []
        for issue in data.get("items", []):
            repo = str(issue.get("repository_url", "")).rsplit("/repos/", 1)[-1]
            items.append(_item(f"{repo}#{issue.get('number')}",
                               issue.get("title"), issue.get("body") or "",
                               kind="issue",
                               archived=issue.get("state") == "closed"))
        return items

    def _parse_issue(self, item_id: str) -> tuple[str, str, str]:
        m = re.fullmatch(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)#(\d+)", item_id or "")
        # FIX21-SEC: "../..#1" matched the shape above and the
        # fixed-host URL normalised out of /repos/ (PATCH with the
        # stored token to another GitHub path). Dot segments are
        # never a real owner/repo.
        if m and (m.group(1) in (".", "..") or m.group(2) in (".", "..")):
            m = None
        if not m:
            raise BackendError("Item id must look like owner/repo#123")
        return m.group(1), m.group(2), m.group(3)

    def read(self, item_id: str):
        owner, repo, number = self._parse_issue(item_id)
        data = _json(_request(
            "GET", f"https://api.github.com/repos/{owner}/{repo}/issues/{number}",
            self._token, headers={"Accept": "application/vnd.github+json"}))
        return _item(item_id, data.get("title"), data.get("body") or "",
                     kind="issue", archived=data.get("state") == "closed")

    def perform_action(self, action: str, item_id: str):
        if action not in ("close", "reopen"):
            raise ValueError(f"unknown action: {action}")
        owner, repo, number = self._parse_issue(item_id)
        data = _json(_request(
            "PATCH", f"https://api.github.com/repos/{owner}/{repo}/issues/{number}",
            self._token, headers={"Accept": "application/vnd.github+json"},
            json={"state": "closed" if action == "close" else "open"}))
        return _item(item_id, data.get("title"), data.get("body") or "",
                     kind="issue", archived=data.get("state") == "closed")


_BACKENDS = {cls.name: cls for cls in
             (GoogleBackend, SlackBackend, NotionBackend, MicrosoftBackend,
              GitHubBackend)}


def has_live_backend(name: str) -> bool:
    return name in _BACKENDS


def make_backend(name: str, access_token: str):
    cls = _BACKENDS.get(name)
    if cls is None or not access_token:
        return None
    return cls(access_token)


def token_expired(token: dict, *, now: float | None = None) -> bool:
    expires = token.get("expires_at")
    if isinstance(expires, bool) or not isinstance(expires, (int, float)) \
            or expires != expires or expires in (float("inf"), float("-inf")) \
            or expires <= 0:
        return False
    # Legacy rows stored expires_in (a duration, small); only treat a
    # plausible epoch as an expiry.
    if expires < 1_000_000_000:
        return False
    return (now or time.time()) >= expires - 60


def refresh_access_token(definition: Any, token: dict) -> dict | None:
    """Refresh via the definition's fixed token URL; None on any failure.

    The client secret and refresh token go only to that fixed host.
    """
    refresh = token.get("refresh_token")
    if not refresh or not definition.configured:
        return None
    try:
        with _client() as client:
            resp = client.post(definition.token_url, data={
                "client_id": definition.client_id,
                "client_secret": definition.client_secret,
                "refresh_token": refresh,
                "grant_type": "refresh_token",
            }, headers={"Accept": "application/json"})
        if resp.status_code != 200:
            return None
        data = resp.json()
    except Exception:  # noqa: BLE001 — refresh failure = reconnect prompt
        return None
    access = data.get("access_token") if isinstance(data, dict) else None
    if not access or not isinstance(access, str):
        return None
    updated = dict(token)
    updated["access_token"] = access
    if isinstance(data.get("refresh_token"), str) and data["refresh_token"]:
        updated["refresh_token"] = data["refresh_token"]
    expires_in = data.get("expires_in")
    if isinstance(expires_in, (int, float)) \
            and not isinstance(expires_in, bool) and expires_in > 0:
        # Malformed expires_in (P9-STRESS) must not crash the caller;
        # the fresh token still counts, expiry just stays unknown.
        updated["expires_at"] = int(time.time()) + int(expires_in)
    return updated
