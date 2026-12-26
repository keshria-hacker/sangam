"""Phase 0 shared contracts for Sangam's all-in-one program.

This module is intentionally additive and dependency-light: it introduces
the contracts the plan calls for — error envelope, pagination, correlation
IDs, run/job state machine, event envelope, capability manifest, provider
telemetry, and artifact storage — without changing any existing route's
response shape. Existing routes adopt these contracts one at a time
(see runs_routes pagination, the 500 handler in main.py, and the chat
stream's USAGE telemetry); new capabilities must use them from day one.

Rules enforced here:
- Every error carries a machine-readable ``code`` and a correlation ID.
  Raw error text is redacted before it is ever stored or returned:
  bearer tokens, ``sk-`` style keys, and long secret-looking tokens
  become ``[REDACTED]``.
- Every list response can carry a ``pagination`` block; callers that
  only read the items list keep working.
- Every long operation is a RunRecord with a guarded state machine:
  pending -> running -> succeeded | failed | cancelled. Terminal
  states are final; illegal transitions raise.
- Every capability declares its I/O schema, permissions, side effects,
  resource limits, and approval requirement before it runs.
- Every provider call that is recorded carries provider/model, latency,
  tokens, and a cost estimate; failures record a category, never a
  secret.
- Every artifact goes through ArtifactStore, which rejects path
  traversal in artifact IDs and never serves a path outside its root.
"""
from __future__ import annotations

import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator

from .json_store import atomic_write_bytes

__all__ = [
    "PaginationParams",
    "paginate",
    "redact_error_message",
    "error_envelope",
    "correlation_id_for",
    "http_error_code",
    "http_error_body",
    "plain_validation_message",
    "plain_failure_message",
    "plain_raw_detail_message",
    "validation_error_details",
    "RunState",
    "RunRecord",
    "RunStore",
    "run_store",
    "run_event",
    "CapabilityKind",
    "CapabilityManifest",
    "capability_manifest_from_extension",
    "ProviderTelemetryRecord",
    "TelemetryLedger",
    "telemetry_ledger",
    "ArtifactStore",
    "LocalArtifactStore",
]

# ---------------------------------------------------------------- errors

#: Keep in sync with ``response_events._SECRET_PATTERNS`` (SG-0543/SG-0582,
#: decision D-S1): ``tests/test_security_redaction.py::test_redaction_parity``
#: fails on drift. Same shapes, ``[REDACTED]`` style for the error envelope.
# RI-F speed: this list is ~450 patterns; compiling both mirrored
# lists at import cost ~0.13 s CPU of a ~2.1 s app import on the
# throttled VM (contracts+response_events import CPU 0.55 -> 0.42 s
# median of 3), paid on every cold first-open before first
# paint, though redaction only runs on an error/log/chat path.
# Patterns therefore compile on first use; the background
# first-chat warm-up compiles them all during welcome/sign-in so
# the first reply/error does not pay either. The list below keeps
# its exact ``re.compile(...)`` spelling (the mirrored-list parity
# review reads it) — ``re`` is shimmed only while it is built.
class _LazyPattern:
    """A secret pattern that compiles on first use, not at import."""

    __slots__ = ("_source", "_flags", "_compiled")

    def __init__(self, source, flags=0):
        self._source = source
        self._flags = flags
        self._compiled = None

    def _get(self):
        if self._compiled is None:
            self._compiled = _REAL_RE_COMPILE(self._source, self._flags)
        return self._compiled

    @property
    def pattern(self):
        return self._source

    @property
    def flags(self):
        return self._get().flags

    def sub(self, *args, **kwargs):
        return self._get().sub(*args, **kwargs)

    def search(self, *args, **kwargs):
        return self._get().search(*args, **kwargs)

    def match(self, *args, **kwargs):
        return self._get().match(*args, **kwargs)

    def fullmatch(self, *args, **kwargs):
        return self._get().fullmatch(*args, **kwargs)

    def finditer(self, *args, **kwargs):
        return self._get().finditer(*args, **kwargs)


_REAL_RE_COMPILE = re.compile


class _LazyReShim:
    """``re`` while the secret list builds: compile is lazy, every
    other attribute (DOTALL, ...) is the real module's."""

    compile = staticmethod(_LazyPattern)

    def __init__(self, real):
        self.__dict__["_real"] = real

    def __getattr__(self, name):
        return getattr(self.__dict__["_real"], name)


def warm_secret_patterns() -> None:
    """Compile every secret pattern now (background warm-up)."""
    for pattern in _SECRET_PATTERNS:
        pattern._get()


