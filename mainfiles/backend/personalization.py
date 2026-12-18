"""personalization.py — Phase 8 P8-PREF-1 pure helpers (no I/O).

User variables, label overrides, folder defaults + defaults inheritance,
custom-CSS sanitising, and my-data export scrubbing. Ideas from the
reference checklist; Sangam-native code, credit in THIRD_PARTY_NOTICES.
"""
from __future__ import annotations

import json
import re
from datetime import date

MAX_VARIABLES = 32
MAX_FOLDERS = 32
MAX_CSS = 8000
_VAR_NAME = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_PLACEHOLDER = re.compile(r"\{\{\s*([a-z][a-z0-9_]*)\s*\}\}", re.I)

# UI words a person may rename (keys of shared/i18n.js STRINGS).
LABEL_KEYS = (
    "new_chat", "settings", "send", "search", "home", "chat", "agents",
    "knowledge", "create", "code", "learn", "library", "insights",
    "message_sangam",
)

# Settings keys that must never leave in a my-data export / be imported.
# FIX11-SEC: webhook/callback URLs, DSNs, cookies, sessions and
# private/cert material are credential-bearing under innocent names.
_SECRET_HINTS = (
    "key", "token", "secret", "password", "credential", "auth",
    "webhook", "callback", "dsn", "cookie", "session", "private",
    "cert", "bearer", "passwd", "passphrase",
)


