"""
connectors.py — Phase 5 (all-in-one plan): generic OAuth connector framework.

A connector is a definition, not a hard-coded integration: name,
authorize/token URLs, scopes, and the env vars holding its client
credentials. Built-ins cover GitHub and Google; anything else can be
registered at runtime (or via ``SANGAM_CUSTOM_CONNECTORS`` JSON in
the future — the registry API is the extension point).

Tokens are stored encrypted at rest by reusing the existing
ProviderKey row (provider_id ``oauth:<name>``) with a JSON value
{access_token, refresh_token, expires_at}. No token ever lands in a
log or a plain-text column.

State tokens are HMAC-signed with MASTER_KEY and carry a nonce kept
in memory for 10 minutes; a callback with an unknown or expired
state is rejected before any token exchange happens.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode, urlparse

# Connector programme (SG-0660–SG-0673, D-CONN-5/D-CONN-10): the
# permission vocabulary every connector speaks. ``read`` covers search
# and read; ``write`` covers actions. A definition declares which of
# these it can be granted (``permissions``) and which capabilities it
# can serve (``capabilities``); the granted set is stored per user in
# the token JSON (see connector_service) and enforced server-side.
PERMISSIONS: tuple[str, ...] = ("read", "write")
CAPABILITIES: tuple[str, ...] = ("search", "read", "action")
CAPABILITY_PERMISSION: dict[str, str] = {"search": "read", "read": "read", "action": "write"}


@dataclass
class ConnectorDefinition:
    name: str
    label: str
    authorize_url: str
    token_url: str
    scopes: list[str] = field(default_factory=list)
    client_id_env: str = ""
    client_secret_env: str = ""
    # Declared grantable permissions (D-CONN-5). Builtins: github's
    # ``repo`` scope is read+write, google's ``drive.readonly`` is read.
    permissions: list[str] = field(default_factory=list)
    # Capabilities this connector can serve (D-CONN-2). Empty means the
    # connector offers no local capability: its search/read/action
    # routes answer 422 until a backend is wired to it.
    capabilities: list[str] = field(default_factory=list)
    source: str = "custom"  # "builtin" for the shipped definitions
    # P8-CONN-2: provider quirks — scope parameter name (Slack uses
    # user_scope) and extra authorize params (Google offline access,
    # Notion owner=user). Values are fixed strings, never user input.
    scope_param: str = "scope"
    extra_authorize_params: dict[str, str] = field(default_factory=dict)

    @property
    def client_id(self) -> str:
        return os.environ.get(self.client_id_env, "")

    @property
    def client_secret(self) -> str:
        return os.environ.get(self.client_secret_env, "")

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)


_REGISTRY: dict[str, ConnectorDefinition] = {}


def _builtins() -> list[ConnectorDefinition]:
    # P8-CONN-2: every builtin now has a live data backend
    # (connector_backends.py) behind the user's OWN OAuth app
    # credentials (env vars below). Unconfigured = honest 422 on
    # authorize and "Needs client credentials" in the UI.
    return [
        ConnectorDefinition(
            name="github", label="GitHub",
            authorize_url="https://github.com/login/oauth/authorize",
            token_url="https://github.com/login/oauth/access_token",
            scopes=["repo", "read:user"],
            client_id_env="OAUTH_GITHUB_CLIENT_ID",
            client_secret_env="OAUTH_GITHUB_CLIENT_SECRET",
            permissions=["read", "write"],
            capabilities=["search", "read", "action"], source="builtin",
        ),
        ConnectorDefinition(
            name="google", label="Google Drive & Gmail",
            authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
            token_url="https://oauth2.googleapis.com/token",
            scopes=["https://www.googleapis.com/auth/drive.readonly",
                    "https://www.googleapis.com/auth/gmail.readonly",
                    "https://www.googleapis.com/auth/calendar.readonly"],
            client_id_env="OAUTH_GOOGLE_CLIENT_ID",
            client_secret_env="OAUTH_GOOGLE_CLIENT_SECRET",
            permissions=["read"], capabilities=["search", "read"],
            source="builtin",
            extra_authorize_params={"access_type": "offline",
                                    "prompt": "consent"},
        ),
        ConnectorDefinition(
            name="slack", label="Slack",
            authorize_url="https://slack.com/oauth/v2/authorize",
            token_url="https://slack.com/api/oauth.v2.access",
            scopes=["search:read", "channels:history", "groups:history"],
            client_id_env="OAUTH_SLACK_CLIENT_ID",
            client_secret_env="OAUTH_SLACK_CLIENT_SECRET",
            permissions=["read"], capabilities=["search", "read"],
            source="builtin", scope_param="user_scope",
        ),
        ConnectorDefinition(
            name="notion", label="Notion",
            authorize_url="https://api.notion.com/v1/oauth/authorize",
            token_url="https://api.notion.com/v1/oauth/token",
            scopes=[],
            client_id_env="OAUTH_NOTION_CLIENT_ID",
            client_secret_env="OAUTH_NOTION_CLIENT_SECRET",
            permissions=["read", "write"],
            capabilities=["search", "read", "action"], source="builtin",
            extra_authorize_params={"owner": "user"},
        ),
        ConnectorDefinition(
            name="microsoft", label="Microsoft 365 (OneDrive & Outlook)",
            authorize_url="https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
            token_url="https://login.microsoftonline.com/common/oauth2/v2.0/token",
            scopes=["Files.Read", "Mail.Read", "Calendars.Read",
                    "offline_access"],
            client_id_env="OAUTH_MICROSOFT_CLIENT_ID",
            client_secret_env="OAUTH_MICROSOFT_CLIENT_SECRET",
            permissions=["read"], capabilities=["search", "read"],
            source="builtin",
        ),
    ]

def get_registry() -> dict[str, ConnectorDefinition]:
    if not _REGISTRY:
        for definition in _builtins():
            _REGISTRY[definition.name] = definition
    return _REGISTRY


def register_connector(definition: ConnectorDefinition) -> None:
    get_registry()[definition.name] = definition


# FIX7-SEC: per-process fallback when no MASTER_KEY is configured.
# The old fallback was a known constant string, and it was the
# common path: MASTER_KEY lives in .env, which pydantic-settings
# reads into settings without exporting to os.environ, so the
# environ lookup missed it on a normal install. State nonces are
# in-memory anyway, so a restart already invalidates outstanding
# states — determinism across restarts bought nothing.
_FALLBACK_STATE_KEY = secrets.token_bytes(32)


def _master_key_bytes() -> bytes:
    # HMAC key material only (not encryption): SHA-256 of the master
    # key string, never exposing the key itself. Read it from
    # settings (the .env the launcher writes), not os.environ.
    try:
        from .config import settings

        raw = settings.MASTER_KEY or ""
    except Exception:  # noqa: BLE001 — config must not break OAuth
        raw = ""
    if not raw:
        return _FALLBACK_STATE_KEY
    return hashlib.sha256(raw.encode()).digest()


_MAX_STATE_NONCES = 1024
_STATE_NONCES: dict[str, tuple[str, str, float]] = {}


def make_state(connector: str, user_id: str) -> str:
    """Create a state token: nonce + HMAC(nonce, connector, user)."""
    nonce = secrets.token_urlsafe(16)
    sig = hmac.new(_master_key_bytes(), f"{nonce}:{connector}:{user_id}".encode(),
                   hashlib.sha256).hexdigest()
    # P9-BACKEND: bound the store — unverified states used to
    # accumulate for the process lifetime. Prune expired, then
    # evict oldest past the cap.
    now = time.time()
    for stale in [n for n, (_c, _u, exp) in _STATE_NONCES.items()
                  if exp <= now]:
        _STATE_NONCES.pop(stale, None)
    while len(_STATE_NONCES) >= _MAX_STATE_NONCES:
        _STATE_NONCES.pop(next(iter(_STATE_NONCES)), None)
    _STATE_NONCES[nonce] = (connector, user_id, now + 600)
    return f"{nonce}.{sig}"


def verify_state(state: str) -> tuple[str, str] | None:
    """Return (connector, user_id) for a valid, unexpired state, else None."""
    try:
        nonce, sig = state.split(".", 1)
    except ValueError:
        return None
    entry = _STATE_NONCES.get(nonce)
    if not entry:
        return None
    connector, user_id, expiry = entry
    if time.time() > expiry:
        _STATE_NONCES.pop(nonce, None)
        return None
    expected = hmac.new(_master_key_bytes(), f"{nonce}:{connector}:{user_id}".encode(),
                        hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    _STATE_NONCES.pop(nonce, None)
    return connector, user_id


def authorize_url(definition: ConnectorDefinition, redirect_uri: str, state: str) -> str:
    params = {
        "client_id": definition.client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "response_type": "code",
        **definition.extra_authorize_params,
    }
    if definition.scopes:
        params[definition.scope_param] = " ".join(definition.scopes)
    # FIX14-BACKEND: an authorize_url already carrying a query or
    # fragment got "?client_id=..." appended after it, so the
    # provider never saw state/client_id. Merge properly.
    from urllib.parse import parse_qsl, urlparse, urlunparse

    parsed = urlparse(definition.authorize_url)
    merged = dict(parse_qsl(parsed.query, keep_blank_values=True))
    merged.update(params)
    return urlunparse(parsed._replace(
        query=urlencode(merged), fragment=""))


# ---------------------------------------------------------------------------
# Custom connector manifests (SG-0672, D-CONN-10).
#
# A manifest is the installable description of a connector: identity,
# OAuth endpoints, scopes, the permissions it may be granted, and the
# capabilities it serves. It is validated before anything is
# registered — an invalid manifest is refused with every reason named,
# never partially installed. Manifests are supplied by the operator
# (``POST /connectors``); nothing is fetched from anywhere, no code is
# loaded from a manifest, and there is no marketplace.
# ---------------------------------------------------------------------------

_MANIFEST_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,23}$")
_ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


@dataclass
class ConnectorManifest:
    """A validated custom-connector manifest."""

    name: str
    label: str
    authorize_url: str
    token_url: str
    scopes: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)
    client_id_env: str = ""
    client_secret_env: str = ""


def _manifest_errors(data: object) -> list[str]:
    if not isinstance(data, dict):
        return ["manifest must be a JSON object"]
    errors: list[str] = []
    name = data.get("name")
    if not isinstance(name, str) or not _MANIFEST_NAME_RE.match(name):
        errors.append("name must match ^[a-z][a-z0-9_-]{0,23}$ (lowercase, max 24 chars)")
    if not isinstance(data.get("label"), str) or not data["label"].strip():
        errors.append("label must be a non-empty string")
    for key in ("authorize_url", "token_url"):
        value = data.get(key)
        parsed = urlparse(value) if isinstance(value, str) else None
        # FIX10-SEC: https only (http solely for a loopback dev
        # provider), no embedded credentials — the token_url
        # receives the client secret on callback, so a plain
        # http or credential-bearing URL must never be
        # registrable, even by the owner pasting a manifest.
        host = (parsed.hostname or "") if parsed else ""
        # FIX14-BACKEND: "127." prefix accepted 127.0.0.1.evil.example
        # as loopback (the token exchange refused it later, but the
        # authorize redirect still went there). Exact loopback only,
        # matching resolve_configured_url.
        loopback = host in ("localhost", "127.0.0.1", "::1")
        if parsed is None or not parsed.netloc \
                or parsed.username or parsed.password \
                or not (parsed.scheme == "https"
                        or (parsed.scheme == "http" and loopback)):
            errors.append(
                f"{key} must be an https URL "
                "(http only for localhost, no embedded credentials)")
    scopes = data.get("scopes", [])
    if not isinstance(scopes, list) or any(not isinstance(s, str) or not s for s in scopes):
        errors.append("scopes must be a list of non-empty strings")
    permissions = data.get("permissions")
    if (not isinstance(permissions, list) or not permissions
            or any(p not in PERMISSIONS for p in permissions)):
        errors.append("permissions must be a non-empty list drawn from ['read', 'write']")
    capabilities = data.get("capabilities")
    if (not isinstance(capabilities, list) or not capabilities
            or any(c not in CAPABILITIES for c in capabilities)):
        errors.append("capabilities must be a non-empty list drawn from ['search', 'read', 'action']")
    for key, suffix in (("client_id_env", "_CLIENT_ID"),
                        ("client_secret_env", "_CLIENT_SECRET")):
        value = data.get(key, "")
        # FIX10-SEC: only OAuth client-credential env vars may be
        # named. The named values are sent to the manifest's
        # token_url, so naming an arbitrary env var (a provider
        # key, MASTER_KEY) would exfiltrate it on callback.
        if not isinstance(value, str) or (value and not (
                _ENV_NAME_RE.match(value)
                and value.startswith("OAUTH_")
                and value.endswith(suffix))):
            errors.append(
                f"{key} must be empty or an OAUTH_* env var "
                f"ending in {suffix}")
    return errors


def validate_manifest(data: object) -> ConnectorManifest:
    """Validate a manifest dict, returning a ConnectorManifest.

    Raises ValueError naming every problem; nothing is registered.
    """
    errors = _manifest_errors(data)
    if errors:
        raise ValueError("; ".join(errors))
    assert isinstance(data, dict)
    return ConnectorManifest(
        name=data["name"],
        label=data["label"],
        authorize_url=data["authorize_url"],
        token_url=data["token_url"],
        scopes=list(data.get("scopes") or []),
        permissions=list(data["permissions"]),
        capabilities=list(data["capabilities"]),
        client_id_env=data.get("client_id_env") or "",
        client_secret_env=data.get("client_secret_env") or "",
    )


def manifest_to_definition(manifest: ConnectorManifest) -> ConnectorDefinition:
    """Build the registry definition for a validated manifest."""
    return ConnectorDefinition(
        name=manifest.name,
        label=manifest.label,
        authorize_url=manifest.authorize_url,
        token_url=manifest.token_url,
        scopes=list(manifest.scopes),
        client_id_env=manifest.client_id_env,
        client_secret_env=manifest.client_secret_env,
        permissions=list(manifest.permissions),
        capabilities=list(manifest.capabilities),
        source="custom",
    )