_real_re = re
re = _LazyReShim(_real_re)  # type: ignore[assignment]
_SECRET_PATTERNS = [
    re.compile(r"(?i)(bearer\s+)[^\s]+"),
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)(api[_-]?key\s*[:=]\s*)[^\s,;]+"),
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    # P51B2-C: {35,} tail + enc:v1: stored-secret form
    # (response_events mirror).
    re.compile(r"AIza[A-Za-z0-9_\-]{35,}"),
    re.compile(r"(enc:v1:)[A-Za-z0-9_\-]{40,}={0,2}"),
    re.compile(r"nvapi-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"tgp_v1_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"gsk_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"sk-or-v1-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"xox[baprse](?:\.xox[bp])?-[A-Za-z0-9\-]{10,}"),
    re.compile(r"hf_[A-Za-z0-9]{20,}"),
    re.compile(r"glpat-[A-Za-z0-9\-_]{20,}"),
    # FIX2-REL: whole PEM block, not only the header line — the
    # base64 body is the secret.
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----.*?-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----", re.DOTALL),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----(?:\s*[A-Za-z0-9+/=]{8,})+"),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----"),
    # FIX2-REL: Authorization Basic + session/CSRF cookies + URL
    # userinfo password rode through verbatim into logs/errors.
    re.compile(r"(?i)(basic\s+)[A-Za-z0-9+/=]{8,}"),
    re.compile(r"(?i)((?:sangam_session|sangam_csrf|session_id|sessionid|connect\.sid)\s*=)[^\s;,]+"),
    re.compile(r"(://[^/\s:@]+:)[^/\s@]+(@)"),
    re.compile(r"(://:)[^/\s@]+(@)"),  # FIX4-SEC: empty-user DSN (redis://:pass@host)
    re.compile(r"(?i)(?<![A-Za-z0-9_])((?:[a-z]{1,24}[_\-])?(?:api[_\-]?key|secret[_\-]?access[_\-]?key|secret[_\-]?key|master[_\-]?key|encryption[_\-]?key|signing[_\-]?key|private[_\-]?key|access[_\-]?key|accountkey|sharedaccesskey|sharedaccesssignature|secret|password|passwd|pwd|passphrase|pass[_\-]?code|token|credential|(?:totp|otp|mfa|auth)[_-]?code|otp|totp|pin|cookie|dsn|signature|sig|auth|webhook[_\-]?url|callback[_\-]?url|(?:verification|recovery|backup|security|pairing|access|mfa|two[_\-]?factor)[_\-]?code|(?:recovery|backup)[_\-]?phrase)\s*[:=]\s*['\"]?)[^\s,'\";\\]{4,}(['\"]?)"),
    # FIX3-REL: shapes the memory-defense list already knew but the
    # canonical scrub missed, plus quoted-JSON assignments (provider
    # error bodies are JSON: {"password": "..."} rode through whole),
    # short labelled values, generic Cookie/Authorization-Token
    # headers, signed-URL params, DSN userinfo, truncated PEM body.
    re.compile(r"[sr]k_(?:live|test)_[A-Za-z0-9]{16,}"),
    re.compile(r"whsec_[A-Za-z0-9]{16,}"),
    re.compile(r"SG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,}"),
    re.compile(r"ya29\.[A-Za-z0-9_\-]{10,}"),
    re.compile(r"GOCSPX-[A-Za-z0-9_\-]{10,}"),
    re.compile(r"npm_[A-Za-z0-9]{20,}"),
    re.compile(r"pypi-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"dckr_pat_[A-Za-z0-9_\-]{10,}"),
    re.compile(r"shpat_[A-Fa-f0-9]{16,}"),
    re.compile(r"ASIA[0-9A-Z]{16}"),
    re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_\-]{30,}"),
    re.compile(r"hooks\.slack\.com/(?:services|triggers)/[A-Za-z0-9/\-]{10,}"),
    re.compile(r"discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_\-]{10,}"),
    re.compile(r"(?i)((?:set-)?cookie\s*:\s*)[^\r\n]+"),
    re.compile(r"(?i)(authorization\s*:\s*(?:token|apikey|api-key)\s+)[^\s]+"),
    re.compile(r"(://)[A-Za-z0-9_\-]{20,}(@)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])(((?:seed|recovery|backup)[_\- ]?phrase|mnemonic)\s*[:=]\s*)[a-z]+(?: [a-z]+){2,23}"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z]{1,24}[_\-])?(?:api[_\-]?key|secret[_\-]?access[_\-]?key|secret[_\-]?key|master[_\-]?key|encryption[_\-]?key|signing[_\-]?key|private[_\-]?key|access[_\-]?key|accountkey|sharedaccesskey|sharedaccesssignature|secret|password|passwd|pwd|passphrase|pass[_\-]?code|token|credential|(?:totp|otp|mfa|auth)[_-]?code|otp|totp|pin|cookie|dsn|signature|sig|auth|webhook[_\-]?url|callback[_\-]?url|(?:verification|recovery|backup|security|pairing|access|mfa|two[_\-]?factor)[_\-]?code)[\"']?\s*[:=]\s*[\"'])[^\"']+([\"'])"),
    re.compile(r"eyJ[a-zA-Z0-9\-_]{10,}\.eyJ[a-zA-Z0-9\-_]{10,}\.[a-zA-Z0-9\-_]{10,}"),
    # P14-STRESS: share-link tokens in URL paths (see response_events).
    re.compile(r"(/shared/)[A-Za-z0-9_\-]{16,}"),
    # FIX4-SEC: Sangam's own bearer shapes rode through bare (only
    # Bearer/labelled forms were caught) — a PAT/page/embed key in a
    # log line, error body or export stayed live. Same for three
    # vendor prefixes the catalogue missed.
    re.compile(r"sg_(?:pat|page|embed)_[A-Za-z0-9_\-]{16,}"),
    re.compile(r"r8_[A-Za-z0-9]{20,}"),
    re.compile(r"xai-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"pplx-[A-Za-z0-9_\-]{20,}"),
    # FIX5-SEC: shapes the FIX4 sweep recorded as remaining —
    # CLI password flags (sshpass -p / mysql -p<pass> attached /
    # --password <value> space form), a long ?key= query value
    # (short values like key=theme survive), a bare Fernet key
    # (43 urlsafe chars + =; git SHAs/content hashes have no =),
    # and age secret keys.
    re.compile(r"(?i)(sshpass\s+-p\s*)[^\s]+"),
    re.compile(r"(?i)(\b(?:mysql|mariadb|mysqldump|mariadb-dump)\b[^\r\n]*?\s-p)[^\s]+"),
    re.compile(r"(?i)(--(?:password|passwd|passphrase|token|api[-_]?key|secret)(?:=|\s+))[^\s]{4,}"),
    re.compile(r"([?&]key=)[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?<![A-Za-z0-9_\-])[A-Za-z0-9_\-]{43}=(?![A-Za-z0-9_\-=])"),
    re.compile(r"AGE-SECRET-KEY-1[A-Z0-9]{20,}"),
    # FIX10-SEC: shapes that still rode through bare — curl
    # -u/--user user:pass, .netrc "password <value>", a
    # space-separated recovery/verification code, HTTP Digest
    # response=, --pwd, and DigitalOcean/Slack-app/Facebook
    # token prefixes.
    re.compile(r"do[por]_v1_[A-Za-z0-9]{32,}"),
    re.compile(r"xoxe(?:\.xox[bp])?-[A-Za-z0-9\-]{10,}"),
    re.compile(r"xapp-[A-Za-z0-9\-]{10,}"),
    re.compile(r"EAAC[A-Za-z0-9]{20,}"),
    re.compile(r"(?i)(\bcurl\b[^\r\n]*?(?:\s-u\s*|\s--user(?:=|\s+))[^:\s'\"]+:)[^\s'\"]+"),
    re.compile(r"(?i)(\bpassword\s+)(?=[^\s]*\d)[^\s]{4,}"),
    re.compile(r"(?i)((?:recovery|verification|backup|security|pairing|access|mfa|two[-_ ]factor)[-_ ]code\s+)[^\s]{4,}"),
    re.compile(r'(?i)(\bresponse\s*=\s*")[^"]+(")'),
    re.compile(r"(?i)(--(?:pwd|passcode)(?:=|\s+))[^\s]{4,}"),
    # FIX11-SEC: shapes that still rode through bare — a plain
    # session= cookie value, "api key:" / "access token" space
    # labels, unquoted HTTP Digest response=, passwd/passphrase
    # space forms, GitLab deploy/runner/agent tokens, Square and
    # Shopify app/shared-secret prefixes, the full AWS access-key
    # prefix set, a Google OAuth refresh token (1//...), and
    # PayPal access tokens. Mirrored in the other scrub list.
    re.compile(r"(?i)(\bsession\s*=\s*)[^\s;,]{8,}"),
    re.compile(r"(?i)(\b(?:api[ _\-]?key|access[ _\-]?token|auth[ _\-]?token|session[ _\-]?token|client[ _\-]?secret)\s*[:=]\s*['\"]?)[^\s,'\";\\]{4,}"),
    re.compile(r"(?i)(\b(?:api key|access token|auth token)\s+)(?=[^\s]*\d)[^\s]{8,}"),
    re.compile(r"(?i)(\bresponse\s*=\s*)[0-9a-f]{16,}"),
    re.compile(r"(?i)(\b(?:passwd|passphrase)\s+)(?=[^\s]*\d)[^\s]{4,}"),
    re.compile(r"gl(?:pat|dt|soat|rt|cbt|agent|wt|oas)-[A-Za-z0-9\-_]{16,}"),
    re.compile(r"sq0(?:atp|csp)-[A-Za-z0-9\-_]{16,}"),
    re.compile(r"shp(?:at|pa|ss|ca)_[A-Fa-f0-9]{16,}"),
    re.compile(r"(?:ABIA|ACCA|AGPA|AIDA|AIPA|ANPA|ANVA|AROA|ASCA)[0-9A-Z]{16}"),
    re.compile(r"\b1//[A-Za-z0-9_\-]{20,}"),
    re.compile(r"access_token\$[A-Za-z0-9$._\-]{10,}"),
    re.compile(r"E21AA[A-Za-z0-9_\-]{20,}"),    # FIX12-SEC: shapes that still rode through bare — Supabase/
    # Resend/Linear/Notion/Figma/Sentry/Fly/Render/Netlify/
    # Cloudflare/Heroku/Discord-mfa/Twitch-oauth/Twilio/Mailgun
    # token prefixes, password hashes (bcrypt/argon2/crypt/
    # htpasswd — a leaked hash is offline-crackable credential
    # material), a PHPSESSID cookie, an npmrc _authToken, and a
    # GCP private_key_id label (the private_key label pattern
    # stopped at the _id suffix). Mirrored in the other list.
    re.compile(r"sbp_[A-Za-z0-9]{20,}"),
    re.compile(r"re_[A-Za-z0-9_\-]{24,}"),
    re.compile(r"lin_api_[A-Za-z0-9]{20,}"),
    re.compile(r"ntn_[A-Za-z0-9]{20,}"),
    re.compile(r"figd_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"sntrys_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"(?:fo1|rnd|nfp|cfat)_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"HRKU-[0-9a-fA-F\-]{20,}"),
    re.compile(r"mfa\.[A-Za-z0-9_\-]{40,}"),
    re.compile(r"(?i)(\boauth:)[A-Za-z0-9]{20,}"),
    re.compile(r"\bSK[0-9a-f]{32}\b"),
    re.compile(r"\bkey-[0-9a-f]{32}\b"),
    re.compile(r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}"),
    re.compile(r"\$argon2(?:id|i|d)\$[^\s]{10,}"),
    re.compile(r"\$(?:1|5|6|y|apr1|sha1)\$[^\s:$]{1,64}\$[./A-Za-z0-9]{10,}"),
    re.compile(r"(?i)((?:PHPSESSID|_authToken|authToken)\s*=\s*)[^\s;,]{8,}"),
    re.compile(r"(?i)([\"']?private[_\-]?key[_\-]?id[\"']?\s*[:=]\s*[\"']?)[A-Za-z0-9_\-]{8,}"),
    # FIX13-SEC: shapes that still rode through bare — Discord bot
    # tokens, AWS session tokens, Mapbox secret tokens, and the
    # distinctive prefixes of Mailchimp/Vault/Doppler/Linear-oauth/
    # Atlassian/Airtable/HubSpot/WooCommerce/Matrix/PlanetScale/
    # Grafana/New Relic/Contentful/Notion-legacy/ClickUp/Cal.com/
    # Trigger.dev/LangSmith/Pinecone/Tavily/Jina/Voyage/Firecrawl/
    # Fireworks/ElevenLabs-style sk_/Cartesia/RunPod/Modal/
    # Supabase-secret/PubNub/Terraform/Pulumi/1Password/MessageBird/
    # Telnyx/ImageKit/W&B/Salesforce/Ghost/Zhipu/Fly-macaroon/
    # Inngest/Asana. Mirrored in the other list.
    re.compile(r"\b[A-Za-z0-9_\-]{24,30}\.[A-Za-z0-9_\-]{6}\.[A-Za-z0-9_\-]{27,}\b"),
    re.compile(r"\bF[Qw]oGZXIv[A-Za-z0-9+/=]{40,}"),
    re.compile(r"\bsk\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]{10,}"),
    re.compile(r"\b[0-9a-f]{32}-us\d{1,2}\b"),
    re.compile(r"\bhv[sb]\.[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bdp\.(?:st|sa|pt|ct|scim|audit)\.[A-Za-z0-9._\-]{20,}"),
    re.compile(r"\blin_oauth_[A-Za-z0-9]{20,}"),
    re.compile(r"\bATATT3xFfGF0[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bpat[A-Za-z0-9]{14}\.[0-9a-f]{64}\b"),
    re.compile(r"\bpat-(?:na|eu|ap)\d-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
    re.compile(r"\b(?:ck|cs)_[0-9a-f]{40}\b"),
    re.compile(r"\bsyt_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bpscale_(?:tkn|pw|oauth)_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bglsa_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bNR(?:AK|AA)-[A-Z0-9]{20,}"),
    re.compile(r"\bCFPAT-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bsecret_[A-Za-z0-9]{32,}"),
    re.compile(r"\bpk_\d{8}[A-Z0-9]{20,}"),
    re.compile(r"\bcal_live_[0-9a-f]{20,}"),
    re.compile(r"\btr_(?:prod|dev|staging)_[A-Za-z0-9]{20,}"),
    re.compile(r"\blsv2_(?:pt|sk)_[0-9a-f_]{20,}"),
    re.compile(r"\bpcsk_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\btvly-(?:dev-)?[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bjina_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bpa-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{24,}"),
    re.compile(r"\bfc-[0-9a-f]{32}\b"),
    re.compile(r"\bfw_[A-Za-z0-9]{20,}"),
    re.compile(r"\bsk_car_[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bsk_[A-Za-z0-9]{40,}"),
    re.compile(r"\brpa_[A-Za-z0-9]{20,}"),
    re.compile(r"\b(?:ak|as)-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{24,}"),
    re.compile(r"\bsb_secret_[A-Za-z0-9_\-]{20,}"),
    # P51B14-E: bare shapes that rode through both lists —
    # Adyen AQE, Alpaca PK, Brave BSA, OneSignal
    # os_v2_app_ and Flagsmith ser. keys. Mirrored exactly.
    re.compile(r"\bAQE(?=[A-Za-z0-9+/=_-]*\d)[A-Za-z0-9+/=_-]{40,}"),
    re.compile(r"\bPK(?=[A-Z0-9]*\d)[A-Z0-9]{16,}\b"),
    re.compile(r"\bBSA(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{24,}"),
    re.compile(r"\bos_v2_app_[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bser\.(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{24,}"),
    # P51B15-E: bare shapes that rode through both lists —
    # Apify apify_api_, Honeycomb hcaik_/hcaxi_,
    # LaunchDarkly sdk-<uuid> (the sdk-<alnum> form was
    # known, the UUID form was not), Dropbox sl.,
    # dbt dbtc_/dbtu_, Luma luma-<uuid>, Instagram IGQVJ
    # and Browserbase bb_live_ (the live_ pattern's word
    # boundary hid it). Mirrored exactly.
    re.compile(r"\bapify_api_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bhc(?:aik|axi)_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bsdk-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
    re.compile(r"\bsl\.(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{40,}"),
    re.compile(r"\bdbt[cu]_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bluma-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
    re.compile(r"\bIGQVJ[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bbb_live_[A-Za-z0-9_\-]{16,}"),
    # P51B16-E: bare shapes that rode through every list —
    # Klaviyo/ClickUp pk_<32+> (Stripe pk_live_ has the
    # underscore and is public), Airtable pat/key, MailerSend
    # mlsn., Trello ATTA, Typeform tfp_, Zoho 1000. refresh,
    # Intercom dG9rOi0, Square sq0atp-, PayPal E21AA and the
    # Discord bot-token triple. Mirrored exactly.
    re.compile(r"\bpk_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{32,}"),
    re.compile(r"\bpat[A-Za-z0-9]{14}\.[0-9a-f]{64}\b"),
    re.compile(r"\bkey(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Z])[A-Za-z0-9]{14}\b"),
    re.compile(r"\bmlsn\.[0-9a-f]{64}\b"),
    re.compile(r"\bATTA[0-9a-f]{64}\b"),
    re.compile(r"\btfp_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\b1000\.[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bdG9rOi0[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bsq0atp-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bE21AA[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\b(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{24,28}\.[A-Za-z0-9_\-]{6}\.[A-Za-z0-9_\-]{27,}"),
    # P51B17-E: bare shapes that rode through every list —
    # Grafana eyJr service-account, crates.io cio, NuGet
    # oy2, X/Twitter AAAA..%3D bearer, LinkedIn AQV/AQW,
    # LaunchDarkly/SMTP2GO api-<hex>, Infisical st.,
    # Buildkite bkua_, CircleCI CCIPAT_, Sonar sq[apu]_,
    # Okta 00<40>, Stytch secret-token-, Courier pk_prod_,
    # OneSignal os_v2_org_, SignalWire PT<hex>, legacy FCM
    # AAAA..:APA91b, Runway/Retell key_<hex>, Appwrite
    # standard_, Sanity sk<100+>, Wix IST.eyJ, WakaTime
    # waka-<uuid>, Asana 0//2/ (1/ was known), Ably
    # app.key:secret, fal uuid:hex, Unleash
    # *:production.<hex>, WorkOS-class sk_<32 mixed> (the
    # sk_ floor was 40) and Evernote S=..:H=<hex>.
    # Mirrored exactly.
    re.compile(r"\beyJrIjoi[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bcio(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{32}\b"),
    re.compile(r"\boy2(?=[a-z0-9]*\d)[a-z0-9]{43}\b"),
    re.compile(r"\bAAAA[A-Za-z0-9_\-]{20,}%3D[A-Za-z0-9_\-]{4,}"),
    re.compile(r"\bAQ[VW](?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{40,}"),
    re.compile(r"\bapi-[0-9a-f]{32,}\b"),
    re.compile(r"\bst\.[0-9a-f]{32}\.[0-9a-f]{16}\.[0-9a-f]{32}\b"),
    re.compile(r"\bbkua_[0-9a-f]{32,}\b"),
    re.compile(r"\bCCIPAT_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bsq[apu]_[0-9a-f]{32,}\b"),
    re.compile(r"\b00(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{40}\b"),
    re.compile(r"\bsecret-token-(?:test|live)-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bpk_(?:prod|test)_[A-Za-z0-9]{24,}"),
    re.compile(r"\bos_v2_org_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bPT[0-9a-f]{32}\b"),
    re.compile(r"\bAAAA[A-Za-z0-9_\-]{7,}:APA91b[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bkey_[0-9a-f]{32,}\b"),
    re.compile(r"\bstandard_[0-9a-f]{64}\b"),
    re.compile(r"\bsk(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{100,}\b"),
    re.compile(r"\bIST\.eyJ[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bwaka_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
    re.compile(r"\b[0-2]/\d{10,}:[0-9a-f]{32}\b"),
    re.compile(r"\b[A-Za-z0-9]{6}\.[A-Za-z0-9]{6}:[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:[0-9a-f]{32,}\b"),
    re.compile(r"\b[\w\-]+:(?:production|development)\.[0-9a-f]{32,}\b"),
    re.compile(r"\bsk_(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Z])(?=[A-Za-z0-9]*[a-z])[A-Za-z0-9]{32,}\b"),
    re.compile(r"\bS=s\d+:U=[A-Za-z0-9]+:E=[0-9a-f]+:C=[0-9a-f]+:P=\d+:A=[\w\-]+:V=\d+:H=[0-9a-f]{32,}\b"),
    # P51B18-E: bare shapes that rode through every list —
    # Scaleway SCWSECRET-, New Relic NRAK-, Dynatrace
    # dt0c01., Airtable pat<14>.<hex64>, WooCommerce
    # ck_/cs_, Sourcegraph sgp_, Harness pat.<uuid>.,
    # Cloudflare origin-CA v1.0-; plus SSN/IBAN bare
    # forms (memory defense and the gate already knew
    # them, logs/errors stored them whole). Mirrored.
    re.compile(r"\bSCWSECRET-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
    re.compile(r"\bNRAK-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bdt0c01\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{32,}\b"),
    re.compile(r"\bpat[A-Za-z0-9]{14}\.[0-9a-f]{64}\b"),
    re.compile(r"\b(?:ck|cs)_[0-9a-f]{32,}\b"),
    re.compile(r"\bsgp_[0-9a-f]{32,}\b"),
    re.compile(r"\bpat\.[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.[0-9a-f]{16,}\.[0-9a-f]{16,}\b"),
    re.compile(r"\bv1\.0-[0-9a-f]{32,}-[0-9a-f]{32,}\b"),
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,3})?\b"),
    # P51B19-E: bare shapes that rode through every list —
    # Flutterwave FLWSECK-, Xendit xnd_ secret,
    # Omise skey_, New Relic browser NRJS-, Mercury
    # mercury_production_, Ably app.key:secret;
    # Azure AccountKey= passed the code gate.
    # Mirrored in all four lists.
    re.compile(r"\bFLWSECK(?:_TEST)?-[0-9a-f]{32,}-X\b"),
    re.compile(r"\bxnd_(?:development|public)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bskey_(?:live|test)_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bNRJS-[0-9a-f]{32,}\b"),
    re.compile(r"\bmercury_production_[0-9a-f]{32,}\b"),
    re.compile(r"\b[A-Za-z0-9]{6,}\.[A-Za-z0-9_\-]{4,}:(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"\bAccountKey=[A-Za-z0-9+/=]{20,}\b"),
    # P51B20-E: bare shapes that rode through every list —
    # PayPal A21AA access token (E21AA was known),
    # MercadoPago APP_USR-, Mercury sandbox twin,
    # Grafana Cloud glc_eyJ, bare Fly fm1_/fm2_ macaroon
    # (only the FlyV1-prefixed form was known), Brevo
    # xsmtpsib- SMTP key, Amazon amzn1.oa2-cs/amzn.mws/
    # Atza|/Atzr| tokens, Axiom xaat-<uuid>, Turbopuffer
    # tpuf_, Prefect pnu_, Flutterwave FLWSECK without
    # the -X suffix, and sk_<hex32> (the sk_ mixed-case
    # floor missed all-lower hex). Mirrored in all four.
    re.compile(r"\bA21AA[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bAPP_USR-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bmercury_sandbox_[0-9a-f]{32,}\b"),
    re.compile(r"\bglc_eyJ[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bfm[12]_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bxsmtpsib-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bamzn1\.oa2-cs\.v1\.[0-9a-f]{32,}\b"),
    re.compile(r"\bamzn\.mws\.[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
    re.compile(r"\bAtz[ar]\|[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bxaat-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
    re.compile(r"\btpuf_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bpnu_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bFLWSECK(?:_TEST)?-[0-9a-f]{32,}\b"),
    re.compile(r"\bsk_[0-9a-f]{32,}\b"),
    # P51B21-E: Retool retool_ak_, Infisical st. service token,
    # Axiom xapt- personal token (xaat- was known),
    # LaunchDarkly api-/mob- keys (sdk- was known),
    # Polar polar_oat_, Vercel vck_, Artifactory AKCp,
    # Mandrill md-, Hugging Face api_org_, PagerDuty
    # u+/pdus+, Twitter AAAA...%3D bearer, and the AWS
    # access-key prefixes beyond AKIA/ASIA rode through
    # every list; ClickUp pk_<digits>, Discord mfa. and
    # ImageKit private_ were stored whole by memory
    # defense and/or passed the code gate, Slack xoxe-1-
    # refresh was stored whole by memory defense.
    # Mirrored in all four lists.
    re.compile(r"\bretool_ak_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bst\.[0-9a-f]{16,}(?:\.[A-Za-z0-9_\-]{8,})+"),
    re.compile(r"\bxapt-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
    re.compile(r"\b(?:api|mob)-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
    re.compile(r"\bpolar_oat_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bvck_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bAKCp[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bmd-[A-Za-z0-9]{20,}"),
    re.compile(r"\bapi_org_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bu\+[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bpdus\+[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bAAAA[A-Za-z0-9%]{30,}%3[dD]"),
    re.compile(r"\b(?:ABIA|ACCA|AGPA|AIDA|AIPA|ANPA|ANVA|AROA|ASCA)[A-Z0-9]{16}\b"),
    re.compile(r"\bpk_\d{20,}\b"),
    re.compile(r"\bmfa\.[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bxoxe-1-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\bprivate_(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{24,}"),
    # P51B22-E parity: LangSmith lsv2_pt_/lsv2_sk_, Pushbullet
    # o. token, ntfy tk_, New Relic NRAL-/NRAA- (NRAK- was
    # known; NRJS- browser key is a public half, left), Plaid
    # access-<env>-<uuid>, Revolut oa_prod_/oa_sand_,
    # Databento db- rode through every list; Telnyx KEY<hex48>
    # passed both redactors (memory/code knew it), Mercury
    # secret-token: passed the code gate. Public halves left:
    # Langfuse pk-lf-, reCAPTCHA 6L, Square sq0idp-,
    # Flutterwave FLWPUBK-, Mailgun pubkey-, Stripe pk_live_.
    re.compile(r"\blsv2_(?:pt|sk)_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bo\.(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{30,}\b"),
    re.compile(r"\btk_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{20,}"),
    re.compile(r"\bNR(?:AL|AA)-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\baccess-(?:sandbox|development|production)-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
    re.compile(r"\boa_(?:prod|sand)_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bdb-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{28,}"),
    re.compile(r"\bKEY[0-9a-f]{48}\b"),
    # P51B23-E parity: DeepL <uuid>:fx, Deno ddp_, Airtable
    # pat<id>.<hex>, Postman PMAK-, Cal cal_live_, Dub dub_
    # rode through every list (cal_live_ code-gate only).
    # Plain uuids, dub-step and pattern words survive.
    re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:fx\b"),
    re.compile(r"\bddp_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{20,}"),
    re.compile(r"\bpat(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{14,}\.[0-9a-f]{32,}\b"),
    re.compile(r"\bPMAK-[0-9a-f]{24,}-[0-9a-f]{32,}\b"),
    re.compile(r"\bcal_live_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{20,}"),
    re.compile(r"\bdub_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{20,}"),
    re.compile(r"\bsecret-token:[A-Za-z0-9_\-]{20,}"),
    # P51B7-E: bare shapes that rode through — Google's new
    # AQ. Gemini key, Databricks dapi PAT, Brevo xkeysib-,
    # PostHog phx_ personal key, LaunchDarkly sdk- and
    # Statsig secret- server keys. Mirrored in every list.
    re.compile(r"\bAQ\.[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bdapi[0-9a-f]{32}\b"),
    re.compile(r"\bxkeysib-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bphx_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bsdk-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{32,}"),
    re.compile(r"\bsecret-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{32,}"),
    re.compile(r"\b(?:pub|sub|sec)-c-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
    re.compile(r"\b[A-Za-z0-9_\-]{10,}\.atlasv1\.[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bpul-[0-9a-f]{40}\b"),
    re.compile(r"\bops_eyJ[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\blive_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{24,}"),
    re.compile(r"\bKEY[0-9A-Z]{24,}"),
    re.compile(r"\bprivate_(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{24,}"),
    re.compile(r"\bwandb_v1_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\b00D[A-Za-z0-9]{12,15}![A-Za-z0-9._\-]{20,}"),
    re.compile(r"\b[0-9a-f]{24}:[0-9a-f]{64}\b"),
    re.compile(r"\b[0-9a-f]{32}\.[A-Za-z0-9]{16}\b"),
    re.compile(r"\bFlyV1\s+fm[12]_[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bsignkey-(?:prod|test)-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\b1/\d{10,}:[0-9a-f]{32}\b"),
    # FIX18-BACKEND: Sangam's chat-share snapshot token
    # (32-hex nonce + "." + 64-hex HMAC) rode through bare — the
    # 32.16 pattern above cannot match a 64-char signature.
    re.compile(r"\b[0-9a-f]{32}\.[0-9a-f]{64}\b"),
    # FIX19-BACKEND: shapes that still rode through bare — the QR
    # pairing secret in its /pair#s= fragment (a live device-claim
    # credential), a long OAuth ?code= value (short codes like
    # ?code=200 survive), a labelled recovery/verification code in
    # colon form ("recovery code: XXXX-XXXX" — the space-form
    # pattern above cannot cross the colon), and a TOTP secret in
    # space form. Mirrored in the other scrub list.
    re.compile(r"(/pair#s=)[A-Za-z0-9_\-]{8,}"),
    re.compile(r"([?&#]code=)[A-Za-z0-9_\-\.]{16,}"),
    re.compile(r"(?i)((?:recovery|verification|backup|security|pairing|access|mfa|two[-_ ]factor)[-_ ]code\s*[:=]\s*)[^\s]{4,}"),
    re.compile(r"(?i)((?:totp|otp|mfa|authenticator)\s+secret\s+)[A-Z2-7]{16,}"),
    # FIX20-SEC: prose label forms ("my password is X", "the api
    # key is X", "your OTP is 123456") rode through both lists —
    # only colon/equals/space forms were known, and the space
    # form cannot cross the word "is". The value must still look
    # secret-shaped (contains a digit) so ordinary sentences
    # ("password is required", "token is invalid") survive.
    re.compile(r"(?i)(\b(?:password|passwd|passphrase|api[ _\-]?key|access[ _\-]?token|auth[ _\-]?token|client[ _\-]?secret|secret|token|credential)\s+is\s*[:=]?\s+)(?=[^\s]*\d)[^\s]{4,}"),
    re.compile(r"(?i)(\b(?:otp|totp|pin|passcode|verification code|recovery code|security code|one[- ]time code)\s+is\s*[:=]?\s+)\d{4,8}\b"),
    # FIX21-SEC: compound space labels ("session token X",
    # "client secret X", "api-key X"), "secret/private/access key
    # is X", "bearer: X", env/CLI forms PGPASSWORD=/pass=, and
    # short-code labels (cvv, 2fa/auth/login code) rode through
    # both lists. Values must still look secret-shaped (a digit,
    # or a numeric code) so "session token expired", "client
    # secret is required" and "pass=true" survive.
    re.compile(r"(?i)(\b(?:session|refresh|access|auth|private|id)[ _\-]?token\s+)(?=[^\s]*\d)[^\s]{8,}"),
    re.compile(r"(?i)(\b(?:client|webhook|signing|shared)[ _\-]?secret\s+)(?=[^\s]*\d)[^\s]{8,}"),
    re.compile(r"(?i)(\bapi[ _\-]?key\s+)(?=[^\s]*\d)[^\s]{8,}"),
    re.compile(r"(?i)(\b(?:secret|private|access|master|encryption|signing) key\s+is\s*[:=]?\s+)(?=[^\s]*\d)[^\s]{4,}"),
    re.compile(r"(?i)(\bbearer\s*[:=]\s*)[^\s]{4,}"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])((?:pgpassword|dbpass|pass)\s*=\s*['\"]?)(?=[^\s]*\d)[^\s,'\";\\]{4,}"),
    re.compile(r"(?i)(\b(?:cvv|cvc|2fa code|auth code|login code|one[- ]time pin)\s*(?:is\s*)?[:=]?\s*)\d{3,8}\b"),
    # FIX23-SEC: shapes that still rode through both lists — a
    # space-spelled key label in colon form ("private key: 0x…",
    # the FIX21 "private key is X" pattern cannot cross the
    # colon and the generic label wants private_key/private-key),
    # a seed/mnemonic phrase in "is" or "mnemonic phrase:" form
    # (only "seed phrase:"/"mnemonic:" were known), and framework
    # session cookies whose names carry no bare "session=" for
    # the cookie patterns to anchor on (Laravel/Flask/WordPress/
    # express:sess — only their digit runs were eaten, by the
    # phone pattern, leaving the cookie value usable).
    re.compile(r"(?i)(\b(?:secret|private|access|master|encryption|signing) key\s*[:=]\s*['\"]?)(?=[^\s]*\d)[^\s,'\";\\]{4,}"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])((?:seed|mnemonic)(?:[_\- ]?phrase)?\s*(?:is\s+|[:=]\s*))[a-z]+(?: [a-z]+){11,23}"),
    re.compile(r"(?i)((?:laravel_session|flask_session|wordpress_logged_in_[A-Za-z0-9]+|express:sess)\s*=)[^\s;,]+"),
    # FIX24-SEC: shapes that still rode through both lists —
    # Tailscale tskey- and Airtable pat…. keys, BIP32 extended
    # private keys (xprv…), Nostr nsec1…, Bitcoin WIF private
    # keys (5/K/L + 50-51 base58, no 0/O/I/l), and labelled
    # home codes (alarm/door/garage/safe/locker) in is/colon
    # form. The home-code value must be numeric/combination
    # shaped, so "alarm code is required" survives. Mirrored
    # in the other scrub list.
    re.compile(r"\btskey-(?:api|auth|client)-[A-Za-z0-9\-]{16,}\b"),
    re.compile(r"\bpat[A-Za-z0-9]{14}\.[0-9a-f]{64}\b"),
    re.compile(r"\b[xyzt]prv[1-9A-HJ-NP-Za-km-z]{100,}\b"),
    re.compile(r"\bnsec1[02-9ac-hj-np-z]{58,}\b"),
    re.compile(r"\b[5KL][1-9A-HJ-NP-Za-km-z]{50,51}\b"),
    re.compile(r"(?i)(\b(?:alarm|door|garage|gate|safe|locker)(?:[-_ ]?(?:code|combination))?\s*(?:is\s*)?[:=]\s*)\d[\d\-]{2,11}\b"),
    re.compile(r"(?i)(\b(?:alarm|door|garage|gate) code\s+is\s+)\d{3,8}\b"),
    re.compile(r"(?i)(\b(?:safe|locker) combination\s+(?:is\s+)?)\d[\d\-]{2,11}\b"),
    # FIX25-SEC: shapes that still rode through both lists — a
    # Wi-Fi/network/WPA/PSK key in is/colon/space form (only the
    # "wifi password" spelling was known), a bare OTP/2FA/
    # authenticator/ATM-pin code with no "is"/colon, pwd/passcode
    # in space form, a secret/security answer, plural backup/
    # recovery code lists, a space-spelled key label with no
    # colon/is ("private key 0x…"), and Bitbucket ATCTT, Meta
    # EAAG and Kaggle KGAT_ token prefixes. Values must still
    # look secret-shaped (a digit, or a numeric code) so "network
    # key is required", "otp is required" and "private key file"
    # survive. Mirrored in the other scrub list.
    re.compile(r"(?i)(\b(?:wi-?fi|wireless|network|wpa[23]?|preshared|pre-shared)[-_ ]?(?:key|passphrase|password)?\s*(?:is\s*)?[:=]\s*['\"]?)(?=[^\s]*\d)[^\s,'\";\\]{4,}"),
    re.compile(r"(?i)(\b(?:wi-?fi|wireless|network|wpa[23]?|preshared|pre-shared) key\s+(?:is\s+)?)(?=[^\s]*\d)[^\s]{4,}"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])((?:psk)\s*[:=]\s*['\"]?)(?=[^\s]*\d)[^\s,'\";\\]{4,}"),
    re.compile(r"(?i)(\b(?:otp|totp|2fa|authenticator code|atm pin)\s*(?:is\s*)?[:=]?\s*)\d{4,8}\b"),
    re.compile(r"(?i)(\b(?:pwd|passcode)\s+)(?=[^\s]*\d)[^\s]{4,}"),
    re.compile(r"(?i)(\b(?:secret|security) answer\s*[:=]\s*)[^\s]{3,}"),
    re.compile(r"(?i)(\b(?:secret|security) answer\s+(?:is\s+)?)(?=[^\s]*\d)[^\s]{3,}"),
    re.compile(r"(?i)(\b(?:backup|recovery) codes\s*(?:are\s*)?[:=]?\s*)(?:(?=[^\s,]*\d)[A-Za-z0-9][A-Za-z0-9\-]{3,})(?:[ ,]+(?=[^\s,]*\d)[A-Za-z0-9][A-Za-z0-9\-]{3,})*"),
    re.compile(r"(?i)(\b(?:secret|private|access|master|encryption|signing) key\s+)(?=[^\s]*\d)[^\s]{4,}"),
    re.compile(r"\bATCTT3xFfGN0[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bEAAG[A-Za-z0-9]{20,}"),
    re.compile(r"\bKGAT_[A-Za-z0-9]{20,}"),
    # FIX26-SEC: shapes that still rode through both lists — a
    # one-time code stated before its label ("483920 is your
    # OTP"), "your code is N" / "use code N to sign in" /
    # "confirmation code:" / "otp for login is N" forms, a
    # seed/recovery-words phrase (only seed/mnemonic phrase were
    # known), and device PIN labels (mpin, screen-lock/unlock/
    # Windows Hello pin). Numeric-code values only, so "your
    # code is ready" and "unlock code is required" survive.
    # Mirrored in the other scrub list.
    re.compile(r"(?i)\b\d{4,8}(?:\s+is your (?:otp|one[- ]time (?:code|pin|password)|verification code|login code|auth(?:entication)? code|security code|confirmation code)\b)"),
    re.compile(r"(?i)(\b(?:your|the) (?:otp|one[- ]time (?:code|pin|password)|verification code|login code|confirmation code|code) is\s*[:=]?\s*)\d{4,8}\b"),
    re.compile(r"(?i)(\buse code\s+)\d{4,8}(\s+to (?:sign in|log in|verify|confirm)\b)"),
    re.compile(r"(?i)(\bconfirmation code\s*(?:is\s*)?[:=]?\s*)\d{4,8}\b"),
    re.compile(r"(?i)(\b(?:otp|one[- ]time code) for (?:login|sign[- ]in|verification)\s+is\s*[:=]?\s*)\d{4,8}\b"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])((?:seed|recovery) words\s*(?:is\s+|[:=]\s*))[a-z]+(?: [a-z]+){11,23}"),
    re.compile(r"(?i)(\b(?:mpin|screen[- ]lock pin|unlock code|windows hello pin|phone pin)\s*(?:is\s*)?[:=]?\s*)\d{4,8}\b"),
    # FIX27-SEC: shapes that still rode through both lists — a
    # sign-in/signin/entry/ATM code and a UPI pin (the login/
    # device-code siblings), seed_words/mnemonic words in
    # underscore or mnemonic spelling (only "seed words" with a
    # space was known), invite/share link path tokens (the
    # /shared/ precedent), and a consumer/app/client/server/
    # service/account key label. Numeric-code values only, so
    # "sign-in code is required" and "entry code is required"
    # survive. Mirrored in the other scrub list.
    re.compile(r"(?i)(\b(?:sign[- ]?in|entry|atm) code\s*(?:is\s*)?[:=]?\s*)\d{4,8}\b"),
    re.compile(r"(?i)(\bupi pin\s*(?:is\s*)?[:=]?\s*)\d{4,8}\b"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])((?:seed|recovery|mnemonic)[_\- ]words\s*(?:is\s+|[:=]\s*))[a-z]+(?: [a-z]+){11,23}"),
    re.compile(r"(/(?:invite|share)/)[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])((?:consumer|app|client|server|service|account)[_\-]?key\s*[:=]\s*['\"]?)[^\s,'\";\\]{4,}"),
    # FIX28-SEC: shapes that still rode through both lists — an
    # mfa/totp/authentication/sms/whatsapp/email code (the
    # otp/authenticator-code siblings; only the colon form of
    # totp was known), a lock code (door/gate/alarm were known),
    # a session cookie in "is" form, recovery/security/license/
    # activation/product/serial key labels (consumer/app key
    # were known), and magic/reset/verify/auth link path tokens
    # (the invite/share precedent). Numeric-code / digit-bearing
    # values only, so "mfa code is required", "lock code is
    # required", "session cookie is required" and "recovery key
    # is stored safely" survive. Mirrored in the other scrub list.
    re.compile(r"(?i)(\b(?:mfa|totp|authentication|sms|whatsapp|email) code\s*(?:is\s*)?[:=]?\s*)\d{4,8}\b"),
    re.compile(r"(?i)(\block code\s*(?:is\s*)?[:=]?\s*)\d{3,8}\b"),
    re.compile(r"(?i)(\bsession cookie\s+(?:is\s+)?)(?=[^\s]*\d)[^\s,'\";\\]{4,}"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])((?:recovery|security|license|licence|activation|product|serial)[_\- ]key\s*(?:is\s*)?[:=]\s*['\"]?)[^\s,'\";\\]{4,}"),
    re.compile(r"(/(?:magic|reset|verify|auth)/)[A-Za-z0-9_\-]{16,}"),
    # FIX29-SEC: shapes that still rode through both lists — an
    # ssh/gpg/deploy key label (secret/private/access key were
    # known), a single-token seed-phrase/mnemonic value (only the
    # 12-word phrase was known), a backup/invite/gift-card/
    # voucher/coupon code in is/colon form, a pin code (pin alone
    # was known; the two-word label broke it), confirm/activate/
    # login/unsubscribe link path tokens (magic/reset/verify/auth
    # were known), a bare Authorization: value (only the Bearer/
    # Token-prefixed forms were known), and a mother's maiden
    # name. Digit-bearing / numeric values only (maiden name
    # excepted: the label is explicit, common non-values are
    # excluded), so "ssh key is required", "seed phrase is
    # stored safely", "invite code is required", "pin code is
    # required" and "authorization: required" survive. Mirrored
    # in the other scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])((?:ssh|gpg|pgp|deploy)[_\- ]key\s*(?:is\s*)?[:=]?\s*['\"]?)(?=[^\s]*\d)[^\s,'\";\\]{4,}"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])((?:seed|mnemonic)(?:[_\- ]?phrase)?\s*(?:is\s+|[:=]\s*))(?=[^\s]*\d)[^\s]{4,}"),
    re.compile(r"(?i)(\b(?:backup|invite|gift[_\- ]?card|voucher|coupon) code\s*(?:is\s*)?[:=]?\s*)(?=[^\s]*\d)[^\s]{4,}"),
    re.compile(r"(?i)(\bpin code\s*(?:is\s*)?[:=]?\s*)\d{3,8}\b"),
    re.compile(r"(/(?:confirm|activate|login|unsubscribe)/)[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?i)(authorization\s*:\s*)(?=[^\s]*\d)[^\s]{8,}"),
    re.compile(r"(?i)(\b(?:mother'?s\s+)?maiden name\s*(?:is\s*)?[:=]?\s*)(?!(?:required|stored|unknown|invalid)\b)[^\s]{3,}"),
    # FIX31-BACKEND: camelCase compound labels rode through both
    # lists — refreshToken=/dbPassword=/apiSecret=/otpSecret=
    # (the generic label wants a [_-] separator before the
    # secret word, and the space-form compounds want a space),
    # plus PKCE code_verifier / OAuth client_assertion /
    # device/user/activation code labels, which are credentials
    # under no recognised secret word. The suffix must end the
    # label, so tokenCount=/secretary=/passwordless= survive.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?[a-z][a-z0-9]{1,30}(?:password|passwd|passphrase|secret|token|credential)[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:code[_-]?verifier|client[_-]?assertion|saml[_-]?response|assertion|(?:device|user|activation|licen[cs]e|pairing|verification|recovery|backup|security|access|invite|auth|login|entry|lock|door|gate|alarm|garage)code|privatekeyhex|walletseed)[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    # FIX32-BACKEND: versioned/digit/hash-suffixed secret labels
    # rode through both lists — api_token_v2=, token2=,
    # authToken2=, password_hash= (the secret word must end the
    # label, so a version/hash suffix hid it), plus the
    # underscore spellings security_answer=/mother_maiden_name=
    # (only the space forms were known) and a bare credentials:
    # value. The suffix must be digits/a version/a hash word, so
    # tokenCount=/token_count=/secretary=/passwordless= survive.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9_-]{0,40}?)?(?:password|passwd|passphrase|secret|token|credential)(?:[_-]?(?:v?\d+|hash|digest))[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:security|secret)[_-]answer[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:mother[_-])?maiden[_-]name[\"']?\s*[:=]\s*[\"']?)(?!(?:required|stored|unknown|invalid)\b)[^\s,'\";\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?credentials?[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    # FIX33-BACKEND: credential-link / key-compound labels rode
    # through both lists — signed_url=/magic_link=/reset_url=
    # (the approval tray key list knew signed/magic/reset; the
    # text lists did not), db_pass=/user_pass= (only the bare
    # pass= form was known), service_account_key=/auth_key=/
    # merchant_key=/salt_key=/root_key= and vendor *_key labels,
    # keypair/passkey/kubeconfig/pepper/pattern_lock/sim_puk, a
    # bare seed= with a credential-shaped value, and smtp/ftp/
    # amqp URLs (database_url twins). Identifiers (account_id,
    # client_id, credential_id) and ordinary *_key bookkeeping
    # (sort_key, cache_key, primary_key) stay readable.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:signed|presigned|share|download|reset|verify|verification|invite|login|auth|magic|private|secret|temporary|temp)[_-]?(?:url|link|uri)[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?[a-z][a-z0-9]{0,30}[_-]pass[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:service[_-]?account|storage[_-]?account|storage|auth|merchant|salt|checksum|root|biometric|fingerprint|hardware|fido|webauthn|authenticator|stripe|sendgrid|cosmos|gcp|azure|twilio|razorpay|paytm|id)[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?access[_-]?key[_-]?id[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:key[_-]?pair|passkey|kubeconfig|pepper|pattern[_-]?lock|sim[_-]?puk|connection[_-]?uri|mongodb[_-]?uri|(?:smtp|ftp|amqp)[_-]?url)[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:recovery|backup|master|wallet)[_-]?seed[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?seed[\"']?\s*[:=]\s*[\"']?)(?=[^\s,'\";\\]*\d)(?=[^\s,'\";\\]*[A-Za-z])[^\s,'\";\\]{12,}([\"']?)"),
    # FIX33-BACKEND: a multi-segment prefix hid the secret
    # suffix — twilio_auth_token=/access_token_secret=/
    # service_account_token=/apple_id_password=/2fa_secret=
    # rode through (the generic label allows one prefix
    # segment, the camelCase form no separator). The suffix
    # must end the label, so token_count=/secretary= survive.
    # A *_salt label is the same shape (encryption_salt=).
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?[a-z0-9][a-z0-9_-]{0,40}?[_-](?:password|passwd|passphrase|secret|token|credential|salt)[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    # FIX33-D: shapes that still rode through both lists — a
    # license/activation/product/serial/recovery/security/
    # consumer/app/client/server/service/account key in space
    # or "is" form (only colon/equals were known, and the
    # secret/private/access space form did not cover these
    # labels), and base/id/value/hex-suffixed secret labels
    # (secret_key_base=, api_key_id=, token_value= — the
    # version/hash suffix precedent). Digit-bearing values
    # only for the space form, so "license key is required"
    # and "product key features" survive; public_key= is not
    # a secret and stays.
    re.compile(r"(?i)(\b(?:licen[cs]e|activation|product|serial|recovery|security|consumer|app|client|server|service|account) key\s+(?:is\s+)?)(?=[^\s]*\d)[^\s]{4,}"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9_-]{0,40}?)?(?:(?:secret|api|access|private|signing|encryption|master)[_-]?key|password|passwd|passphrase|secret|token|credential)[_-](?:base|id|value|hex)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    # FIX34-BACKEND: financial/identity labels, *_key and
    # *_code compounds and auth-header labels rode through both
    # lists while the tray/workflows key checks knew several
    # (cvv/card_number/iban/ssn/aadhaar in dict form, hmac_key
    # in bundle form) — the labelled-text form leaked them, and
    # quoted license_key=/mnemonic=/seed_phrase= hid behind the
    # quote before the colon. Token-scheme and Digest-response
    # values are the Bearer/Basic twins. Ordinary bookkeeping
    # (sort_key, cache_key, primary_key, account_id,
    # status_code, token_count, public_key) stays readable:
    # only the credential compounds match.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:cvv|cvc|card[_-]?number|credit[_-]?card|debit[_-]?card|iban|swift[_-]?code|routing[_-]?number|account[_-]?number|ssn|aadhaar|pan[_-]?number|passport[_-]?number)[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:hmac|license|licence|activation|serial|product|cd|steam|firebase|supabase|restricted|pre[_-]?shared|wep|wpa|network|vpn|wireguard|openvpn|cert|tls|ssl|decryption|vault|kms|data|saml)[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?private[_-]?key[_-]?pem[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:pin|unlock|door|gate|safe|lock|alarm|garage|locker|vault|keypad)[_-]code[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:jwt|bearer|authorization|proxy[_-]?authorization|auth[_-]?header|cookie[_-]?header|set[_-]?cookie)[\"']?\s*[:=]\s*[\"']?)(?=[^\s,'\";\\]*\d)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:mnemonic|seed[_-]?phrase|recovery[_-]?phrase|private[_-]?seed|xprv|gcp[_-]?service[_-]?account)[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?psk[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(\bToken\s+)(?=[^\s]*\d)[^\s]{8,}"),
    re.compile(r"(?i)(\bDigest\b[^\n]*?\bresponse\s*=\s*\"?)[0-9a-f]{16,}"),
    # FIX34-D: shapes that still rode through both lists —
    # credential *_key prefixes the vendor list did not name
    # (session_key=/cookie_key=/jwt_key=/hmac_key=/aes_key=/
    # vault_key=/kms_key=/backup_key=/device_key=/admin_key=/
    # deployment_key=/unlock_key=/tenant_key=/database_key=),
    # text/data/string/material-suffixed secret labels
    # (password_text=/secret_data=/token_string=/
    # secret_material=/key_material= — the base/id/value/hex
    # suffix precedent), a pass phrase in is/colon form (only
    # the one-word passphrase was known), and conn_str /
    # connection_string values (the connection_uri precedent;
    # the whole value is credential-bearing). Ordinary *_key
    # bookkeeping (sort_key/cache_key/primary_key/public_key)
    # and "pass phrase is required" survive. Mirrored in the
    # other scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:session|cookie|jwt|hmac|aes|rsa|vault|kms|backup|device|admin|deployment|unlock|tenant|database)[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9_-]{0,40}?)?(?:(?:secret|api|access|private|signing|encryption|master)[_-]?key|password|passwd|passphrase|secret|token|credential)[_-](?:text|data|string|material|content)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?key[_-]?material[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(\bpass[_\- ]phrase\s*(?:is\s*)?[:=]?\s*['\"]?)(?=[^\s]*\d)[^\s,'\";\\]{4,}"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:conn[_-]?str|connection[_-]?string)[\"']?\s*[:=]\s*[\"']?)[^\s'\"]{4,}([\"']?)"),
    # FIX35-BACKEND: parity gaps in the FIX34 class — reset_code/
    # cvv2/cvc2, card_expiry/bank_account/ifsc/sort/bic/routing
    # codes, quoted wifi/account/service/consumer/client/app/
    # vendor *_key labels (the older consumer/app pattern had no
    # quoted-label form, so JSON hid them), database/redis/jdbc/
    # mongodb/postgres/mysql URLs (smtp/ftp/amqp twins; tray and
    # workflows knew them, text did not), bare csrf/xsrf
    # (workflows knew), identity labels (voter/driving-licence/
    # ration/tax/gstin/pan-card/aadhaar-number/dob), framework
    # session cookies (django/laravel/jsessionid), and a bare
    # Authorization: Digest value (response= twin). Ordinary
    # sort_key/cache_key/status_code/account_id/public_key stay
    # readable. Mirrored in the other scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:reset[_-]?code|cvv2|cvc2|card[_-]?expiry|bank[_-]?account|ifsc[_-]?code|sort[_-]?code|bic[_-]?code|routing[_-]?code)[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:wifi|account|service|consumer|client|app|application|developer|partner|vendor|terminal|pos|storage|twilio|mailgun|razorpay|backup|recovery)[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:database|redis|jdbc|mongodb|postgres|postgresql|mysql|mariadb)[_-]?(?:url|uri)[\"']?\s*[:=]\s*[\"']?)[^\s'\"]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:csrf|xsrf)[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:voter[_-]?id|driving[_-]?licen[cs]e|licen[cs]e[_-]?number|ration[_-]?card|tax[_-]?id|gstin|pan[_-]?card|aadha+r[_-]?number|uid[_-]?number|date[_-]?of[_-]?birth|dob)[\"']?\s*[:=]\s*[\"']?)[^\s,'\";\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])((?:(?:django|laravel|rails|express)[_-]session|jsessionid|asp\.net[_-]?sessionid)\s*=)[^\s;,]+"),
    re.compile(r"(?i)(authorization\s*:\s*digest\s+)(?=[^\s]*\d)[^\s]{8,}"),
    # FIX35-D: shapes that still rode through both lists — a
    # 2fa_code (the digit-led label broke the code compounds),
    # an unlock_pattern (pattern_lock was known,
    # the unlock twin was not), vendor/host *_key prefixes the
    # lists did not name (openai_key=/anthropic_key=/
    # mailgun_key=/fcm_server_key=/apns_key=/vapid_key=/
    # host_key=/node_key=/cluster_key=/instance_key=/
    # machine_key=), a github_pat, an snmp_community, a
    # kerberos_keytab, a discord_webhook URL (webhook_url was
    # known; the vendor-prefixed twin was not), and value-
    # bearing *_code labels (license_code=/activation_code=/
    # product_code=/serial_code=/gift_card_code=/
    # voucher_code=/coupon_code=). Ordinary bookkeeping
    # (sort_key/cache_key/primary_key/public_key/status_code/
    # token_count/promo_code) survives. Mirrored in the other
    # scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:2fa|mfa|totp|otp)[_-]?code[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?unlock[_-]?pattern[\"']?\s*[:=]\s*[\"']?)(?=[^\s,'\"\\]*\d)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:openai|anthropic|mailgun|fcm[_-]?server|apns|vapid|host|node|cluster|instance|machine)[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:pat|snmp[_-]?community|kerberos[_-]?keytab)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?webhook[\"']?\s*[:=]\s*[\"']?)[^\s'\"]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:license|licence|activation|product|serial|gift[_-]?card|voucher|coupon)[_-]?code[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    # FIX36-BACKEND: parity gaps in the FIX35 class — ssh/gpg/pgp
    # and paypal/mailchimp/gemini/grok/deepseek/provisioning/
    # enrollment *_key (dict scrubbers knew ssh/gpg/pgp, text did
    # not), puk/confirmation/invite/login/signin/one-time codes
    # and plural backup/recovery codes, mongo/ldap URLs,
    # mnemonic_phrase, identity labels (ssn/social-security/
    # aadhaar-card/iban-number/card_cvv/national_id/gst_number/
    # bare ifsc/security_answer/maiden_name), credential-file/
    # aws_credentials/keystore/gift_card/serial_key/pass_code,
    # and a bare three-part JWT (eyJ...). Ordinary sort_key/
    # cache_key/status_code/account_id/public_key stay readable.
    # Mirrored in the other scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:ssh|gpg|pgp|paypal|mailchimp|gemini|grok|deepseek|provisioning|enrollment)[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:puk|confirmation|invite|login|signin|sign[_-]?in|one[_-]?time)[_-]?code[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:backup|recovery)[_-]?codes[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:mongo|ldap)[_-]?(?:url|uri)[\"']?\s*[:=]\s*[\"']?)[^\s'\"]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?mnemonic[_-]?phrase[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:ssn[_-]?number|social[_-]?security(?:[_-]?number)?|aadha+r[_-]?card|iban[_-]?number|card[_-]?cvv|national[_-]?id|gst[_-]?number|bank[_-]?ifsc|ifsc|security[_-]?answer|(?:mother[_-]?)?maiden[_-]?name)[\"']?\s*[:=]\s*[\"']?)(?!(?:required|stored|unknown|invalid)\b)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:credentials?[_-]?file|aws[_-]?credentials|keystore|gift[_-]?card|serial[_-]?key|pass[_-]?code|certificate[_-]?key|key[_-]?file|security[_-]?question|salt[_-]?value)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
    # FIX36-D: shapes that still rode through both lists — AI
    # provider *_key prefixes the lists did not name (gemini_key=/
    # groq_key=/mistral_key=/cohere_key=/deepseek_key=/
    # perplexity_key=/xai_key=/openrouter_key=/huggingface_key=/
    # replicate_key=/elevenlabs_key= — openai/anthropic were
    # known), disk-encryption keys (bitlocker_key=/filevault_key=/
    # luks_key=/volume_key=), a puk_code (sim_puk was known), a
    # tacacs_key (snmp_community was known), and hotspot/wifi
    # code labels. Ordinary bookkeeping (sort_key/cache_key/
    # primary_key/public_key/status_code/token_count/promo_code)
    # survives. Mirrored in the other scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:gemini|groq|mistral|cohere|deepseek|perplexity|xai|openrouter|huggingface|replicate|elevenlabs|bitlocker|filevault|luks|volume|tacacs|hotspot)[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:puk|wifi|wi-fi|hotspot)[_-]?code[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # FIX37-BACKEND: parity gaps in the FIX36 class —
    # mnemonic_words and *_seed/seed_backup (mnemonic_phrase/
    # seed_phrase were known), otp_value/authenticator_code and
    # puk2/pin2 (otp_code/puk_code were known), safe_combination/
    # combination_code, oauth/authorization/grant/device/user
    # codes and sms/whatsapp/telegram/signal codes (login_code
    # was known), api_credentials, secret_question/hint_answer/
    # recovery_answer (security_answer was known),
    # bank_account_number/acct_number/passport_no/voter_card/
    # birth_date (bank_account/passport_number were known),
    # conn_string/db_url (connection_string/database_url were
    # known) and wrapping/emergency/registration/cloudflare/
    # heroku/render *_key plus key_material/paper_key. Ordinary
    # sort_key/cache_key/status_code/account_id/public_key/
    # promo_code stay readable; maiden_name=required
    # survives again (the FIX36 identity pattern dropped the
    # required/stored guard the earlier pattern had).
    # Mirrored in the other scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:mnemonic[_-]?words|(?:signing|encryption|ledger|trezor|bip39|wallet|master|private|recovery|backup)[_-]?seed|seed[_-]?backup)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:otp[_-]?value|authenticator[_-]?code|puk2|pin2)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:safe[_-]?combination|combination[_-]?code)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:oauth|authorization|grant|device|user|sms|whatsapp|telegram|signal)[_-]?code[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:api[_-]?credentials|secret[_-]?question|hint[_-]?answer|recovery[_-]?answer)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:bank[_-]?account[_-]?number|acct[_-]?number|passport[_-]?no|voter[_-]?card|birth[_-]?date)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:conn[_-]?string|db[_-]?(?:url|uri))[\"']?\s*[:=]\s*[\"']?)[^\s'\"]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:wrapping|emergency|registration|cloudflare|heroku|render)[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:key[_-]?material|paper[_-]?key)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # FIX37-D: shapes that still rode through both lists — a
    # service_role_key (supabase_service_role_key=), a *_pat
    # whose prefix is multi-segment (azure_devops_pat=; the
    # one-segment github_pat was known), totp/otp seed labels
    # (the seed_phrase/private_seed twins), a dsn/dsn_url
    # (connection_string was known), mac/registration *_key,
    # and a *_seed wallet label (metamask_seed=). Ordinary
    # bookkeeping (sort_key/cache_key/primary_key/public_key/
    # status_code/token_count/promo_code/seed_count) survives.
    # Mirrored in the other scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9_-]{0,40}?)?(?:service[_-]?role|mac|registration)[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?[a-z][a-z0-9_-]{0,40}?[_-]pat[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:(?:totp|otp|mfa|2fa|authenticator|wallet|metamask|recovery|master)[_-]?seed|dsn(?:[_-]?(?:url|uri))?)[\"']?\s*[:=]\s*[\"']?)[^\s'\"]{4,}([\"']?)"),
    # FIX38-BACKEND: parity gaps in the FIX37 class —
    # passphrase_hint (secret_question/hint_answer were known),
    # drivers/driver licence and dl/vat/ein/tax-id numbers
    # (passport_no/gst_number were known), cvv_number and mpin
    # (card_cvv/pin2 were known), session/cookie/auth/bearer/
    # totp/auth-code *_value (otp_value was known), card-number
    # *_value and credit/debit_card_no (card_number was known),
    # biometric/fingerprint/face templates, voice_print and
    # retina_scan, dob_value (birth_date was known),
    # license_key_value (license_key was known), kerberos_keytab
    # (keystore was known) and private_value. Ordinary
    # sort_key/cache_key/status_code/account_id/public_key/
    # promo_code/author_value stay readable.
    # Mirrored in the other scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:passphrase[_-]?hint|drivers?[_-]?licen[cs]e|dl[_-]?number|vat[_-]?number|ein[_-]?number|tax[_-]?id[_-]?number|cvv[_-]?number|mpin|(?:session|cookie|auth|bearer|totp|private)[_-]?value|auth[_-]?code[_-]?value|card[_-]?number[_-]?value|(?:credit|debit)[_-]?card[_-]?no|(?:biometric|fingerprint|face)[_-]?template|voice[_-]?print|retina[_-]?scan|dob[_-]?value|license[_-]?key[_-]?value|kerberos[_-]?keytab)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # FIX38-D: shapes that still rode through both lists — AI/
    # media provider *_key prefixes the lists did not name
    # (nvidia_key=/bedrock_key=/vertex_key=/together_key=/
    # fireworks_key=/cerebras_key=/fal_key=/runway_key=/
    # assemblyai_key=/deepgram_key= — openai/anthropic/gemini/
    # groq were known), network-auth keys (radius_key=/
    # kerberos_key=/ldap_key=/oidc_key=/oauth_key=/ipsec_key=),
    # a totp_uri/otpauth_url (the URI carries the TOTP secret),
    # multi-segment seed-phrase labels (metamask_seed_phrase=/
    # wallet_seed_phrase=/crypto_seed=/bip39_mnemonic=), a
    # rabbitmq_url (the amqp_url twin), card_cvc/gift_card_pin
    # (card_cvv/cvv2 were known), and text-suffixed *_key
    # compounds (license_key_text= — the secret_text precedent).
    # Ordinary bookkeeping (sort_key/cache_key/primary_key/
    # public_key/status_code/token_count/promo_code) survives.
    # Mirrored in the other scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:nvidia|bedrock|vertex|together|fireworks|cerebras|sambanova|novita|deepinfra|hyperbolic|lambda|modal|runpod|vast|linode|vultr|digitalocean|hetzner|ovh|scaleway|alibaba|baidu|tencent|moonshot|zhipu|minimax|stepfun|qwen|glm|kimi|fal|runway|pika|luma|kling|hailuo|suno|udio|assemblyai|deepgram|gladia|cartesia|radius|kerberos|ldap|oidc|oauth|pkce|mtls|ipsec|ike|s3|gcs|blob|queue|table|firestore|anon|live|prod|production|staging|sandbox|origin|epic|gog|der|bigquery)[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:totp[_-]?(?:uri|url)|otpauth[_-]?(?:url|uri)|provisioning[_-]?uri|rabbitmq[_-]?(?:url|uri)|connection[_-]?str)[\"']?\s*[:=]\s*[\"']?)[^\s'\"]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:(?:[a-z][a-z0-9_-]{0,40}?)?(?:seed[_-]?phrase|seed[_-]?words|recovery[_-]?words|mnemonic)|crypto[_-]?seed|bip39[_-]?mnemonic)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:card[_-]?cvc|gift[_-]?card[_-]?(?:number|pin)|iban[_-]?code|swift[_-]?bic)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:licen[cs]e|activation|product|serial|recovery|security|consumer|app|client|server|service|account|api|access|private|signing|encryption|master|secret)[_-]?key[_-](?:text|data|string|material|content|value|hex)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    # FIX39-BACKEND: parity gaps in the FIX38 class — the *_no
    # spelling of identity/financial numbers (aadhaar_no/pan_no/
    # ssn_no/bank_account_no/account_no/routing_no/iban_no;
    # passport_no/credit_card_no were known), cvv_code/cvc_code
    # (cvv_number/card_cvc were known), secret_question_answer,
    # session_id_value/cookie_id, biometric identifiers
    # (fingerprint_id/face_id_data/iris_scan/palm_print/
    # biometric_data; templates/voice_print were known),
    # medical/insurance/policy/imei/sim numbers,
    # seed_phrase_value/license_key_code (the *_value/_code
    # suffix broke the known labels), subscription_key,
    # password_hash_value and a bare passport label. Ordinary
    # sort_key/cache_key/status_code/account_id/policy_id/
    # passport_type/insurance_type stay readable.
    # Mirrored in the other scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:aadha+r[_-]?no|pan[_-]?no|ssn[_-]?no|social[_-]?security[_-]?no|bank[_-]?account[_-]?no|account[_-]?no|routing[_-]?no|iban[_-]?no|ration[_-]?card[_-]?no|driving[_-]?licen[cs]e[_-]?no|medical[_-]?record[_-]?no|insurance[_-]?no|policy[_-]?no|imei[_-]?no|sim[_-]?no|cvv[_-]?code|cvc[_-]?code|secret[_-]?question[_-]?answer|session[_-]?id[_-]?value|cookie[_-]?id|fingerprint[_-]?id|face[_-]?id[_-]?data|iris[_-]?scan|palm[_-]?print|biometric[_-]?data|health[_-]?id|seed[_-]?phrase[_-]?value|license[_-]?key[_-]?code|subscription[_-]?key|password[_-]?hash[_-]?value|passport|psk)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # FIX39-D: shapes that still rode through both lists —
    # search/vector/image provider *_key prefixes the lists did
    # not name (stability_key=/heygen_key=/tavily_key=/exa_key=/
    # serper_key=/brave_key=/jina_key=/voyage_key=/pinecone_key=/
    # weaviate_key=/qdrant_key=/aws_key=) and scratch_codes=
    # (the backup_codes/recovery_codes twin). Ordinary
    # bookkeeping (sort_key/cache_key/primary_key/public_key/
    # status_code/token_count/promo_code/client_id) survives.
    # Mirrored in the other scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:stability|heygen|tavily|exa|serper|brave|jina|voyage|pinecone|weaviate|qdrant|aws)[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?scratch[_-]?codes?[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    # FIX40-BACKEND: the *_number spelling of the FIX39 *_no
    # identity/financial numbers rode through both lists
    # (medical_record_number/policy_number/imei_number/
    # credit_card_number; account_number/card_number were
    # known), plus epf/uan/pf/esi/tan/cin/din/transit/aba/
    # cheque/loan/mortgage/pension/atm numbers, pin/otp/mpin/
    # cvc numbers, beneficiary/wallet/bitcoin/ethereum
    # accounts+addresses, gift/redeem/redemption codes,
    # backup/challenge answers, biometric hash/embedding/
    # data forms, health/insurance cards, workspace/project/
    # organisation/team/user/customer/seller/buyer/admin/
    # tenant *_key, coin *_seed and psk_value. Ordinary
    # order/invoice/ticket/room/page/version/model numbers,
    # account_id/policy_id and promo/product/referral codes
    # stay readable. Mirrored in the other scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:ration[_-]?card[_-]?number|driving[_-]?licen[cs]e[_-]?number|medical[_-]?record[_-]?number|insurance[_-]?number|policy[_-]?number|imei[_-]?number|sim[_-]?number|(?:credit|debit)[_-]?card[_-]?number|voter(?:[_-]?id)?[_-]?number|(?:epf|uan|pf|esi|tan|cin|din|transit|aba|cheque|check|loan|mortgage|pension|atm|pin|otp|mpin|cvc|gstin|totp)[_-]?number|(?:beneficiary|sender|receiver)[_-]?account|(?:wallet|bitcoin|ethereum)[_-]?address|(?:gift|redeem|redemption)[_-]?code|(?:backup|challenge)[_-]?answer|fingerprint[_-]?hash|(?:face|voice)[_-]?embedding|(?:iris|palm|gait|dna|genome)[_-]?data|(?:health|insurance)[_-]?card|(?:workspace|project|organization|organisation|team|user|customer|seller|buyer|admin|tenant)[_-]?key|(?:bitcoin|ethereum|solana)[_-]?seed|psk[_-]?value)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # FIX40-D: dev/platform *_key prefixes the lists did not
    # name (clerk_key=/discord_key=/telegram_key=/slack_key=/
    # github_key=/gitlab_key=/docker_key=/npm_key=/pypi_key=/
    # vercel_key=/netlify_key=/sentry_key=/datadog_key=/
    # mongodb_key=/redis_key=/csrf_key=/otp_key=/totp_key=/
    # wallet_key=/hf_key=/ollama_key=/lmstudio_key=/
    # sagemaker_key=/ec2_key=/rds_key=/dynamo_key=/
    # snowflake_key=/databricks_key=/kafka_key=/rabbitmq_key=/
    # elastic_key=/solr_key=/algolia_key=/typesense_key=/
    # meilisearch_key=/chroma_key=/faiss_key=/milvus_key=/
    # lancedb_key=/turso_key=/planetscale_key=/neon_key=/
    # railway_key=/fly_key=/deno_key=/bun_key=). Ordinary
    # bookkeeping (sort_key/cache_key/primary_key/public_key/
    # monkey=/donkey=/hockey=) survives.
    # Mirrored in the other scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9]{0,20}[_-])?(?:clerk|discord|telegram|slack|github|gitlab|docker|npm|pypi|vercel|netlify|sentry|datadog|mongodb|redis|csrf|otp|totp|wallet|hf|ollama|lmstudio|sagemaker|ec2|rds|dynamo|snowflake|databricks|kafka|rabbitmq|elastic|solr|algolia|typesense|meilisearch|chroma|faiss|milvus|lancedb|turso|planetscale|neon|railway|fly|deno|bun)[_-]?key[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{4,}([\"']?)"),
    # FIX41-C: session/hash/fingerprint/device/vehicle
    # credential labels rode through both lists —
    # user_session=/auth_session=/login_session= (session=
    # was known, the compound was not), api_hash=/
    # session_hash=/face_hash=/voice_hash= (password_hash
    # and fingerprint_hash were known), device/browser/
    # canvas_fingerprint, bare puk=/imei=/imsi= (their
    # _number/_code compounds were known), mac_address=/
    # device_serial= and vin/chassis/engine/vehicle_number
    # + license_plate. Ordinary order/invoice/ticket/
    # booking/tracking/reference numbers, order_id/
    # customer_id/account_id and sort_key/cache_key stay
    # readable. Mirrored in the other scrub list.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:(?:user|auth|login|admin|account)[_-]?session|(?:api|session|face|voice|biometric|device)[_-]?hash|(?:device|browser|canvas)[_-]?fingerprint|puk|imei|imsi|mac[_-]?address|device[_-]?serial|(?:vin|chassis|engine|vehicle)[_-]?number|licen[cs]e[_-]?plate)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # FIX42-C: parity gaps the dict scrubbers (tray/undo/
    # workflows) already knew but both text lists did not —
    # *_credentials compounds (database_credentials=; bare
    # credentials/api_credentials were known), credential
    # *_hash compounds (otp_hash=/token_hash=; password_hash
    # was known), *_value suffixes on known labels
    # (credentials_value=/csrf_value=/jwt_value=/
    # session_cookie_value=/pin_code_value=), and identity
    # compounds (aadhaar_card_number=/pan_card_number=/
    # voter_card_number=/green_card_number=/
    # social_security_card=/national_insurance_number=/
    # insurance_policy_number=/card_expiry_date=/
    # bank_ifsc_code=/passport_expiry=/passport_number_value=/
    # account_number_value=/license_number_value=/
    # date_of_birth_value=/driving_license_number_value=).
    # Ordinary content_hash/file_hash/checksum, order_number,
    # tracking_number, customer_id/employee_id and
    # sort_key/cache_key stay readable. Mirrored exactly.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:[a-z][a-z0-9_-]{0,40}?[_-])?credentials(?:[_-]value)?[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:otp|totp|mfa|auth|token|pin|passcode|client|credential|secret|recovery|verification)[_-]?hash(?:[_-]value)?[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:session[_-]?cookie|csrf|xsrf|jwt|signature|pin[_-]?code)[_-]?value[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:aadha+r[_-]?card[_-]?number|pan[_-]?card[_-]?number|voter[_-]?card[_-]?number|green[_-]?card[_-]?number|social[_-]?security[_-]?card|national[_-]?insurance[_-]?number|insurance[_-]?policy[_-]?number|card[_-]?expiry[_-]?date|bank[_-]?ifsc[_-]?code|passport[_-]?expiry|passport[_-]?number[_-]?value|account[_-]?number[_-]?value|licen[cs]e[_-]?number[_-]?value|date[_-]?of[_-]?birth[_-]?value|driving[_-]?licen[cs]e[_-]?number[_-]?value|(?:cert|private|key|tls|ssl)[_-]?pem|pem)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # FIX43-B: credential/identity labels every dict scrubber
    # knew (or plainly names a secret) rode through both text
    # lists — bare salt=, entry/atm/tpin/epin codes, seed/
    # mnemonic *_value, keystore file/alias, kms_key_id,
    # auth_id, provisioning_uri, service_role/server/consumer/
    # client/storage/merchant/subscription/wrapping/emergency/
    # registration/decryption/vault *_key, *_pat compounds,
    # scratch_codes, (client_)assertion, activation_code,
    # code_verifier, saml_response, recovery_words, database/
    # db/user/admin/login/account/wifi *_pass, and identity/
    # biometric compounds (aadhaar_uid, passport_id, health/
    # insurance card numbers, ifsc/sort code values,
    # serial_number, iccid, imsi_code, sim_serial, esim_id,
    # claim_number, patient/medical id,
    # face/touch/biometric id, fingerprint/retina/voice/iris
    # data, screen_lock). Ordinary sort_key/cache_key/
    # public_key/monkey, status/promo codes, order/tracking
    # numbers, customer_id/account_id, content_hash stay
    # readable. Mirrored exactly.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:salt|entry[_-]?code|atm[_-]?code|tpin|epin|phone[_-]?pin[_-]?code|(?:seed|mnemonic|totp[_-]?seed)[_-]?value|keystore[_-]?(?:file|alias)|kms[_-]?key[_-]?id|auth[_-]?id|provisioning[_-]?uri|(?:service[_-]?role|server|consumer|client|storage|merchant|subscription|wrapping|emergency|registration|decryption|vault|cloudflare|heroku|render)[_-]?key|[a-z][a-z0-9]{0,20}[_-]pat|scratch[_-]?codes?|(?:client[_-]?)?assertion|activation[_-]?code|code[_-]?verifier|saml[_-]?response|recovery[_-]?words|(?:database|db|user|admin|login|account|wifi|wi[_-]?fi)[_-]?pass)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:aadha+r[_-]?uid|passport[_-]?id|(?:health|insurance)[_-]?card[_-]?number|(?:ifsc|sort)[_-]?code[_-]?value|serial[_-]?number|iccid|imsi[_-]?code|sim[_-]?serial|esim[_-]?id|claim[_-]?number|(?:patient|medical)[_-]?id(?:[_-]?value)?|(?:face|touch|biometric)[_-]?id|(?:fingerprint|retina|voice|iris)[_-]?data|screen[_-]?lock)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # FIX44-B: labels one scrubber knew and another leaked
    # (fingerprint/medical_record/pem_file/face_template/
    # vehicle_number/credit_card/door codes/magic_link/
    # tax_id/vat_number/security_question/deploy/anon/
    # payment keys/bare pat/signing_certificate).
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:fingerprint|medical[_-]?record|pem[_-]?file|iccid[_-]?number|face[_-]?template|vehicle[_-]?number|(?:credit|debit)[_-]?card|(?:gate|safe|vault|alarm|garage|access|security|confirmation|invite|coupon|voucher|one[_-]?time|backup)[_-]?code|magic[_-]?link|tax[_-]?id|vat[_-]?number|security[_-]?question|gcp[_-]?service[_-]?account|amqp[_-]?url|(?:deploy|anon|payment)[_-]?key|pat|signing[_-]?certificate)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # FIX45-B: saml_assertion/bluetooth_key leaked in text,
    # driver_license/ration_card/cin_number/bitcoin_address/
    # presigned_url/signed_url/login_code/2fa_code leaked in
    # replay — parity across every scrubber.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:saml[_-]?assertion|bluetooth[_-]?key|driver[_-]?licen[cs]e|ration[_-]?card|cin[_-]?number|bitcoin[_-]?address|presigned[_-]?url|signed[_-]?url|login[_-]?code|2fa[_-]?code|two[_-]?factor[_-]?code)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # FIX46-B: bare aadhar (the common spelling; aadhaar was
    # known), bare biometric, voiceprint and social_security
    # leaked in text while replay/undo/export scrubbed some.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:aadhar|biometric|voice[_-]?print|social[_-]?security)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # FIX47-B: bare pan/licence/upi_id/retina and
    # idempotency_key leaked in text while dict
    # scrubbers knew pan_number/driving_licence/
    # iris_scan/idempotency_key. Mirrored exactly.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:pan|licence|upi[_-]?id|retina|idempotency[_-]?key|cin|dna|health[_-]?record|diagnosis|prescription)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # FIX48-B: license (US spelling), bare upi/iris, Indian
    # tan/uan/esic/pf ids and blood_group leaked in text
    # while licence/upi_id/iris_scan/pan were scrubbed.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:license|upi(?:[_-]?id)?|iris|tan|uan|esic|pf[_-]?number|blood[_-]?group)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # FIX49-B: bare epf/pf/gst/din/voter and
    # registration_number/chassis/device_id/ip_address
    # leaked while pf_number/gstin/cin/voter_id/
    # vehicle_number/mac_address were scrubbed.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:epf|pf|gst|din|voter|registration[_-]?number|chassis|device[_-]?id|ip[_-]?address)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # FIX50-B: vin/mac (replay segments), pran/abha/tin
    # (uan/tan/health-id twins) and voice_id (face_id twin)
    # leaked in text while chassis/mac_address/uan/tan/
    # health_id/face_id were scrubbed.
    re.compile(r"(?i)(?<![A-Za-z0-9_])([\"']?(?:vin|mac|pran(?:[_-]?number)?|abha(?:[_-]?number)?|tin(?:[_-]?number)?|voice[_-]?id)[\"']?\s*[:=]\s*[\"']?)[^\s,'\"\\]{3,}([\"']?)"),
    # P51B8-C: shapes that still rode through both lists —
    # Neon napi_, Cloudflare cfut_/cfoat_ (cfat_ was known),
    # Square EAAA, DigitalOcean Spaces DO00, Alibaba LTAI and
    # Tencent AKID access-key ids (the AKIA twin), the
    # telegram bot<id>: token form (the bare id: form was
    # known), a dash/arrow label separator ("password -
    # hunter2…"), recovery/backup phrase in "is" form (seed
    # phrase was known), a bare key: label with a long
    # digit-bearing value, a long ?auth= value, and the PII
    # shapes the PII list knew but the error scrub did not
    # (grouped/continuous card, Indian PAN, grouped
    # Aadhaar). Digit-bearing/long values only, so
    # "password - required", "key: theme" and ordinary
    # dates/ids survive. Mirrored exactly.
    re.compile(r"\bnapi_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bcf(?:ut|oat)_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bEAAA(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{30,}"),
    re.compile(r"\bDO00[A-Z0-9]{16,}"),
    re.compile(r"\bLTAI[A-Za-z0-9]{12,}"),
    re.compile(r"\bAKID[A-Za-z0-9]{16,}"),
    re.compile(r"\bbot\d{8,10}:AA[A-Za-z0-9_\-]{30,}"),
    re.compile(r"\bEAA(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{30,}"),
    # P51B10-E: bare shapes that still rode through both
    # lists — Razorpay rzp_live/test, WooCommerce ck/cs
    # consumer key/secret, Paddle pdl_*_apikey, Sentry
    # sntryu/sntrys auth tokens and the FCM server key
    # (AAAA…:APA91b…). Mirrored exactly.
    re.compile(r"\brzp_(?:live|test)_[A-Za-z0-9]{10,}"),
    re.compile(r"\b(?:ck|cs)_(?:live|test)_[A-Za-z0-9]{16,}"),
    re.compile(r"\bpdl_(?:live|sdbx)_apikey_[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bsntry[us]_[A-Za-z0-9_\-]{32,}"),
    re.compile(r"\bAAAA[A-Za-z0-9_\-]{7}:APA91b[A-Za-z0-9_\-]{20,}"),
    # P51B11-E: bare shapes that still rode through both
    # lists — Checkout.com sk_sbox_ secret, Cashfree
    # cfsk_ma_prod/test, Mollie test_ key (live_ was known),
    # Bitbucket ATBB app password. Mirrored exactly.
    re.compile(r"\bsk_sbox_[A-Za-z0-9]{16,}"),
    re.compile(r"\bcfsk_ma_(?:prod|test)_[A-Za-z0-9]{16,}"),
    re.compile(r"\btest_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{24,}"),
    re.compile(r"\bATBB[A-Za-z0-9]{20,}"),
    re.compile(r"(?i)(\b(?:password|passwd|passphrase|api[ _\-]?key|access[ _\-]?token|client[ _\-]?secret|secret|token)\s*(?:->|\u2192|[-\u2013\u2014])\s*)(?=[^\s]*\d)[^\s]{4,}"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])((?:recovery|backup) phrase\s*(?:is\s+|[:=]\s*))[a-z]+(?: [a-z]+){11,23}"),
    re.compile(r"(?i)(?<![A-Za-z0-9_])(key\s*[:=]\s*['\"]?)(?=[^\s,'\";]*\d)[^\s,'\";]{16,}"),
    re.compile(r"([?&#]auth=)[A-Za-z0-9_\-\.]{16,}"),
    re.compile(r"(?<!\d)(?:\d{4}[ -]){3}\d{4}(?!\d)|(?<!\d)\d{4}[ -]\d{6}[ -]\d{5}(?!\d)|(?<!\d)\d{15,16}(?!\d)"),
    re.compile(r"\b[A-Za-z]{5}[0-9]{4}[A-Za-z]\b"),
    re.compile(r"(?<!\d)[2-9]\d{3}[ -]\d{4}[ -]\d{4}(?!\d)"),
]
re = _real_re
del _real_re




# FIX38-BACKEND: scrubbing a megabyte of plain prose ran all
# 260+ patterns (10-20 s) in undo journaling / workflow
# history, though no pattern can match text that is only
# lowercase words and spaces, names no secret label, and holds
# no long word (a bare hex/base secret shape). Any digit,
# punctuation, capital, label word or long word takes the
# full scrub exactly as before.
_PLAIN_SCRUB_TRIGGER_RE = re.compile(
    r"secret|password|passwd|passphrase|token|credential|auth|"
    r"cookie|session|bearer|basic|private|seed|mnemonic|otp|"
    r"pin|cvv|cvc|card|iban|ssn|passport|aadha|maiden|"
    r"signature|webhook|key|code|licen|activation|serial|"
    r"certificate|ssh|pgp|gpg|jwt|salt|hash|digest|api|"
    r"access|master|encrypt|signing|recovery|backup|"
    r"verification|magic|link|url|uri|dsn|connection|account|"
    r"bank|routing|social|security|credit|debit|gift|voter|"
    r"national|driving|hint|answer|question|safe|combination|"
    r"material|paper|authenticator|factor|birth|conn|mpin|"
    r"puk|totp|mfa|csrf|xsrf|pem|keystore|pepper|passkey|"
    r"kubeconfig|xprv|pat|oauth|grant|biometric|fingerprint|"
    r"kerberos|keytab|voice|retina|template|imei|imsi|mac|vin|plate|chassis|"
    r"entry|atm|tpin|epin|kms|uid|health|insurance|ifsc|provisioning|"
    r"assertion|scratch|verifier|saml|iccid|esim|claim|patient|medical|"
    r"face|touch|screen|lock|member|policy|ration|bitcoin|"
    r"presigned|bluetooth|driver|pran|abha|tin|[a-z]{24,}")  # FIX50-B
_PLAIN_TEXT_RE = re.compile(r"[a-z ]*")
_PLAIN_IDENT_RE = re.compile(r"[a-z][a-z0-9_.-]{0,63}")


def _plain_text_needs_no_scrub(text: str) -> bool:
    return bool(_PLAIN_TEXT_RE.fullmatch(text)) and not \
        _PLAIN_SCRUB_TRIGGER_RE.search(text)


def _plain_ident_needs_no_scrub(text: str) -> bool:
    # FIX38-BACKEND: a 50k-key payload paid the full scrub per
    # plain key name (13 s in undo/history). A short plain
    # identifier naming no secret label and holding no long
    # run cannot match a labelled or bare-shape pattern.
    return bool(_PLAIN_IDENT_RE.fullmatch(text)) and not \
        _PLAIN_SCRUB_TRIGGER_RE.search(text) and not \
        re.search(r"[a-z0-9]{24,}", text)

def redact_error_message(message: str) -> str:
    """Strip secret-looking material from an error message."""
    text = message or ""
    if _plain_text_needs_no_scrub(text):
        return text
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(
            lambda m: (m.group(1) if m.lastindex else "") + "[REDACTED]"
            + (m.group(2) if (m.lastindex or 0) >= 2 and m.group(2) else ""),
            text)
    return text


def error_envelope(code: str, message: str, correlation_id: str | None = None,
                   details: dict[str, Any] | None = None) -> dict[str, Any]:
    """One error shape for the whole API (D-STAB7-2).

    The envelope (``error.{code, message, details}`` +
    ``correlation_id``) travels alongside the legacy ``detail`` key so
    existing clients keep working; ``http_error_body`` is the single
    constructor for the full body (``detail`` + ``request_id`` +
    envelope). ``request_id`` and ``correlation_id`` are documented
    aliases for the same value, not two ids.
    """
    return {
        "error": {
            "code": code,
            "message": redact_error_message(message),
            "details": details or {},
        },
        "correlation_id": correlation_id,
    }


def correlation_id_for(request: Any) -> str:
    """Correlation ID for a request: the X-Request-ID already set by
    RequestIDMiddleware, or a fresh short id if middleware did not run
    (e.g. unit tests calling handlers directly)."""
    state = getattr(request, "state", None)
    existing = getattr(state, "request_id", None) if state is not None else None
    return existing or uuid.uuid4().hex[:12]


# SG-0590 (D-CQ-2) — one status -> machine-code map for HTTP errors, so
# the central exception handler in main.py and the tests share a single
# definition. Codes are stable slugs; the human message stays the route's
# original ``detail`` (redacted by error_envelope).
_HTTP_ERROR_CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    502: "bad_gateway",
    503: "service_unavailable",
    507: "insufficient_storage",  # FIX4-REL disk-full plain recovery
}


def http_error_code(status_code: int) -> str:
    """Machine-readable error code for an HTTP status."""
    return _HTTP_ERROR_CODES.get(status_code, "http_error")


# P51B106-A: plain fallback when a route/framework gives no usable
# human message. Measured at base: ``detail=str(exc)`` with an empty
# exception (264 such raise sites) and Starlette's defaults for an
# unknown route/method answered ``detail: null`` / ``""`` /
# ``"Not Found"`` / ``"Method Not Allowed"`` — the web UI mapped
# those to plain words (http.js plainApiMessage), but every other
# API reader (CLI, agents, phone, direct fetch paths) got a blank
# or a bare status phrase with no next step. Wording mirrors
# plainApiMessage so both layers say the same thing; a specific
# route message is never replaced.
_PLAIN_HTTP_MESSAGES: dict[int, str] = {
    400: "That request could not be understood. Check it and try again.",
    401: "Your sign-in has ended. Sign in again, then retry.",
    403: "You do not have permission to do that.",
    404: "That could not be found. It may have been deleted.",
    405: "That action is not available here.",
    409: "That changed while you were working. Reload and try again.",
    413: "That is too large to send. Send a smaller file, "
         "or split it into parts.",
    422: "Some of that could not be accepted. "
         "Check what you entered and try again.",
    429: "Too many requests just now. Wait a moment and try again.",
    500: "Something went wrong in Sangam. Try again.",
    502: "Sangam could not reach a service it needs. Try again.",
    503: "Sangam is not ready for that yet. Try again in a moment.",
    507: "Your disk is full, so Sangam could not save this. "
         "Free some space, then try again.",
}

# Bare framework/status phrases (exact match, case-insensitive):
# they name the status, not what happened or what to do next.
_GENERIC_HTTP_PHRASES = frozenset({
    "bad request", "unauthorized", "forbidden", "not found",
    "method not allowed", "conflict", "payload too large",
    "request entity too large", "unprocessable entity",
    "unprocessable content", "too many requests",
    "internal server error", "bad gateway", "service unavailable",
    "insufficient storage",
})


def plain_http_message(status_code: int) -> str:
    """Plain next-step message for an HTTP status with no detail."""
    return _PLAIN_HTTP_MESSAGES.get(
        status_code, "Something went wrong in Sangam. Try again.")


# P51B110-A: bare "<thing> not found" route details (310 raise
# sites, 142 distinct wordings at base — "Chat not found",
# "Run not found", "Project not found", …; artifact routes went
# plain at their raise sites in P51B109-A, every other resource
# still answered the bare phrase). The web UI shows the raw
# ``detail`` (plainApiMessage only replaces bare status
# phrases), so the user got no hint the thing may have been
# deleted and no next step. One central transform in
# ``http_error_body`` covers every site at once instead of
# editing 310 raises; status codes and the
# another-account's-is-the-same-404 sameness are unchanged,
# and an already-authored sentence ("That media item was not
# found — …") never matches the bare pattern. Wording mirrors
# P51B109-A's artifact sentence.
_BARE_NOT_FOUND_RE = re.compile(
    r"^([A-Za-z][A-Za-z'&/-]*(?: [A-Za-z][A-Za-z'&/-]*){0,3})"
    r" not found\.?$")
_NOT_FOUND_THING_WORDS = {
    # Grammar/jargon the generic "That <thing>" would get wrong.
    "image bytes": "image",
    "learning": "saved learning",
    "telling": "saved telling",
    "user": "account",
}


def plain_not_found_message(text: str) -> str | None:
    """Plain sentence for a bare "<thing> not found", else None."""
    match = _BARE_NOT_FOUND_RE.match(text.strip())
    if not match:
        return None
    thing = match.group(1)
    lowered = thing.lower()
    if lowered.split()[0] in {"that", "this", "it"}:
        return None
    if lowered in {"ffmpeg binary", "ffprobe binary"}:
        tool = lowered.split()[0]
        return (f"The {tool} tool Sangam needs for this is not "
                "installed, so this cannot be done yet.")
    if lowered.startswith("one or more "):
        rest = thing[len("one or more "):]
        return (f"One or more of those {rest} could not be "
                "found. They may have been deleted.")
    thing = _NOT_FOUND_THING_WORDS.get(lowered, thing)
    # "Chat" -> "chat", but keep acronyms ("CalDAV account",
    # "PBL session") as the UI spells them.
    first = thing.split()[0]
    if not any(ch.isupper() for ch in first[1:]):
        thing = thing[0].lower() + thing[1:]
    return (f"That {thing} could not be found. "
            "It may have been deleted.")


# P51B107-A: auth/session states whose ``detail`` is a pinned
# machine code (the web/phone UI and tests read it exactly, so it
# must not change). Measured at base: the envelope repeated the
# code as the human ``error.message`` ("device_revoked") and
# flattened ``error.code`` to the generic status slug
# ("unauthorized"), so every non-UI reader (CLI, agents, direct
# fetch) got a snake_case token with no next step, and envelope
# readers could not tell revoked from expired. Wording mirrors
# the UI/gateway sentences for the same states (auth.js, pair.js,
# gateway_v1_routes); ``detail`` stays the code, ``error.code``
# becomes the specific state, ``error.message`` becomes plain.
_PLAIN_AUTH_STATE_MESSAGES: dict[str, str] = {
    "totp_required":
        "Enter the 6-digit code from your authenticator app "
        "(or a recovery code).",
    "token_revoked":
        "This Sangam key has been revoked. Create a new one in "
        "Settings → Security → Your Sangam key.",
    "token_expired":
        "This Sangam key has expired. Create a new one in "
        "Settings → Security → Your Sangam key.",
    "device_revoked":
        "This device was revoked on the laptop — pair again from "
        "Settings → Devices there.",
    "device_expired":
        "This device's access expired — pair again from "
        "Settings → Devices on the laptop.",
    "lan_disabled":
        "LAN access is off on your laptop — turn it on in "
        "Settings → Devices.",
    "pairing_denied":
        "Pairing was denied on the laptop. Start a new pairing "
        "in Settings → Devices and scan the fresh code.",
    "tls_required":
        "This Sangam requires an encrypted LAN connection (TLS). "
        "Open the https:// address from Settings → Devices on "
        "the laptop.",
}

# P51B123-A: the remaining auth/session/rate-limit states were
# authored fragments or jargon the person read verbatim in both
# ``detail`` and ``error.message`` ("Invalid CSRF token", "Sign
# in is required", "Rate limit exceeded", a scope list echoed
# back, "try again later" with no wait named). Exact-match plain
# sentences for those known states, applied to both fields.
# Word-safe by construction: missing and wrong CSRF proof read
# identically, unknown and wrong sign-in read identically (the
# login timing burn already covers the clock), invalid /
# expired / used reset and pairing codes read identically, and
# no typed value, scope list, or internal limit shape echoes.
# Waits name the real window (login/TOTP/pairing-failure
# lockouts are 900 s sliding windows, so "up to 15 minutes").
_PLAIN_AUTH_DETAIL_MESSAGES: dict[str, str] = {
    "CSRF token required. Include X-CSRF-Token header.":
        "Sangam could not confirm this request came from you. "
        "Reload the page and try again.",
    "Invalid CSRF token":
        "Sangam could not confirm this request came from you. "
        "Reload the page and try again.",
    "Sign in is required":
        "Please sign in to continue.",
    "Invalid username or password":
        "That username or password is not right. Check both "
        "and try again.",
    "Invalid authentication code":
        "That code is not right. Check the 6-digit code and "
        "try again.",
    "Invalid password":
        "That password is not right. Check it and try again.",
    "Invalid or expired reset token.":
        "That password reset code is not right or has expired. "
        "Ask for a new one and try again.",
    "Invalid or expired download link":
        "That download link is not right or has expired. Open "
        "the file in Sangam and download it again.",
    "Invalid or expired state":
        "That sign-in link is not right or has expired. Start "
        "connecting again.",
    "State does not match connector":
        "That sign-in link is not right or has expired. Start "
        "connecting again.",
    "invalid or expired code":
        "That pairing code is not right or has expired. Show "
        "a fresh QR code on the laptop and scan that one.",
    "Raw original not found or expired":
        "That saved original could not be found. It may have "
        "expired.",
    "Too many failed login attempts. Please try again later.":
        "Too many sign-in tries just now. Wait up to 15 "
        "minutes, then try again.",
    "Too many attempts. Please try again later.":
        "Too many tries just now. Wait up to 15 minutes, then "
        "try again.",
    "Too many incorrect pairing codes. Try again later.":
        "Too many incorrect pairing codes just now. Wait up "
        "to 15 minutes, then try again.",
    "Polling too fast. Try again in a minute.":
        "Checking too often just now. Wait a minute, then "
        "try again.",
    "Rate limit exceeded. Please slow down.":
        "Too many requests just now. Wait a moment, then try "
        "again.",
    "This widget was revoked; create a new one.":
        "That chat box was turned off. Create a new one to "
        "use it again.",
    "This widget was revoked or changed while saving — "
    "reload and try again.":
        "That chat box was turned off or changed while "
        "saving. Reload the page and try again.",
    "Steering queue is full for this turn.":
        "This reply already has as many follow-up notes as it "
        "can take. Wait for it to finish, then send another.",
}

# Shapes carrying an echoed list/limit: the plain sentence
# drops the echo instead of repeating it.
_PLAIN_AUTH_DETAIL_PATTERNS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(
        r"^This API token does not have permission for that "
        r"action \(scope:.*\)\.$"),
     "This Sangam key does not have permission for that "
     "action. Create a key with the permission you need in "
     "Settings → Security → Your Sangam key."),
    (re.compile(
        r"^Too many concurrent \w+ requests \(limit \d+ per "
        r"user / \d+ total\); retry shortly$"),
     "Sangam is already busy with other requests. Wait a "
     "few seconds, then try again."),
    (re.compile(
        r"^Too many background turns queued for this chat "
        r"\(max \d+\)\.$"),
     "This chat already has as many waiting replies as it "
     "can take. Wait for one to finish, then try again."),
)


def plain_auth_detail_message(text: str) -> str | None:
    """Plain sentence for a known auth/session/rate-limit
    fragment, else None (authored guidance rides unchanged)."""
    plain = _PLAIN_AUTH_DETAIL_MESSAGES.get(text)
    if plain is not None:
        return plain
    for pattern, sentence in _PLAIN_AUTH_DETAIL_PATTERNS:
        if pattern.match(text):
            return sentence
    return None


# P51B4-C: a validation error list is caller-sized — a large
# list payload with many invalid items amplified into an
# equally large 422 body. The plain envelope stays; only the
# first field errors ride, with the true total alongside.
VALIDATION_ERROR_LIMIT = 20


def validation_error_details(errors: Any) -> dict[str, Any]:
    """Bounded ``error.details`` for a 422 validation failure.

    Only ``loc``/``msg``/``type`` per error (submitted values
    never echo), capped at ``VALIDATION_ERROR_LIMIT`` entries;
    ``error_count`` always carries the true total and
    ``truncated`` says whether entries were dropped."""
    items = list(errors or [])

    def _bounded_entry(err: Any) -> dict[str, Any]:
        # P51B5-C: the list was bounded but each entry was
        # caller-sized — a huge dict key rides in ``loc`` and a
        # custom validator message can embed the submitted
        # value, so one error could still amplify the 422 body.
        # Bound depth and every string; junk shapes coerce to
        # plain strings (never echo raw bytes/objects).
        if not isinstance(err, dict):
            return {"loc": [], "msg": "", "type": ""}
        loc = err.get("loc", ())
        bounded_loc = [
            part if isinstance(part, int)
            else str(part)[:100]
            for part in (loc if isinstance(loc, (list, tuple))
                         else ())[:10]
        ]
        msg = err.get("msg", "")
        err_type = err.get("type", "")
        return {
            "loc": bounded_loc,
            "msg": msg[:300] if isinstance(msg, str) else "",
            "type": (err_type[:100]
                     if isinstance(err_type, str) else ""),
        }

    bounded = [_bounded_entry(err)
               for err in items[:VALIDATION_ERROR_LIMIT]]
    return {"errors": bounded, "error_count": len(items),
            "truncated": len(items) > len(bounded)}


#: P51B8-C: a route 422 detail echoing caller input
#: (``Unknown kind: {payload.kind!r}``) was caller-sized —
#: the validation list was bounded (P51B4/B5-C) but the
#: plain detail string and dict keys were not, so one bad
#: field amplified into an equally large error body and a
#: secret used as a dict key rode through unscrubbed.
ERROR_DETAIL_LIMIT = 1000
_ERROR_DETAIL_SCAN_LIMIT = 8000
_ERROR_DETAIL_LIST_LIMIT = 100


def _bounded_error_text(text: str) -> str:
    """Scrub, then bound, one error string.

    The scan cap keeps a megabyte detail off the 260-pattern
    scrub; the output cap is well inside it, so a secret
    crossing the output cut was still scrubbed whole."""
    scrubbed = redact_error_message(text[:_ERROR_DETAIL_SCAN_LIMIT])
    if len(scrubbed) > ERROR_DETAIL_LIMIT:
        return scrubbed[:ERROR_DETAIL_LIMIT].rstrip() + "…"
    return scrubbed


def _redact_detail(value: Any, _depth: int = 0) -> Any:
    """Recursively secret-scrub + bound a structured detail.

    Keys are scrubbed and bounded too (P51B8-C): a secret
    used as a dict key leaked while its value was scrubbed.
    Conventional short keys (``code``/``unvalidated``) are
    unchanged, so existing readers keep working."""
    if isinstance(value, str):
        return _bounded_error_text(value)
    if _depth > 6:
        return "…"
    if isinstance(value, dict):
        return {
            (_bounded_error_text(k)[:100]
             if isinstance(k, str) else k):
            _redact_detail(v, _depth + 1)
            for k, v in list(value.items())[
                :_ERROR_DETAIL_LIST_LIMIT]
        }
    if isinstance(value, (list, tuple)):
        return [_redact_detail(v, _depth + 1)
                for v in value[:_ERROR_DETAIL_LIST_LIMIT]]
    return value


# P51B111-A: the validation handlers' detail was the bare jargon
# "Request validation failed" in both ``detail`` and
# ``error.message``. The web UI's main path mapped a few field
# errors to plain words (http.js plainFieldMessage: too long/short,
# required, valid number), but callers passing only ``detail`` got
# the generic "Check the fields" with no field named, and every
# non-UI reader (CLI, agents, phone, direct fetch) got the jargon
# phrase itself. Derive the plain, field-specific sentence here
# from the first bounded error instead; ``error.details.errors``
# keeps loc/msg/type unchanged for developer depth, and submitted
# values still never echo (only the field name and the rule).
_VALIDATION_LOC_ROOTS = frozenset(
    {"body", "query", "path", "header", "cookie"})

# P51B116-A: the label was the field name with underscores
# turned to spaces, so internal shapes read as jargon naming
# the field ("Milestone id is not in the right format.",
# "Revision must be at least 1.", "Q is too long", "Top p
# must be at most 1.", "DisplayName is required."). Name the
# thing the person chose or typed, in plain words, never the
# field: *_id is the thing itself, *_at is its time, *_dir
# its folder, and markers the person never types (repeat-
# protection and expected-version keys) get a reload/try-
# again sentence with no label at all. A loc part that is
# not shaped like a model field is a typed dictionary key,
# so it is never echoed as the label.
_VALIDATION_LABELS = {
    "q": "Your search",
    "query": "Your search",
    "id": "That item",
    "ids": "Those items",
    "offset": "Starting point",
    "revision": "Version number",
    "api_key": "API key",
    "url": "Web address",
    "uri": "Web address",
    "top_p": "Nucleus sampling",
    "top_k": "Word candidates",
    "temperature": "Creativity",
    "mime_type": "File type",
    "cfg": "Guidance strength",
    "op": "Action",
    "src": "Source",
    "n": "How many",
    "k": "How many",
    "wt": "That number",
    "to": "That value",
    "pin": "PIN",
    "totp_code": "Authenticator code",
    "otp": "One-time code",
    "token": "That code",
    "key": "Key",
    "slug": "Short name",
    "tz": "Time zone",
    "lang": "Language",
    "kind": "Type",
    "state": "Status",
    "pin_revision": "Keeping this version",
    "has_key": "Whether a key is saved",
    "from_revision_id": "Starting version",
    "to_revision_id": "Ending version",
    "tracked_from_revision_id": "Starting version",
    "tracked_to_revision_id": "Ending version",
    "greedy_requires_full_top_p": "That model setting",
    "thinking_top_p_min":
        "Lowest nucleus sampling for thinking",
}
# Markers the person never types: no label can help them,
# so say what to do instead of naming the marker.
_VALIDATION_INTERNAL = {
    "idempotency_key": "That request could not be accepted. "
                       "Try again.",
    "dedupe_key": "That request could not be accepted. "
                  "Try again.",
    "dedup_key": "That request could not be accepted. "
                 "Try again.",
    "csrf_token": "That request could not be accepted. "
                  "Reload the page and try again.",
    "correlation_id": "That request could not be accepted. "
                      "Try again.",
    "request_id": "That request could not be accepted. "
                  "Try again.",
    "expected_history_revision":
        "That changed while you were working. "
        "Reload and try again.",
    "expected_settings_revision":
        "That changed while you were working. "
        "Reload and try again.",
    "expected_updated_at":
        "That changed while you were working. "
        "Reload and try again.",
}
_VALIDATION_WORDS = {
    "url": "web address", "uri": "web address",
    "api": "API", "ai": "AI", "css": "CSS", "html": "HTML",
    "csv": "CSV", "json": "JSON", "xml": "XML", "pdf": "PDF",
    "llm": "model", "dir": "folder", "src": "source",
    "dst": "destination", "dest": "destination",
    "idx": "position", "num": "number", "qty": "quantity",
    "pct": "percent", "lang": "language", "fmt": "format",
    "ext": "file ending", "tz": "time zone",
    "revision": "version", "slug": "short name",
    "mime": "file", "ram": "memory", "vram": "graphics memory",
    "usd": "in dollars", "gb": "in gigabytes",
    "mb": "in megabytes", "kb": "in kilobytes",
    "ms": "in milliseconds", "secs": "in seconds",
    "sha256": "fingerprint", "b64": "", "base64": "",
    "bytes": "", "totp": "authenticator",
    "config": "settings", "s": "in seconds",
    "min": "smallest", "max": "largest",
}
_VALIDATION_TIME_WORDS = {
    "created": "Creation", "updated": "Last change",
    "completed": "Completion", "archived": "Archive",
    "expires": "Expiry", "due": "Due", "recorded": "Recorded",
}


def _validation_raw(loc: Any) -> tuple[str, int | None]:
    parts = loc if isinstance(loc, (list, tuple)) else ()
    raw, item = "", None
    for part in parts:
        if isinstance(part, int) and not isinstance(part, bool):
            item = part
        elif isinstance(part, str) and part not in _VALIDATION_LOC_ROOTS:
            raw, item = part, None
    # Only a model-field shape may be named; anything else in
    # loc is a typed key/value and echoing it leaks the input.
    if not re.fullmatch(r"[a-z][a-zA-Z0-9_]{0,59}", raw or ""):
        return "", item
    return raw, item


def _plural(word: str) -> str:
    if word.endswith(("s", "x", "z", "ch", "sh")):
        return word + "es"
    if len(word) > 1 and word.endswith("y") \
            and word[-2] not in "aeiou":
        return word[:-1] + "ies"
    return word + "s"


def _validation_label(loc: Any) -> str:
    raw, item = _validation_raw(loc)
    if not raw:
        return "That"
    if raw in _VALIDATION_LABELS:
        text = _VALIDATION_LABELS[raw]
    else:
        # Split camelCase (displayName) and snake_case alike.
        spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", raw)
        tokens = [t for t in spaced.lower().split("_") if t]
        ordinal = ""
        if len(tokens) > 1 and tokens[-1] in ("a", "b"):
            ordinal = "First " if tokens[-1] == "a" else "Second "
            tokens = [t for t in tokens[:-1] if t != "id"] \
                or ["item"]
        if tokens and tokens[-1] == "id":
            tokens = tokens[:-1] or ["item"]
        elif tokens and tokens[-1] == "ids":
            tokens = tokens[:-1] or ["item"]
            tokens[-1] = _plural(tokens[-1])
        elif tokens and tokens[-1] == "at" and len(tokens) > 1:
            tokens = tokens[:-1]
            tokens[0] = _VALIDATION_TIME_WORDS.get(
                tokens[0], tokens[0])
            tokens.append("time")
        words = [_VALIDATION_WORDS.get(t, t) for t in tokens]
        words = [w for w in words if w]
        text = " ".join(words) or "That"
        text = ordinal + text if ordinal else \
            text[0].upper() + text[1:]
    if item is not None and item >= 0:
        text += f" item {item + 1}"
    return text


# (pydantic msg pattern, plain template); {n} is the captured
# number/bound, {s} its plural suffix, {lower} the label in
# sentence case. Order matters: the "or equal to" bounds
# before the strict ones.
_PLAIN_VALIDATION_PATTERNS = (
    (r"at least (\d+) characters?",
     "{label} is too short — use at least {n} character{s}."),
    (r"at most (\d+) characters?",
     "{label} is too long — use at most {n} characters."),
    (r"at least (\d+) items?",
     "{label} needs at least {n} item{s}."),
    (r"at most (\d+) items?",
     "{label} can have at most {n} item{s}."),
    (r"field required", "{label} is required."),
    (r"extra inputs are not permitted",
     "That extra detail is not accepted here."),
    (r"not a valid email",
     "{label} must be a valid email address."),
    (r"valid url", "{label} must be a valid web address."),
    (r"match pattern|string should match",
     "{label} is not in the right format."),
    (r"greater than or equal to ([-\d.]+)",
     "{label} must be at least {n}."),
    (r"greater than ([-\d.]+)", "{label} must be more than {n}."),
    (r"less than or equal to ([-\d.]+)",
     "{label} must be at most {n}."),
    (r"less than ([-\d.]+)", "{label} must be less than {n}."),
    (r"input should be ('|\"|a valid literal)",
     "Choose one of the available options for {lower}."),
    (r"valid (integer|number|float)", "{label} must be a number."),
    (r"valid boolean", "Answer yes or no for {lower}."),
    (r"valid string", "{label} must be text."),
    (r"valid list", "{label} must be a list."),
    (r"valid dictionary",
     "{label} could not be read. Check it and try again."),
    (r"valid date", "{label} must be a valid date."),
    (r"uuid",
     "{label} could not be recognised. Choose it again."),
)


def _validation_shape_sentence(raw: str, label: str, lower: str,
                               text: str, lowered: str) -> str | None:
    """Sentences for shapes the pattern table cannot say: a
    chosen thing that does not parse, and an authored
    validator sentence that is plain enough to pass."""
    if raw == "model" and ("field required" in lowered
                            or "at least 1 character" in lowered):
        # RI-F: no model chosen read as validator jargon ("Model
        # is too short — use at least 1 character."); name the
        # next step, as the authored routes already do.
        return "Choose a model first, then send again."
    if raw == "id" or raw.endswith("_id"):
        # Asking for the choice again is the fix, not a
        # format lecture naming the field.
        if "field required" in lowered:
            article = "an" if lower[:1] in "aeiou" else "a"
            return f"Choose {article} {lower}."
        if re.search(r"match pattern|string should match|uuid|"
                     r"at (?:least|most) \d+ characters?|"
                     r"valid (?:string|integer|number)", lowered):
            return (f"That {lower} could not be recognised. "
                    "Choose it again."
                    if label != "That item" else
                    "That choice could not be recognised. "
                    "Choose it again.")
    if lowered.startswith("value error,"):
        # An authored validator sentence ("Password must
        # contain an uppercase letter") — plain already once
        # the pydantic prefix goes. One naming a field in
        # code shape or quoting a typed value back is not
        # plain, so it falls back instead (None).
        authored = text[len("Value error,"):].strip()
        if authored and not re.search(
                r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b|:\s*['\"]", authored):
            sentence = re.sub(r"\bmodel IDs\b", "models", authored)
            sentence = re.sub(r"\bIDs\b", "choices", sentence)
            sentence = sentence[0].upper() + sentence[1:]
            if sentence[-1] not in ".!?":
                sentence += "."
            return sentence
    return None


def plain_validation_message(details: Any) -> str:
    """Plain sentence for a 422's first field error.

    Mirrors http.js plainFieldMessage's wording for the cases it
    knew, and covers the rest of pydantic's common messages
    (bounds, list size, format, choices, extra field, authored
    ``Value error, …`` validators) so the envelope itself — not
    only one frontend path — says what to fix. The sentence
    names the thing in plain words, never the field name, and
    never echoes a typed value or key (P51B116-A)."""
    errors, total = [], 0
    if isinstance(details, dict):
        raw_errors = details.get("errors")
        if isinstance(raw_errors, (list, tuple)):
            errors = [e for e in raw_errors if isinstance(e, dict)]
        count = details.get("error_count")
        total = count if isinstance(count, int) and count > 0 \
            else len(errors)
    if not errors:
        return plain_http_message(422)
    first = errors[0]
    raw, _item = _validation_raw(first.get("loc"))
    label = _validation_label(first.get("loc"))
    lower = label if label.isupper() else \
        label[0].lower() + label[1:]
    text = first.get("msg").strip() \
        if isinstance(first.get("msg"), str) else ""
    lowered = text.lower()
    sentence = _VALIDATION_INTERNAL.get(raw) or \
        _validation_shape_sentence(raw, label, lower, text, lowered)
    if sentence is None and "field required" in lowered \
            and (raw == "ids" or raw.endswith("_ids")):
        sentence = f"{label} are required."
    if sentence is None and first.get("type") == "literal_error":
        sentence = (f"Choose one of the available options "
                    f"for {lower}.")
    for pattern, template in _PLAIN_VALIDATION_PATTERNS:
        if sentence:
            break
        match = re.search(pattern, lowered)
        if match:
            n = match.group(1) if match.groups() else ""
            sentence = template.format(
                label=label, lower=lower, n=n,
                s="" if n == "1" else "s")
    if sentence is None:
        sentence = (
            f"{label} could not be accepted. "
            "Check it and try again."
            if label != "That" else plain_http_message(422))
    if total > 1:
        rest = total - 1
        sentence += (f" ({rest} more thing"
                     f"{'' if rest == 1 else 's'} also "
                     f"{'needs' if rest == 1 else 'need'} fixing.)")
    return _bounded_error_text(sentence)

# P51B122-A: route-level ``detail=str(exc)`` (262 raise sites in
# backend at base: 196x422, 27x503, 15x409, rest 400/404/502/429;
# ValueError 114, the rest authored domain errors) plus 32
# ``detail=f"Unknown/Invalid …: {typed}"`` echoes all pass through
# this envelope. Measured sweep of the authored message pool
# (3,001 literal raise messages, 883 distinct literal details):
# authored guidance is often a fragment ("key must be 1-128
# characters…", 1,263/3,001 with no full stop), names a field in
# code shape (120 snake_case), or shows an example shape (34
# braces/brackets, scheme-only https://, a localhost example
# address) — a blanket sentence-or-fallback rewrite (the
# P51B121-A stored-job rule) would destroy that guidance and its
# pins. So the root rewrite is narrow: only shapes authored
# literals essentially never have (0/3,001 for errno, exception
# class, private path, repr, python-builtin wording, newline;
# 1 redacted marker, 2 dotted module paths) become the plain
# status sentence, an "Unknown/Invalid/Unsupported <thing>:
# <typed echo>" becomes a plain sentence naming the thing (any
# authored Valid/Allowed/known list after it is kept), and a
# pydantic "Value error, …" keeps its authored sentence. Every
# other authored detail — fragment, field name, example,
# MASTER_KEY/Fernet guidance, "Invalid username or password",
# a person's own combo name — is preserved exactly.
_RAW_DETAIL_MARKERS = (
    "[errno", "traceback", "object at 0x", "nonetype",
    "has no attribute", "unexpected keyword argument",
    "required positional argument", "positional arguments but",
    "unhashable type", "not json serializable",
    "invalid literal for", "could not convert string to",
    "string indices must be", "list index out of range",
    "tuple index out of range", "codec can't decode",
    "codec can't encode", "expecting value: line",
    "expecting ',' delimiter", "extra data: line",
    "unterminated string starting at", "does not match format",
    "unconverted data remains", "validation error for",
    "errors.pydantic", "no module named", "modulenotfound",
    "certificate_verify", "psycopg", "sqlalchemy", "sqlite",
    "httpx.", "urllib.", "requests.exceptions", "aiohttp",
    "[redacted]", "/home/", "/users/", "/tmp/", "/private/",
    "/var/folders", "/usr/lib/", "/etc/",
)
_RAW_DETAIL_RE = re.compile(
    r"\b\w*(?:Error|Exception)\s*:"
    r"|\b[a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*){2,}\b"
    r"|<[^>]*\bobject\b[^>]*>"
    r"|[A-Za-z]:\\"
    r"|://(?!127\.0\.0\.1|localhost|example\.)"
    r"[A-Za-z0-9][^\s]*[?#]")
_ECHO_DETAIL_RE = re.compile(
    r"^(Unknown|Invalid|Unsupported|Unrecognised|Unrecognized)"
    r"\s+([A-Za-z][A-Za-z0-9_ -]*?)(?:\(s\))?\s*:\s*(\S.*)$")
_ECHO_THING_WORDS = {"op": "action", "auth": "sign-in",
                     "kind": "type", "id": "", "spec": "description"}


def _echo_thing(raw: str) -> str:
    words = [_ECHO_THING_WORDS.get(word, word)
             for word in raw.lower().replace("_", " ").split()]
    words = [word for word in words if word]
    if words[:1] == ["or"] and len(words) > 2:
        # "Unknown or forbidden name …" names the name.
        words = words[2:]
    if words and words[-1] == "format" and len(words) > 1:
        words = words[:-1]
    return " ".join(words) or "choice"


def _plain_echo_detail(echo: re.Match) -> str | None:
    kind = echo.group(1)
    thing, rest = _echo_thing(echo.group(2)), echo.group(3)
    # An authored problem list ("Invalid citation: a; b") is
    # guidance, not a typed echo; a quoted/single-token/
    # comma-list echo is the typed value coming back.
    head = rest.split(". ", 1)[0].rstrip(".")
    guidance = ""
    known = re.search(r"\((?:known|valid|allowed):\s*([^)]+)\)",
                      rest, re.I)
    tail = re.search(
        r"\.\s+((?:Valid|Allowed|Known|Choose|Use|Pick|"
        r"Check|Create|Open)\b.*)$", rest)
    if known:
        guidance = f" Choose one of: {known.group(1).strip()}."
        head = rest[:known.start()].strip()
    elif "nothing was saved" in rest:
        return ("Some settings could not be accepted, so "
                "nothing was saved. Pick a value from the "
                "list in Settings and try again.")
    elif tail and "'" not in tail.group(1) \
            and '"' not in tail.group(1):
        guidance = " " + tail.group(1).strip()
        if guidance[-1] not in ".!?":
            guidance += "."
    if "; " in head or not (
            head[:1] in "'\"[({" or " " not in head.strip("'\".")
            or all(" " not in item.strip("'\"")
                   for item in head.split(","))):
        return None
    plural = thing.endswith("s") and not thing.endswith(
        ("ss", "status"))
    that = "Those" if plural else "That"
    if kind == "Invalid":
        sentence = (f"{that} {thing} could not be "
                    "accepted. Check it and try again.")
    elif kind == "Unsupported":
        # H2: a file is not an "option" — name the real next step.
        choose = ("Choose a different file, then try again."
                  if "file" in thing else
                  "Choose another option, then try again.")
        sentence = f"{that} {thing} is not supported here. {choose}"
    else:
        sentence = (f"{that} {thing} could not be "
                    "recognised. Choose it again, then "
                    "try once more.")
    return sentence + guidance


# P51B124-A: import/export/backup/restore shapes that still read
# as jargon or echoed the typed value verbatim ("Unsupported
# import format: <typed> (expected …)", "format must be one of
# ('a', 'b')", "Connector <typed> not found", "… can be
# ingested"). One central plain sentence per shape; the choices
# Sangam offers are kept, the typed value never rides.
_PLAIN_IMPORT_DETAIL_MESSAGES: dict[str, str] = {
    "Only http:// and https:// URLs can be ingested":
        "Paste a web address that starts with http:// or "
        "https://. Nothing was imported.",
    "URLs with credentials cannot be ingested":
        "That web address has a password inside it. Paste the "
        "address without a password. Nothing was imported.",
    "URLs pointing at private or local addresses cannot be ingested":
        "That address points inside this computer or home "
        "network, so Sangam will not fetch it. Paste a public "
        "web address. Nothing was imported.",
    "goal artifact needs a non-empty goal":
        "That goal file has no goal in it. Choose a goal file "
        "exported from Sangam. Nothing was imported.",
    "Version snapshot is unreadable":
        "That saved version could not be read, so nothing was "
        "restored. Choose another version.",
    "Version snapshot is invalid":
        "That saved version could not be read, so nothing was "
        "restored. Choose another version.",
    "Run is still running; restore only after it finishes":
        "That run is still going, so it cannot be restored "
        "yet. Wait for it to finish, then try again.",
    "Could not import memories":
        "Sangam could not finish importing those memories. "
        "Try importing the file again.",
}


def plain_import_detail_message(text: str) -> str | None:
    """Plain sentence for a known import/export shape, else None."""
    stripped = text.strip()
    plain = _PLAIN_IMPORT_DETAIL_MESSAGES.get(stripped)
    if plain is not None:
        return plain
    match = re.match(
        r"^Unsupported import format: .* \(expected (.+)\)\.?$",
        stripped)
    if match:
        return ("That file kind is not supported here. "
                f"Choose one of: {match.group(1).strip()}. "
                "Nothing was imported.")
    match = re.match(r"^format must be one of \((.+)\)\.?$",
                     stripped)
    if match:
        choices = ", ".join(
            part.strip().strip("'\"")
            for part in match.group(1).split(","))
        return (f"Choose one of these file kinds: {choices}. "
                "Nothing was imported.")
    match = re.match(r"^format must be (.+?)\.?$", stripped)
    if match:
        return (f"Choose one of these kinds: "
                f"{match.group(1).strip()}. Nothing was changed.")
    match = re.match(
        r"^No usable \S+ cases found \((\d+) rows?\(s\) "
        r"skipped\)\..*$", stripped)
    if match:
        count = int(match.group(1))
        return ("No usable cases were found in that file "
                f"({count} row{'' if count == 1 else 's'} could "
                "not be read). Choose the file again, or export "
                "it again first. Nothing was imported.")
    if re.match(r"^Connector \S.* not found\.?$", stripped):
        return ("That connection could not be found. It may "
                "have been removed. Nothing was imported.")
    if re.match(r"^Item \S.* not found in \S.*$", stripped):
        return ("That item could not be found there. It may "
                "have been removed. Nothing was imported.")
    return None


def plain_raw_detail_message(status_code: int, text: str) -> str | None:
    """Plain sentence for a raw/jargon/echo detail, else None.

    ``None`` means the detail is authored guidance and must be
    preserved exactly (see the measured sweep above)."""
    stripped = text.strip()
    if not stripped:
        return None
    plain_import = plain_import_detail_message(stripped)
    if plain_import is not None:
        return plain_import
    # Pydantic's authored-validator prefix: keep the sentence.
    if stripped.lower().startswith("value error,"):
        authored = stripped[len("Value error,"):].strip()
        if authored and not re.search(
                r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b|:\s*['\"]",
                authored):
            sentence = authored[0].upper() + authored[1:]
            return sentence if sentence[-1] in ".!?" \
                else sentence + "."
        return plain_http_message(status_code)
    echo = _ECHO_DETAIL_RE.match(stripped)
    plain_echo = _plain_echo_detail(echo) if echo else None
    if plain_echo is not None:
        return plain_echo
    # An example address in authored guidance is not an echo.
    checked = re.sub(r"\b[\w.-]*example\.(?:com|org|net)\b",
                     "", stripped)
    lowered = checked.lower()
    if ("\n" in stripped
            or re.match(r"[\{\[\(]\s*['\"]", stripped)
            or re.fullmatch(r"'[^']+'", stripped)
            or any(marker in lowered
                   for marker in _RAW_DETAIL_MARKERS)
            or _RAW_DETAIL_RE.search(checked)):
        return plain_http_message(status_code)
    return None


def _plain_dict_message(status_code: int, detail: dict,
                        message: Any) -> Any:
    """P51B122-A: a raw/jargon/echo dict message goes plain in
    both the envelope and the structured copy, so neither
    leaks what the other rewrote; authored guidance is kept."""
    if not isinstance(message, str):
        return message
    original = message
    message = plain_not_found_message(message) or message
    message = plain_auth_detail_message(message) or message
    message = plain_import_detail_message(message) or message
    plain_raw = plain_raw_detail_message(status_code, message)
    if plain_raw is not None:
        message = plain_raw
    if message == original:
        return message
    for key in ("message", "error"):
        if isinstance(detail.get(key), str):
            detail[key] = message
    return message


def http_error_body(status_code: int, detail: Any,
                    correlation_id: str | None = None,
                    details: dict[str, Any] | None = None) -> dict[str, Any]:
    """Full error body for an HTTP failure: the legacy ``detail`` key
    (existing clients keep working) plus the pinned error envelope.

    One error shape for the whole API (D-STAB7-2): ``detail`` is a
    string for every unified error, ``request_id`` and
    ``correlation_id`` are documented aliases carrying the same value
    (``request_id`` is the legacy top-level key existing clients read,
    ``correlation_id`` is the envelope key new clients use), and
    ``error`` is always ``{code, message, details}``.

    A dict ``detail`` is the deliberate exception, kept only where a
    reader needs the structured value (file-delete 503
    ``{"code": "file_cleanup_pending", ...}`` read by the Files UI as
    ``detail.code``; security-report 422 ``{"error": ...,
    "unvalidated": [...]}`` read by the Security UI as
    ``detail.unvalidated``): its conventional keys are honoured —
    ``message`` (or ``error``) becomes the envelope message, a string
    ``code`` becomes the envelope code — and the whole dict stays in
    both ``detail`` and ``error.details``. A dict with neither key
    keeps the status-mapped code and the plain status message
    (P51B106-A; it used to leak the Python ``str(detail)`` repr as
    the human message while the structured value already rides in
    ``detail``/``error.details``). Likewise an empty/``None`` detail
    or a bare framework phrase (``"Not Found"``) becomes the plain
    status message in both ``detail`` and ``error.message``, and a
    list detail joins its items instead of repr-ing them. A specific
    route message is preserved exactly. A known auth/session machine
    code (``device_revoked``, ``totp_required``, …) keeps its exact
    ``detail`` for the UI/tests that read it, while ``error.code``
    carries that specific state and ``error.message`` the plain
    sentence (P51B107-A; both used to repeat/flatten the code).
    An explicit ``details`` argument (the validation handler's
    ``{"errors": [...]}``) overrides the dict-derived details; a
    validation 422's ``"Request validation failed"`` detail becomes
    the plain field-specific sentence from those errors
    (P51B111-A), while the errors list itself stays unchanged.

    FIX5-SEC: ``detail`` is redacted with the same secret scrub
    as the envelope message. It used to ride verbatim while only
    ``error.message`` was scrubbed, so any handler whose detail
    carried a credential (a provider error echoing a key, a
    labelled token) leaked it in the legacy field the frontend
    actually reads — the scrub was decorative. Dict details are
    redacted recursively (P51B8-C: keys scrubbed/bounded too;
    conventional short keys like ``detail.code`` /
    ``detail.unvalidated`` are unchanged).
    """
    if isinstance(detail, dict):
        detail = _redact_detail(detail)
        raw_message = detail.get("message") or detail.get("error")
        message = (raw_message if isinstance(raw_message, str)
                   and raw_message.strip()
                   and raw_message.strip().lower()
                   not in _GENERIC_HTTP_PHRASES
                   else plain_http_message(status_code))
        # P51B110-A bare not-found + P51B122-A raw/echo dict
        # messages go plain (see _plain_dict_message).
        message = _plain_dict_message(status_code, detail, message)
        code = detail.get("code")
        code = code if isinstance(code, str) and code else http_error_code(status_code)
        derived_details: dict[str, Any] = detail
    else:
        code = http_error_code(status_code)
        if isinstance(detail, (list, tuple)):
            # Join plainly; str(list) leaked a Python repr.
            text = "; ".join(
                str(item).strip() for item in detail
                if str(item).strip())
        elif detail is None:
            text = ""
        else:
            text = str(detail)
        # P51B8-C: bounded like the validation list — a detail
        # echoing caller input cannot amplify the error body.
        bounded = _bounded_error_text(text)
        if not bounded.strip() \
                or bounded.strip().lower() in _GENERIC_HTTP_PHRASES:
            bounded = plain_http_message(status_code)
        # P51B110-A: a bare "<thing> not found" detail goes plain
        # in both ``detail`` (what the web UI shows) and the
        # envelope message; authored sentences are preserved.
        bounded = plain_not_found_message(bounded) or bounded
        # P51B111-A: a validation 422's jargon detail (or the
        # generic plain fallback) becomes the plain field-specific
        # sentence derived from error.details.errors, in both
        # ``detail`` and the envelope message. A specific authored
        # 422 message is preserved; details stay unchanged.
        if status_code == 422 and bounded in (
                "Request validation failed",
                plain_http_message(422)):
            bounded = plain_validation_message(details)
        # P51B122-A: a raw/jargon/echo detail (the
        # ``detail=str(exc)`` shapes) goes plain in both
        # ``detail`` and the envelope message; authored plain
        # guidance, fragments included, is preserved exactly.
        bounded = plain_raw_detail_message(status_code, bounded) \
            or bounded
        # P51B123-A: known auth/session/rate-limit fragments go
        # plain in both fields (see _PLAIN_AUTH_DETAIL_MESSAGES);
        # pinned machine codes are not in that map and keep
        # their exact detail below.
        bounded = plain_auth_detail_message(bounded) or bounded
        detail = bounded
        # P51B107-A: exact known auth/session code — detail stays
        # the pinned code, envelope gets the specific code + plain
        # message instead of repeating/flattening it.
        plain_state = _PLAIN_AUTH_STATE_MESSAGES.get(bounded)
        if plain_state is not None:
            code = bounded
            message = plain_state
        else:
            message = bounded
        derived_details = {}
    return {
        "detail": detail,
        "request_id": correlation_id,
        **error_envelope(code, message,
                         correlation_id=correlation_id,
                         details=(_redact_detail(details) if details is not None
                                  else derived_details)),
    }


# P51B121-A: stored/polled job and tool-call failures (media jobs,
# deep research, web crawl, MCP tool calls, delegated/background
# runs) recorded ``str(exc)`` verbatim, so a raw exception — errno,
# a private absolute path, database/provider jargon, an empty
# string — was what the person later read on poll, in Runs, or in
# a notification. One plain sentence per surface: an authored
# plain sentence (the wording a handler meant the person to read)
# passes scrubbed; anything else becomes the caller's fallback,
# which names what was kept and the next step. Raw text stays in
# server logs at the call site, never in the stored error.
_FAILURE_JARGON = (
    "traceback", "exception", "psycopg", "sqlalchemy", "sqlite",
    "errno", "operationalerror", "keyerror", "typeerror",
    "valueerror", "attributeerror", "runtimeerror", "httpx",
    "urllib", "certificate_verify", "jsondecode", "codec",
    "no module named", "modulenotfound", "importerror",
    ".env", "secretxyz", "token=", "api_key", "bearer ",
    "://", "/home/", "/tmp/", "/var/", "[redacted]",
    "cannot identify image", "bytesio", "object at 0x",
)


def plain_failure_message(value: Any, fallback: str) -> str:
    """Plain stored/shown sentence for a job or tool failure."""
    text = " ".join(str(value or "").split())
    low = text.lower()
    if (8 <= len(text) <= 400 and text[-1:] in ".!"
            and not any(word in low for word in _FAILURE_JARGON)
            and not re.search(r"[A-Za-z]:\\|/[a-z]+/[a-z]+/", text)
            and not re.search(r"[{}\[\]<>]|\b\w+_\w+\b", text)):
        return redact_error_message(text)
    return fallback


# ------------------------------------------------------------ pagination

class PaginationParams(BaseModel):
    """Query pagination with sane, enforced bounds."""

    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)

    @field_validator("limit", mode="before")
    @classmethod
    def _clamp_limit(cls, value: Any) -> int:
        try:
            return max(1, min(int(value), 200))
        except (TypeError, ValueError, OverflowError):
            return 50

    @field_validator("offset", mode="before")
    @classmethod
    def _clamp_offset(cls, value: Any) -> int:
        # FIX2-REL: offset clamps like limit (never 422/500). Routes
        # construct PaginationParams inside the handler from raw query
        # ints, so a negative offset raised an uncaught pydantic
        # ValidationError -> 500 (GET /api/artifacts?offset=-99,
        # GET /api/runs?offset=-1, found in the fix2 sweep).
        try:
            # FIX3-REL: clamp above too — offset=10**23 overflowed
            # SQLite INTEGER in LIMIT/OFFSET and 500'd the list.
            return max(0, min(int(value), 100_000_000))
        except (TypeError, ValueError, OverflowError):
            return 0


def paginate(items: list[Any], total: int, params: PaginationParams) -> dict[str, Any]:
    """Wrap a page of items with a pagination block (additive: callers
    that only read ``items`` are unaffected)."""
    end = params.offset + len(items)
    return {
        "items": items,
        "pagination": {
            "total": total,
            "limit": params.limit,
            "offset": params.offset,
            "has_more": end < total,
        },
    }


# ------------------------------------------------------------ runs / jobs

class RunState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_terminal(self) -> bool:
        return self in (RunState.SUCCEEDED, RunState.FAILED, RunState.CANCELLED)


_ALLOWED_TRANSITIONS: dict[RunState, set[RunState]] = {
    RunState.PENDING: {RunState.RUNNING, RunState.CANCELLED},
    RunState.RUNNING: {RunState.SUCCEEDED, RunState.FAILED, RunState.CANCELLED},
    RunState.SUCCEEDED: set(),
    RunState.FAILED: set(),
    RunState.CANCELLED: set(),
}


@dataclass
class RunRecord:
    run_id: str
    kind: str  # 'agent' | 'code-agent' | 'team' | 'workflow' | 'media' | ...
    owner_id: str
    title: str = ""
    state: RunState = RunState.PENDING
    progress: float = 0.0  # 0.0 .. 1.0
    tokens: int = 0
    cost_usd: float = 0.0
    error: str | None = None
    sequence: int = 0
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def transition(self, new_state: RunState, *, error: str | None = None,
                   progress: float | None = None) -> None:
        if new_state not in _ALLOWED_TRANSITIONS[self.state]:
            raise ValueError(f"Illegal run transition {self.state} -> {new_state}")
        self.state = new_state
        if error is not None:
            self.error = redact_error_message(error)
        if progress is not None:
            self.progress = max(0.0, min(1.0, progress))
        self.updated_at = datetime.now(UTC)
        # P3-76 (D-P3-76-4): push the transition to the owner's live
        # subscribers. Best-effort — fan-out never breaks a run.
        try:
            from .run_events import publish_run_event  # noqa: PLC0415 — lazy: contracts stays dependency-light

            publish_run_event(
                self.owner_id, "run_transition",
                run_id=self.run_id, kind=self.kind, title=self.title,
                state=self.state.value, progress=self.progress,
                error=self.error)
        except Exception:  # noqa: BLE001
            pass

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "kind": self.kind,
            "owner_id": self.owner_id,
            "title": self.title,
            "state": self.state.value,
            "progress": self.progress,
            "tokens": self.tokens,
            "cost_usd": self.cost_usd,
            "error": self.error,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


class RunStore:
    """Thread-safe in-memory run plane for live progress.

    Durable history still lives in the AgentRun DB table (runs_routes);
    this store is the live plane: progress, cancellation, and events
    for runs in flight. Completed runs are mirrored here by
    runs_routes.record_run so live and durable views agree on id,
    kind, state, tokens, and cost.

    FIX23-SPEED: terminal records are bounded to the newest
    ``MAX_TERMINAL`` — before, every run ever mirrored stayed for
    the process life and the 5 s Runs poll scanned + sorted all of
    them (20,000 records measured ~2 ms a poll and growing).
    Non-terminal records are never evicted; an evicted terminal
    run's durable AgentRun row is untouched (the live board pages
    50, the WS snapshot 50, and get_run already reports agent time
    as unknown when the live record is gone).
    """

    MAX_TERMINAL = 2048

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._runs: dict[str, RunRecord] = {}

    def _prune_locked(self) -> None:
        """Caller holds the lock. Evict oldest terminal records
        past the bound; the scan only runs once the store is
        larger than the bound itself."""
        if len(self._runs) <= self.MAX_TERMINAL:
            return
        terminal = [r for r in self._runs.values()
                    if r.state.is_terminal]
        excess = len(terminal) - self.MAX_TERMINAL
        if excess <= 0:
            return
        terminal.sort(key=lambda r: r.updated_at)
        for record in terminal[:excess]:
            self._runs.pop(record.run_id, None)

    def create(self, kind: str, owner_id: str, title: str = "",
               run_id: str | None = None) -> RunRecord:
        record = RunRecord(run_id=run_id or f"run-{uuid.uuid4().hex[:12]}",
                           kind=kind, owner_id=owner_id, title=title)
        with self._lock:
            self._runs[record.run_id] = record
            self._prune_locked()
        try:
            from .run_events import publish_run_event  # noqa: PLC0415 — lazy: contracts stays dependency-light

            publish_run_event(
                record.owner_id, "run_created", run_id=record.run_id,
                kind=record.kind, title=record.title,
                state=record.state.value)
        except Exception:  # noqa: BLE001
            pass
        return record

    def get(self, run_id: str) -> RunRecord | None:
        with self._lock:
            return self._runs.get(run_id)

    def list_for_owner(self, owner_id: str) -> list[RunRecord]:
        with self._lock:
            # Direct record.transition() callers bypass the store,
            # so the poll path also enforces the bound.
            self._prune_locked()
            return [r for r in self._runs.values() if r.owner_id == owner_id]

    def transition(self, run_id: str, new_state: RunState, **kwargs: Any) -> RunRecord:
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                raise KeyError(f"Unknown run {run_id}")
            record.transition(new_state, **kwargs)
            if new_state.is_terminal:
                self._prune_locked()
            return record


# One process-wide live plane; tests construct their own RunStore.
run_store = RunStore()


def run_event(record: RunRecord, event_type: str,
              data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Typed progress event envelope for a run (SSE payload shape)."""
    record.sequence += 1
    return {
        "run_id": record.run_id,
        "type": event_type,
        "sequence": record.sequence,
        "state": record.state.value,
        "progress": record.progress,
        "data": data or {},
    }


# ------------------------------------------------- capability manifests

class CapabilityKind(StrEnum):
    SKILL = "skill"
    TOOL = "tool"
    MCP_SERVER = "mcp_server"
    AGENT = "agent"
    WORKFLOW_NODE = "workflow_node"


class CapabilityManifest(BaseModel):
    """The contract every capability must declare before it runs."""

    name: str = Field(min_length=1, max_length=128)
    version: str = Field(pattern=r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
    kind: CapabilityKind
    description: str = ""
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    permissions: list[str] = Field(default_factory=list)
    side_effects: list[str] = Field(default_factory=list)
    resource_limits: dict[str, Any] = Field(default_factory=dict)
    approval_required: bool = False
    enabled_by_default: bool = True


def capability_manifest_from_extension(manifest: Any) -> CapabilityManifest:
    """Adapt an existing ExtensionManifest to the Phase 0 capability
    contract. Extension kinds map 1:1 except provider/capability, which
    have no capability-kind equivalent and are rejected rather than
    silently mislabelled."""
    from .extensions.manifest import ExtensionKind

    kind_map = {
        ExtensionKind.TOOL: CapabilityKind.TOOL,
        ExtensionKind.SKILL: CapabilityKind.SKILL,
        ExtensionKind.MCP_SERVER: CapabilityKind.MCP_SERVER,
    }
    kind = kind_map.get(manifest.kind)
    if kind is None:
        raise ValueError(f"Extension kind {manifest.kind!r} has no capability equivalent")
    return CapabilityManifest(
        name=manifest.name,
        version=manifest.version,
        kind=kind,
        description=manifest.description or "",
        input_schema={},
        output_schema={},
        permissions=[],
        side_effects=[],
        resource_limits={},
        approval_required=False,
        enabled_by_default=manifest.enabled_by_default,
    )


# --------------------------------------------------- provider telemetry

@dataclass
class ProviderTelemetryRecord:
    provider: str
    model: str | None
    latency_ms: float
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    success: bool = True
    error_category: str | None = None
    correlation_id: str | None = None
    recorded_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class TelemetryLedger:
    """In-memory provider telemetry: latency, tokens, cost, failures.

    Cost is computed only when the caller supplies prices (per 1k
    tokens); without prices the record still carries tokens and
    latency, and cost stays 0.0 rather than inventing a price.

    SG-0174 (D-DOC2-4) — declared fields, and nothing else: ``provider``,
    ``model``, ``latency_ms``, ``input_tokens``, ``output_tokens``,
    ``cost_usd``, ``success``, ``error_category`` (redacted), and
    ``correlation_id`` (a per-request id, never a user id). Never
    collected: message or prompt content, user identifiers, file
    contents, provider keys. Recording is opt-in: the only call site
    (chat stream USAGE events) resolves the caller's ``analyticsOptIn``
    once per stream and skips recording when opted out or unknown.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: list[ProviderTelemetryRecord] = []

    def record(self, provider: str, model: str | None, latency_ms: float,
               input_tokens: int = 0, output_tokens: int = 0,
               input_price_per_1k: float = 0.0, output_price_per_1k: float = 0.0,
               success: bool = True, error: str | None = None,
               correlation_id: str | None = None) -> ProviderTelemetryRecord:
        record = ProviderTelemetryRecord(
            provider=provider, model=model, latency_ms=latency_ms,
            input_tokens=input_tokens, output_tokens=output_tokens,
            cost_usd=(input_tokens / 1000.0) * input_price_per_1k
            + (output_tokens / 1000.0) * output_price_per_1k,
            success=success,
            error_category=redact_error_message(error) if error else None,
            correlation_id=correlation_id,
        )
        with self._lock:
            self._records.append(record)
        return record

    def totals(self, provider: str | None = None) -> dict[str, Any]:
        with self._lock:
            records = [r for r in self._records if provider is None or r.provider == provider]
        return {
            "calls": len(records),
            "failures": sum(1 for r in records if not r.success),
            "input_tokens": sum(r.input_tokens for r in records),
            "output_tokens": sum(r.output_tokens for r in records),
            "cost_usd": round(sum(r.cost_usd for r in records), 6),
            "avg_latency_ms": round(
                sum(r.latency_ms for r in records) / len(records), 2) if records else 0.0,
        }


telemetry_ledger = TelemetryLedger()


# ------------------------------------------------------- artifact store

class ArtifactStore:
    """Storage abstraction for artifacts. Local store now, S3-compatible
    later — callers use save/get/delete/metadata and never touch paths."""

    def save(self, artifact_id: str, data: bytes, content_type: str,
             owner_id: str) -> dict[str, Any]:
        raise NotImplementedError

    def get(self, artifact_id: str) -> bytes | None:
        raise NotImplementedError

    def delete(self, artifact_id: str) -> bool:
        raise NotImplementedError

    def metadata(self, artifact_id: str) -> dict[str, Any] | None:
        raise NotImplementedError


_ARTIFACT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class LocalArtifactStore(ArtifactStore):
    """Filesystem ArtifactStore rooted at one directory."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, artifact_id: str) -> Path:
        if not _ARTIFACT_ID_RE.match(artifact_id) or ".." in artifact_id:
            raise ValueError(f"Invalid artifact id {artifact_id!r}")
        path = (self.root / artifact_id).resolve()
        if path.parent != self.root.resolve():
            raise ValueError(f"Artifact id escapes store root: {artifact_id!r}")
        return path

    def save(self, artifact_id: str, data: bytes, content_type: str,
             owner_id: str) -> dict[str, Any]:
        path = self._path(artifact_id)
        # P22-PERF: atomic overwrite, never truncate-first.
        atomic_write_bytes(path, data)
        return {"artifact_id": artifact_id, "content_type": content_type,
                "owner_id": owner_id, "size_bytes": len(data)}

    def get(self, artifact_id: str) -> bytes | None:
        try:
            path = self._path(artifact_id)
        except ValueError:
            return None
        return path.read_bytes() if path.exists() else None

    def delete(self, artifact_id: str) -> bool:
        try:
            path = self._path(artifact_id)
        except ValueError:
            return False
        if path.exists():
            path.unlink()
            return True
        return False

    def metadata(self, artifact_id: str) -> dict[str, Any] | None:
        try:
            path = self._path(artifact_id)
        except ValueError:
            return None
        if not path.exists():
            return None
        return {"artifact_id": artifact_id, "size_bytes": path.stat().st_size}


# --------------------------------------------- signed artifact downloads
# Phase 1: a signed URL lets an artifact be downloaded through a single
# bearer token (no session needed) for a short window. The token binds
# artifact id + owner id + expiry and is HMAC-signed; verification is
# constant-time and rejects expired or tampered tokens. The signing
# secret is MASTER_KEY when set, otherwise a process-local secret
# (tokens then invalidate on restart — acceptable for 15-minute URLs).

import base64
import hashlib
import hmac as _hmac
import json as _json
import secrets as _secrets

_FALLBACK_SIGNING_SECRET = _secrets.token_hex(32)


def signing_secret(master_key: str | None) -> str:
    return master_key or _FALLBACK_SIGNING_SECRET


def sign_artifact_token(artifact_id: str, owner_id: str, secret: str,
                        expires_in_seconds: int = 900, *, revision_id: str | None = None) -> str:
    payload = {
        "artifact_id": artifact_id,
        "owner_id": owner_id,
        "exp": int(time.time()) + int(expires_in_seconds),
    }
    if revision_id is not None:
        payload["revision_id"] = revision_id
    body = base64.urlsafe_b64encode(_json.dumps(payload, sort_keys=True).encode()).decode().rstrip("=")
    sig = _hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def verify_artifact_token(token: str, secret: str) -> dict[str, Any] | None:
    """Return the token payload if valid and unexpired, else None."""
    try:
        body, sig = token.rsplit(".", 1)
        expected = _hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
        if not _hmac.compare_digest(expected, sig):
            return None
        payload = _json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if int(payload["exp"]) < int(time.time()):
            return None
        if not payload.get("artifact_id") or not payload.get("owner_id"):
            return None
        return payload
    except Exception:
        return None


# ------------------------------------------- P8-MISC-1 telemetry contract
# Vendor-neutral telemetry contract v1 (C28 pi row): one typed schema
# every provider record conforms to, a conformance validator that
# names violations instead of silently dropping fields, and export
# shapes (plain JSON + OTLP attributes) that no vendor owns. The
# declared-fields rule stands: content/keys/user ids are violations.

TELEMETRY_CONTRACT_VERSION = "1"
_TELEMETRY_FORBIDDEN = {"prompt", "content", "message", "messages",
                        "api_key", "key", "token", "user_id", "email",
                        "file_contents"}


class TelemetryRecordV1(BaseModel):
    """Typed telemetry record. Extra fields are forbidden so a new
    field is a contract version bump, not silent drift."""

    model_config = {"extra": "forbid"}

    contract_version: str = TELEMETRY_CONTRACT_VERSION
    provider: str = Field(min_length=1, max_length=100)
    model: str | None = Field(default=None, max_length=300)
    latency_ms: float = Field(ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0)
    success: bool = True
    error_category: str | None = Field(default=None, max_length=500)
    correlation_id: str | None = Field(default=None, max_length=100)
    recorded_at: str | None = None

    @field_validator("contract_version")
    @classmethod
    def _version(cls, value: str) -> str:
        if value != TELEMETRY_CONTRACT_VERSION:
            raise ValueError(
                f"Unsupported telemetry contract version {value!r}; "
                f"this build speaks v{TELEMETRY_CONTRACT_VERSION}.")
        return value


def telemetry_record_v1(record: ProviderTelemetryRecord) -> TelemetryRecordV1:
    return TelemetryRecordV1(
        provider=record.provider, model=record.model,
        latency_ms=record.latency_ms,
        input_tokens=record.input_tokens,
        output_tokens=record.output_tokens, cost_usd=record.cost_usd,
        success=record.success, error_category=record.error_category,
        correlation_id=record.correlation_id,
        recorded_at=record.recorded_at.isoformat())


def validate_telemetry_conformance(payload: Any) -> dict:
    """Conformance check for an external telemetry payload: returns
    {conformant, violations[]} naming every problem (forbidden
    content fields, unknown fields, type/range errors, version)."""
    violations: list[str] = []
    if not isinstance(payload, dict):
        return {"conformant": False,
                "violations": ["payload must be a JSON object"],
                "contract_version": TELEMETRY_CONTRACT_VERSION}
    for key in sorted(set(payload) & _TELEMETRY_FORBIDDEN):
        violations.append(
            f"forbidden field {key!r}: telemetry never carries "
            "content, keys or user identifiers")
    try:
        TelemetryRecordV1(**{k: v for k, v in payload.items()
                             if k not in _TELEMETRY_FORBIDDEN})
    except Exception as exc:  # noqa: BLE001 — violations are the product
        errors = getattr(exc, "errors", None)
        if callable(errors):
            for err in errors():
                loc = ".".join(str(p) for p in err.get("loc", ()))
                violations.append(f"{loc}: {err.get('msg', 'invalid')}")
        else:
            violations.append(str(exc)[:300])
    return {"conformant": not violations, "violations": violations,
            "contract_version": TELEMETRY_CONTRACT_VERSION}


def telemetry_json_schema() -> dict:
    return TelemetryRecordV1.model_json_schema()


def telemetry_otlp_attributes(record: TelemetryRecordV1) -> list[dict]:
    """Vendor-neutral OTLP attribute shape for one record."""
    pairs = [("sangam.telemetry.contract_version", record.contract_version),
             ("gen_ai.system", record.provider),
             ("gen_ai.request.model", record.model or ""),
             ("sangam.telemetry.success", str(record.success).lower())]
    attrs = [{"key": k, "value": {"stringValue": v}} for k, v in pairs]
    attrs.append({"key": "sangam.telemetry.latency_ms",
                  "value": {"doubleValue": record.latency_ms}})
    attrs.append({"key": "gen_ai.usage.input_tokens",
                  "value": {"intValue": str(record.input_tokens)}})
    attrs.append({"key": "gen_ai.usage.output_tokens",
                  "value": {"intValue": str(record.output_tokens)}})
    return attrs
