"""share_pages.py — SB-08 fragment+POST share-link shells.

Agent and note share tokens used to ride in the URL path
(``/api/agents/shared/<token>``), so every server log, proxy log
and Referer carried a live bearer token. The chat-share precedent
is now the rule for all three: the token rides in the URL
*fragment* (never sent to the server), the shell page below reads
it and POSTs it in the request body, and the content is rendered
with ``textContent`` only. Old path links are dead on purpose —
they already leaked into logs.
"""
from __future__ import annotations

import secrets

from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse

PRIVATE_HEADERS = {
    "Cache-Control": "private, no-store",
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow, noarchive",
}

MAX_TOKEN_BODY = 256


async def read_share_token(request) -> str | None:
    """Bounded token body read; None on anything malformed."""
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_TOKEN_BODY:
            return None
        raw.extend(chunk)
    if not raw.isascii():
        return None
    token = raw.decode("ascii").strip()
    return token or None


def invalid_share(kind: str) -> PlainTextResponse:
    return PlainTextResponse(
        f"That shared-{kind} link is not right or has expired.",
        status_code=404, headers=PRIVATE_HEADERS)


def share_json(payload: dict) -> JSONResponse:
    return JSONResponse(payload, headers=PRIVATE_HEADERS)


def share_shell(kind: str) -> HTMLResponse:
    """The public shell page for one share kind (agent/note).

    ``kind`` only picks the plain wording; the script POSTs the
    fragment token back to this same path and renders the JSON
    answer as text — title/body for a note, the card fields for
    an agent. No token ever appears in a request URL.
    """
    nonce = secrets.token_urlsafe(24)
    title = "Shared Sangam note" if kind == "note" \
        else "Shared Sangam agent"
    body = _SHELL.replace("{nonce}", nonce).replace("{title}", title) \
        .replace("{kind}", kind)
    return HTMLResponse(body, headers={
        **PRIVATE_HEADERS,
        "Content-Security-Policy": (
            f"default-src 'none'; script-src 'nonce-{nonce}'; "
            f"style-src 'nonce-{nonce}'; connect-src 'self'; "
            "base-uri 'none'; frame-ancestors 'none'; "
            "form-action 'none'"),
    })


_SHELL = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style nonce="{nonce}">
    :root { color-scheme: light dark; }
    body { margin: 0; font: 1rem/1.6 system-ui, sans-serif; }
    main { max-inline-size: 44rem; margin-inline: auto; padding: 1.5rem; }
    pre { white-space: pre-wrap; overflow-wrap: anywhere; font: inherit; }
    .muted { color: #666; }
  </style>
</head>
<body>
  <main>
    <h1 id="heading">{title}</h1>
    <p id="status" role="status">Loading…</p>
    <pre id="content" hidden></pre>
    <p class="muted" id="foot" hidden>Shared from Sangam. Read-only.
      This is the snapshot from when it was shared; it stops
      working when the link expires or is turned off.</p>
    <noscript>This shared page requires JavaScript in your browser.</noscript>
  </main>
  <script nonce="{nonce}">
    const status = document.querySelector('#status');
    const heading = document.querySelector('#heading');
    const content = document.querySelector('#content');
    const foot = document.querySelector('#foot');
    const token = location.hash.slice(1);
    const dead = 'This link no longer works. It may have expired '
      + 'or been turned off. Ask the person who shared it for a new link.';
    if (!/^[A-Za-z0-9_-]{16,200}$/.test(token)) {
      status.textContent = dead;
    } else {
      fetch(location.pathname, { method: 'POST', body: token,
        credentials: 'omit', cache: 'no-store' })
        .then(async (response) => {
          if (!response.ok) { status.textContent = dead; return; }
          const data = await response.json();
          if ('{kind}' === 'note') {
            heading.textContent = data.title || 'Shared note';
            content.textContent = data.body || '';
          } else {
            heading.textContent = data.name || 'Shared agent';
            const lines = [data.description || ''];
            if (data.tags && data.tags.length) {
              lines.push('Tags: ' + data.tags.join(', '));
            }
            if (data.suggested_prompts && data.suggested_prompts.length) {
              lines.push('Suggested tasks:\\n- '
                + data.suggested_prompts.join('\\n- '));
            }
            content.textContent = lines.filter(Boolean).join('\\n\\n');
          }
          content.hidden = false;
          foot.hidden = false;
          status.textContent = data.expires_at
            ? 'This link works until ' + data.expires_at + '.'
            : 'Loaded.';
        })
        .catch(() => {
          status.textContent = 'Could not load this page. Reload to try again.';
        });
    }
  </script>
</body>
</html>
"""