def _load(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw or "{}")
    except (ValueError, RecursionError, TypeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def parse_user_variables(raw) -> dict[str, str]:
    """{name: value}; names are lowercase identifiers, values bounded."""
    out: dict[str, str] = {}
    for name, value in list(_load(raw).items())[:MAX_VARIABLES * 2]:
        key = str(name).strip().lower()
        if not _VAR_NAME.match(key) or key in out:
            continue
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            continue
        out[key] = str(value)[:500]
        if len(out) >= MAX_VARIABLES:
            break
    return out


def builtin_variables(blob: dict) -> dict[str, str]:
    return {
        "name": str(blob.get("displayName") or "")[:80],
        "location": str(blob.get("homeLocation") or "")[:120],
        "date": date.today().isoformat(),
    }


def substitute_variables(text: str, blob: dict) -> tuple[str, list[str]]:
    """Replace {{name}} from user variables + builtins. Unknown names
    stay visible (never silently dropped) and are reported."""
    values = {**builtin_variables(blob), **parse_user_variables(blob.get("userVariables"))}
    missing: list[str] = []

    def repl(match: re.Match) -> str:
        key = match.group(1).lower()
        if key in values and values[key]:
            return values[key]
        if key not in missing:
            missing.append(key)
        return match.group(0)

    return _PLACEHOLDER.sub(repl, text or ""), missing


def parse_label_overrides(raw) -> dict[str, str]:
    out = {}
    for key, value in _load(raw).items():
        if key in LABEL_KEYS and isinstance(value, str) and value.strip():
            out[key] = " ".join(value.split())[:40]
    return out


def parse_folder_defaults(raw) -> dict[str, dict]:
    """{folder name: {model, instructions, knowledge_notebook_id}}.

    P8-GAP-2: a folder may also name a default knowledge notebook;
    chats in the folder attach it when the turn picks no notebook."""
    out: dict[str, dict] = {}
    for name, entry in list(_load(raw).items())[:MAX_FOLDERS * 2]:
        folder = " ".join(str(name).split())[:80]
        if not folder or not isinstance(entry, dict) or folder in out:
            continue
        model = str(entry.get("model") or "").strip()[:200]
        instructions = str(entry.get("instructions") or "").strip()[:4000]
        notebook = str(entry.get("knowledge_notebook_id") or "").strip()[:64]
        if model or instructions or notebook:
            out[folder] = {"model": model, "instructions": instructions,
                           "knowledge_notebook_id": notebook}
        if len(out) >= MAX_FOLDERS:
            break
    return out


def resolve_chat_defaults(*, requested_model: str | None, folder: dict | None,
                          user_default: str, instance_default: str) -> dict:
    """Inheritance: chat choice > folder > your default > instance."""
    for source, model in (("chat", requested_model),
                          ("folder", (folder or {}).get("model")),
                          ("user", user_default),
                          ("instance", instance_default)):
        if model and str(model).strip():
            return {"model": str(model).strip(), "source": source,
                    "instructions": (folder or {}).get("instructions", ""),
                    "knowledge_notebook_id":
                        (folder or {}).get("knowledge_notebook_id", "")}
    return {"model": "", "source": "none",
            "instructions": (folder or {}).get("instructions", ""),
            "knowledge_notebook_id":
                (folder or {}).get("knowledge_notebook_id", "")}


_CSS_DANGEROUS = re.compile(
    r"@import|url\s*\(|expression\s*\(|javascript:|vbscript:|behavior\s*:"
    r"|-moz-binding|</?\s*style|@font-face|@charset"
    # FIX13-SEC: image-set()/cross-fade() load a URL from a plain
    # string argument — no url() token for the old pattern to see.
    r"|(?:-webkit-)?image-set\s*\(|cross-fade\s*\(", re.I)

_CSS_ESCAPE = re.compile(
    r"\\(?:([0-9a-fA-F]{1,6})(?:\r\n|[ \t\r\n\f])?|(\r\n|[\n\r\f])|(.)?)",
    re.DOTALL)
_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


def _css_normalized_for_check(chunk: str) -> str:
    """The chunk as the browser's CSS parser sees it (FIX13-SEC).

    Escapes and comments are decoded/stripped before the dangerous
    check: ``\\75rl(https://…)``, ``@\\69mport`` and
    ``u/**/rl(…)`` are plain ``url(`` / ``@import`` to a browser
    but sailed past a regex over the raw text, so planted CSS
    could load/send (attribute-selector value exfiltration
    included). The original chunk is kept only when this
    normalized form is clean.
    """
    def _decode(match: re.Match) -> str:
        hex_digits, newline, char = match.groups()
        if hex_digits:
            codepoint = int(hex_digits, 16)
            if codepoint == 0 or codepoint > 0x10FFFF:
                return "\ufffd"
            return chr(codepoint)
        if newline:
            return ""
        return char or ""

    return _CSS_ESCAPE.sub(_decode, _CSS_COMMENT.sub("", chunk))


def sanitize_custom_css(css: str) -> tuple[str, list[str]]:
    """Opt-in own-screen styling. Anything that can load, send, or run
    is removed rule-by-rule; the rest is the owner's freedom. Returns
    (clean_css, removed_fragments_named)."""
    text = (css or "")[:MAX_CSS]
    removed: list[str] = []
    kept: list[str] = []
    # Split into top-level rules on closing braces; keep at-rules with
    # nested blocks (@media) only when their body is clean too.
    chunks = re.split(r"(?<=\})", text)
    for chunk in chunks:
        if not chunk.strip():
            continue
        normalized = _css_normalized_for_check(chunk)
        hit = _CSS_DANGEROUS.search(normalized)
        if hit:
            removed.append(hit.group(0).strip().lower()[:24])
            continue
        if "<" in normalized:
            removed.append("<")
            continue
        kept.append(chunk)
    clean = "".join(kept).strip()[:MAX_CSS]
    # Unbalanced braces would swallow following app CSS — drop the tail.
    if clean.count("{") != clean.count("}"):
        cut = clean.rfind("}")
        clean = clean[:cut + 1] if cut >= 0 else ""
        removed.append("unbalanced-braces")
    return clean, sorted(set(removed))


def scrub_settings_for_export(blob: dict) -> dict:
    """Settings minus anything secret-like; export is the owner's own
    data, but keys/tokens never ride along in a downloadable file.

    FIX11-SEC: recursive. The top-level-only filter let a secret
    nested under an innocent key ride along whole
    (``userVariables: {"api_key": ...}``, a folder-defaults blob,
    a system prompt quoting a provider key). Nested dicts/lists
    are scrubbed by the same key hints at every depth (bounded),
    and string values pass the canonical secret-shape redactor.
    """
    from .response_events import redact_secrets

    def scrub(value, depth: int):
        if depth > 8:
            return None
        if isinstance(value, dict):
            return {
                k: scrub(v, depth + 1)
                for k, v in value.items()
                if not any(h in str(k).lower() for h in _SECRET_HINTS)
            }
        if isinstance(value, (list, tuple)):
            return [scrub(v, depth + 1) for v in value[:512]]
        if isinstance(value, str):
            return redact_secrets(value)
        return value

    return scrub(blob or {}, 0)


IMPORTABLE_SETTING_KEYS = frozenset({
    "displayName", "profileBio", "profileAvatar", "accountSystemPrompt",
    "defaultModel", "pinnedModels", "language", "replyLanguage", "theme", "density",
    "userVariables", "labelOverrides", "folderDefaults", "customCss",
    "customCssEnabled", "followUpPrompt", "autocompletePrompt",
    "webSearchProvider", "browserVoiceInput", "browserVoiceOutput",
    "homeLocation", "geolocationEnabled", "defaultImageModel",
    "voiceEngineBaseUrl", "titleTagsPrompt", "systemModel",
})
