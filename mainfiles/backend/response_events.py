"""Canonical Sangam response event protocol.

This module is intentionally provider-independent. Provider adapters may still
parse provider-specific chunks internally, but application transport and UI code
should consume these events instead of raw provider payloads.
"""
from __future__ import annotations

import logging
import re
import sys as _sys
import uuid
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from enum import StrEnum
from math import ceil
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:  # annotation only; RT-D keeps httpx off startup
    import httpx

# RT-D cold start: httpx is only needed here to recognise httpx's own
# exception types while classifying a provider error — and by then
# httpx is already loaded by whoever raised. Importing it at the top
# pulled the whole HTTP stack into startup for three isinstance
# checks, so look the classes up in sys.modules instead (absent
# httpx simply means the exception cannot be an httpx one).


def _httpx_excs(*names: str) -> tuple:
    httpx = _sys.modules.get("httpx")
    if httpx is None:
        return ()
    return tuple(getattr(httpx, name) for name in names
                 if isinstance(getattr(httpx, name, None), type))


logger = logging.getLogger(__name__)


class ResponseEventType(StrEnum):
    MESSAGE_START = "message_start"
    TEXT_START = "text_start"
    TEXT_DELTA = "text_delta"
    TEXT_END = "text_end"
    REASONING_START = "reasoning_start"
    REASONING_DELTA = "reasoning_delta"
    REASONING_END = "reasoning_end"
    TOOL_START = "tool_start"
    TOOL_INPUT_DELTA = "tool_input_delta"
    TOOL_END = "tool_end"
    TOOL_RESULT = "tool_result"
    CITATION = "citation"
    CLARIFICATION_REQUEST = "clarification_request"
    ARTIFACT_START = "artifact_start"
    ARTIFACT_DELTA = "artifact_delta"
    ARTIFACT_END = "artifact_end"
    # Media events (foundation for voice/image generation integrations):
    # a media block streams one attachment (image/audio) as it is produced.
    MEDIA_START = "media_start"
    MEDIA_DELTA = "media_delta"
    MEDIA_END = "media_end"
    USAGE = "usage"
    MESSAGE_END = "message_end"
    ERROR = "error"


class FinishReason(StrEnum):
    STOP = "stop"
    LENGTH = "length"
    TOOL = "tool"
    CANCELLED = "cancelled"
    CONTENT_FILTER = "content_filter"
    ERROR = "error"
    UNKNOWN = "unknown"


class Errteamstegory(StrEnum):
    AUTHENTICATION_ERROR = "authentication_error"
    RATE_LIMIT = "rate_limit"
    QUOTA_EXCEEDED = "quota_exceeded"
    INVALID_REQUEST = "invalid_request"
    MODEL_NOT_FOUND = "model_not_found"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    TIMEOUT = "timeout"
    NETWORK_ERROR = "network_error"
    CONTEXT_LENGTH = "context_length"
    CONTENT_FILTER = "content_filter"
    STREAM_ERROR = "stream_error"
    UNKNOWN = "unknown"


class ModelCapabilities(BaseModel):
    """Forward-looking model capability flags."""

    streaming: bool = True
    tools: bool = False
    chart_tools: bool = False
    chat_tools_requires_reasoning_off: bool = False
    reasoning: bool = False
    reasoning_efforts: list[str] | None = None
    temperature_adjustable: bool | None = None
    max_tokens_adjustable: bool | None = None
    max_output_tokens: int | None = None
    auto_reply_tokens: int | None = None
    auto_reply_tokens_by_effort: dict[str, int] | None = None
    separate_output_budget: bool = False
    sampling_parameters: list[str] = Field(default_factory=list)
    sampling_requires_reasoning_off: bool = False
    thinking_top_p_min: float | None = None
    greedy_requires_full_top_p: bool = False
    reasoning_off_by_default: bool = False
    vision: bool = False
    chat_image_input: bool = False
    chat_image_output: bool = False
    chat_audio_input: bool = False
    chat_audio_output: bool = False
    documents: bool = False
    citations: bool = False
    structured_output: bool = False


class UsageInfo(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cached_input_tokens: int | None = None
    reasoning_tokens: int | None = None


class NormalizedError(BaseModel):
    category: Errteamstegory = Errteamstegory.UNKNOWN
    message: str
    retryable: bool = False
    provider: str | None = None
    model: str | None = None
    status: int | None = None
    code: str | None = None
    retry_after_seconds: int | None = None


class ResponseEvent(BaseModel):
    """Single canonical response event sent through the response pipeline."""

    model_config = ConfigDict(use_enum_values=True)

    type: ResponseEventType
    message_id: str
    sequence: int
    request_id: str | None = None
    provider: str | None = None
    model: str | None = None
    content: str | None = None
    usage: UsageInfo | None = None
    finish_reason: FinishReason | None = None
    error: NormalizedError | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    def to_json(self) -> str:
        return self.model_dump_json(exclude_none=True)


class ResponseEventBuilder:
    """Small lifecycle/sequencing guard for one assistant response."""

    def __init__(
        self,
        provider: str | None,
        model: str | None,
        message_id: str | None = None,
        request_id: str | None = None,
    ):
        self.provider = provider
        self.model = model
        self.message_id = message_id or uuid.uuid4().hex[:12]
        self.request_id = request_id or uuid.uuid4().hex[:12]
        self.sequence = 0
        self._message_started = False
        self._message_terminal = False
        self._text_open = False
        self._reasoning_open = False
        self._media_open = False

    def event(self, event_type: ResponseEventType, **kwargs: Any) -> ResponseEvent:
        if self._message_terminal:
            raise RuntimeError("Cannot emit events after response termination")
        if event_type == ResponseEventType.MESSAGE_START:
            if self._message_started:
                raise RuntimeError("Response has already started")
            self._message_started = True
        elif not self._message_started:
            raise RuntimeError("message_start must be the first response event")
        ev = ResponseEvent(
            type=event_type,
            message_id=self.message_id,
            request_id=self.request_id,
            sequence=self.sequence,
            provider=self.provider,
            model=self.model,
            **kwargs,
        )
        self.sequence += 1
        if event_type in {ResponseEventType.MESSAGE_END, ResponseEventType.ERROR}:
            self._message_terminal = True
        return ev

    def message_start(self) -> ResponseEvent:
        return self.event(ResponseEventType.MESSAGE_START)

    def text_start(self) -> ResponseEvent | None:
        if self._text_open:
            return None
        event = self.event(ResponseEventType.TEXT_START)
        self._text_open = True
        return event

    def text_delta(self, content: str) -> list[ResponseEvent]:
        if not content:
            return []
        events: list[ResponseEvent] = []
        start = self.text_start()
        if start is not None:
            events.append(start)
        events.append(self.event(ResponseEventType.TEXT_DELTA, content=content))
        return events

    def text_end(self) -> ResponseEvent | None:
        if not self._text_open:
            return None
        self._text_open = False
        return self.event(ResponseEventType.TEXT_END)

    def reasoning_delta(self, content: str) -> list[ResponseEvent]:
        if not content:
            return []
        events: list[ResponseEvent] = []
        if not self._reasoning_open:
            events.append(self.event(ResponseEventType.REASONING_START))
            self._reasoning_open = True
        events.append(self.event(ResponseEventType.REASONING_DELTA, content=content))
        return events

    def reasoning_end(self) -> ResponseEvent | None:
        if not self._reasoning_open:
            return None
        self._reasoning_open = False
        return self.event(ResponseEventType.REASONING_END)

    def media_start(self, kind: str, metadata: dict[str, Any] | None = None) -> ResponseEvent:
        """Open a media block for one streamed attachment (kind: "image"|"audio")."""
        if self._media_open:
            raise RuntimeError("Media block already open")
        self._media_open = True
        return self.event(
            ResponseEventType.MEDIA_START,
            metadata={"media_kind": kind, **(metadata or {})},
        )

    def media_delta(self, content: str, metadata: dict[str, Any] | None = None) -> ResponseEvent:
        """Stream a media chunk (base64 data or a partial data-URI)."""
        if not self._media_open:
            raise RuntimeError("media_delta outside a media block")
        return self.event(ResponseEventType.MEDIA_DELTA, content=content, metadata=metadata or {})

    def media_end(self, url: str | None = None, metadata: dict[str, Any] | None = None) -> ResponseEvent:
        """Close the media block; url points at the finished attachment."""
        if not self._media_open:
            raise RuntimeError("media_end without media_start")
        self._media_open = False
        return self.event(
            ResponseEventType.MEDIA_END,
            metadata={"media_url": url, **(metadata or {})} if url else (metadata or {}),
        )

    def usage(self, usage: UsageInfo) -> ResponseEvent:
        return self.event(ResponseEventType.USAGE, usage=usage)

    def message_end(self, finish_reason: FinishReason = FinishReason.STOP, metadata: dict[str, Any] | None = None) -> ResponseEvent:
        if self._reasoning_open or self._text_open or self._media_open:
            raise RuntimeError("Open response blocks must end before message_end")
        return self.event(ResponseEventType.MESSAGE_END, finish_reason=finish_reason, metadata=metadata or {})

    def error(self, error: NormalizedError) -> ResponseEvent:
        return self.event(ResponseEventType.ERROR, finish_reason=FinishReason.ERROR, error=error)


#: Secret patterns redacted from error text, log lines and audit summaries
#: (SG-0543/SG-0582/SG-0365). Keep in sync with ``contracts._SECRET_PATTERNS``:
#: ``tests/test_security_redaction.py::test_redaction_parity`` fails on drift.
#: This is the CANONICAL set (decision D-STAB3-1): ``llm.sanitize_error``
#: and ``hooks.redact_sensitive_hook`` delegate to :func:`redact_secrets`
#: instead of keeping private pattern lists, and ``memory/defense.py``
#: mirrors the coverage with (name, severity) metadata of its own.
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
    re.compile(r"sk-[a-zA-Z0-9-_]{20,}"),
    re.compile(r"sk-ant-[a-zA-Z0-9-_]{20,}"),
    # P51B2-C: {35,} — a longer run left its tail behind; and
    # Sangam's own enc:v1: stored-secret form (Fernet token)
    # rode through bare. Mirrored in contracts.
    re.compile(r"AIza[a-zA-Z0-9-_]{35,}"),
    re.compile(r"(enc:v1:)[A-Za-z0-9_\-]{40,}={0,2}"),
    re.compile(r"nvapi-[a-zA-Z0-9-_]{20,}"),
    re.compile(r"tgp_v1_[a-zA-Z0-9-_]{20,}"),
    re.compile(r"gsk_[a-zA-Z0-9-_]{20,}"),
    re.compile(r"sk-or-v1-[a-zA-Z0-9-_]{20,}"),
    re.compile(r"(?i)(bearer\s+)[^\s]+"),  # FIX3-REL parity: short bearer leaked
    # Vendor token prefixes (SG-0543: the 8-pattern set missed these).
    re.compile(r"gh[pousr]_[a-zA-Z0-9]{20,}"),
    re.compile(r"github_pat_[a-zA-Z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"xox[baprse](?:\.xox[bp])?-[A-Za-z0-9\-]{10,}"),
    re.compile(r"hf_[a-zA-Z0-9]{20,}"),
    re.compile(r"glpat-[a-zA-Z0-9\-_]{20,}"),
    # FIX2-REL: whole PEM block (body is the secret), Authorization
    # Basic, session/CSRF cookies, URL userinfo password — all rode
    # through verbatim before (see contracts mirror).
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----.*?-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----", re.DOTALL),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----(?:\s*[A-Za-z0-9+/=]{8,})+"),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----"),
    re.compile(r"(?i)(basic\s+)[A-Za-z0-9+/=]{8,}"),
    re.compile(r"(?i)((?:sangam_session|sangam_csrf|session_id|sessionid|connect\.sid)\s*=)[^\s;,]+"),
    re.compile(r"(://[^/\s:@]+:)[^/\s@]+(@)"),
    re.compile(r"(://:)[^/\s@]+(@)"),  # FIX4-SEC: empty-user DSN (redis://:pass@host)
    # Generic credential assignments: keep the key name, drop the value.
    # P33-AUTO-AGENT: labelled siblings (access_key/passcode/
    # verification_code/…) rode through this canonical set while
    # the workflow scrubber already knew them.
    re.compile(r"(?i)(?<![A-Za-z0-9_])((?:[a-z]{1,24}[_\-])?(?:api[_\-]?key|secret[_\-]?access[_\-]?key|secret[_\-]?key|master[_\-]?key|encryption[_\-]?key|signing[_\-]?key|private[_\-]?key|access[_\-]?key|accountkey|sharedaccesskey|sharedaccesssignature|secret|password|passwd|pwd|passphrase|pass[_\-]?code|token|credential|(?:totp|otp|mfa|auth)[_-]?code|otp|totp|pin|cookie|dsn|signature|sig|auth|webhook[_\-]?url|callback[_\-]?url|(?:verification|recovery|backup|security|pairing|access|mfa|two[_\-]?factor)[_\-]?code|(?:recovery|backup)[_\-]?phrase)\s*[:=]\s*['\"]?)[^\s,'\";\\]{4,}(['\"]?)"),
    # JWT-shaped tokens (three base64url segments, long middle segment).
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
    # P14-STRESS: share-link tokens ride in the URL path
    # (/notes/shared/<token>, /agents/shared/<token>), so request
    # logs carried a live credential. Keep the route, drop the token.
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

_SCRUB_TRIGGERS = tuple(
    "secret password passwd passphrase token credential auth cookie "
    "session bearer basic private seed mnemonic otp pin cvv cvc card "
    "iban ssn passport aadha maiden signature webhook key code licen "
    "activation serial certificate ssh pgp gpg jwt salt hash digest "
    "api access master encrypt signing recovery backup verification "
    "magic link url uri dsn connection account bank routing social "
    "security credit debit gift voter national driving hint answer "
    "question safe combination material paper authenticator factor "
    "birth conn mpin puk totp mfa csrf xsrf pem keystore pepper "
    "passkey kubeconfig xprv pat oauth grant biometric fingerprint "
    "kerberos keytab voice retina template imei imsi mac vin plate "
    "chassis entry atm tpin epin kms uid health insurance ifsc "
    "provisioning assertion scratch verifier saml iccid esim claim "
    "patient medical face touch screen lock member policy ration "
    "bitcoin presigned bluetooth driver pran abha tin 2fa pwd".split()
    # Suite A2: spaced "pass phrase" is a labelled form the
    # one-word "passphrase" trigger cannot see.
    + ["pass phrase"])
_CARD_SHAPE_RE = re.compile(
    r"(?<!\d)(?:\d{4}[ -]){3}\d{4}(?!\d)"
    r"|(?<!\d)\d{4}[ -]\d{6}[ -]\d{5}(?!\d)"
    r"|(?<!\d)\d{15,16}(?!\d)"
    r"|(?<!\d)[2-9]\d{3}[ -]\d{4}[ -]\d{4}(?!\d)"
    # Suite A2: bare lowercase PAN shape (abcde1234f).
    r"|\b[a-z]{5}[0-9]{4}[a-z]\b")
_PLAIN_CHARS_RE = re.compile(r"[a-z0-9 .\n\t\r]*\Z")


def _no_secret_shape(text: str) -> bool:
    """Suite Y1 perf: text of only lowercase/digits/spaces/dots, with
    no secret label, no card/aadhaar shape and no long mixed
    letter+digit run cannot match any labelled or bare-shape secret
    pattern (those need a label, a separator/prefix character, an
    uppercase shape, or a mixed token). Anything else takes the
    full scrub exactly as before."""
    if not _PLAIN_CHARS_RE.match(text):
        return False
    lowered = text.lower()
    if any(word in lowered for word in _SCRUB_TRIGGERS):
        return False
    if _CARD_SHAPE_RE.search(text):
        return False
    for match in re.finditer(r"[a-z0-9]{20,}", text):
        run = match.group(0)
        if any(ch.isdigit() for ch in run) and \
                any(ch.isalpha() for ch in run):
            return False
    return True


def redact_secrets(text: str) -> str:
    out = text or ""
    if _plain_text_needs_no_scrub(out) or _no_secret_shape(out):
        return out
    for pattern in _SECRET_PATTERNS:
        out = pattern.sub(
            lambda m: ((m.group(1) + "***REDACTED***") if m.lastindex else "***REDACTED***")
            + (m.group(2) if (m.lastindex or 0) >= 2 and m.group(2) else ""),
            out,
        )
    return out


#: Machine-pattern PII (SG-0148, decision D-S3). Free-form personal names
#: cannot be pattern-matched and are NOT claimed redacted here; the Doctor
#: export stays safe by construction (known fields + aggregate counts only).
_PII_PATTERNS = [
    # FIX25-SEC: labelled identity-document numbers rode through
    # except for their digit runs (the phone pattern below ate
    # the digits and left the letter prefix, e.g. "passport
    # number X[REDACTED]"), so these run before it. The label and
    # a digit in the value are required, so "passport is
    # required" and ordinary alphanumeric codes survive.
    re.compile(r"(?i)\bpassport\s*(?:number|no\.?|#)?\s*(?:is\s*)?[:=]?\s*(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{6,12}\b"),
    re.compile(r"(?i)\bdriving\s+licen[cs]e\s*(?:number|no\.?|#)?\s*(?:is\s*)?[:=]?\s*(?=[A-Za-z0-9\-]*\d)[A-Za-z0-9\-]{8,20}\b"),
    re.compile(r"(?i)\bvoter\s*(?:id|card)?\s*(?:number|no\.?|#)?\s*(?:is\s*)?[:=]?\s*[A-Za-z]{3}[0-9]{7}\b"),
    re.compile(r"(?i)\bifsc\s*(?:code)?\s*(?:is\s*)?[:=]?\s*[A-Z]{4}0[A-Z0-9]{6}\b"),
    # E-mail address. P17-PERF: the lookbehind anchors the match at
    # the start of the local-part run — without it the engine retried
    # at every character of a long run with no @ (50k chars = 3.4 s,
    # and this runs on every log record). Same matches: a match
    # starting mid-run is the same address with a longer local part.
    re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    # Phone: optional country code, 7+ digits with separators.
    # P17-PERF: group repetitions bounded {2,5} (was {2,}: digit
    # groups like "12 12 12 ..." backtracked quadratically, 1.3 s at
    # 12k chars; a real number needs at most 5 groups).
    re.compile(r"(?<!\d)(?:\+?\d[\s\-.]?)?(?:\(?\d{2,4}\)?[\s\-.]?){2,5}\d{3,4}(?!\d)"),
    # US SSN-like 123-45-6789.
    re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"),
    # Card-like: 15-16 digits, optionally grouped (13-digit millisecond
    # timestamps are deliberately excluded to avoid redacting timings).
    re.compile(r"(?<!\d)(?:\d[ -]?){15,16}(?!\d)"),
    # IPv4 address.
    re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)"),
    # FIX20-SEC: Indian PAN (ABCDE1234F shape) and UPI handles
    # (name@okhdfcbank — no dotted TLD, so the e-mail pattern
    # above never matched them). UPI suffixes are the known
    # bank/app handles only, so user@host and code decorators
    # survive.
    # P51B6-B: lowercase PAN ("abcde1234f", how people type
    # it) rode through; shape is distinctive enough either case.
    re.compile(r"\b[A-Za-z]{5}[0-9]{4}[A-Za-z]\b"),
    # FIX26-SEC: GSTIN (state + PAN + entity + Z + check) rode
    # through — the PAN pattern needs a word boundary the GSTIN
    # prefix/suffix deny it.
    # RAG-C: typed lowercase, a GSTIN rode through (the PAN
    # pattern needs a boundary the GSTIN prefix denies it).
    re.compile(r"(?i)\b[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b"),
    # FIX21-SEC: IPv6 (full and ::-compressed forms). The :: or
    # 7-colon shape is required, so times (12:34:56) and MAC
    # addresses (5 colons) survive.
    re.compile(r"(?<![0-9A-Za-z:])(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}(?![0-9A-Fa-f:])"),
    re.compile(r"(?<![0-9A-Za-z:])(?:[0-9A-Fa-f]{1,4}:){1,7}:(?:[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4})*)?(?![0-9A-Fa-f:])"),
    re.compile(r"(?<![0-9A-Za-z:])::[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4})*(?![0-9A-Fa-f:])"),
    re.compile(r"(?i)(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{2,}@(?:okhdfcbank|okicici|okaxis|oksbi|okbizaxis|paytm|ybl|ibl|axl|upi|apl|waicici|wahdfcbank|waaxis|wasbi|jio|axisbank|hdfcbank|icici|kotak|yesbank|idfcbank|federal|indus|barodampay)\b"),
    # FIX23-SEC: a labelled date of birth ("dob: 1990-01-15",
    # "born on 15/01/1990") rode through — the phone pattern
    # needs more digit groups than a date has. The label is
    # required, so ordinary dates in logs survive.
    re.compile(r"(?i)\b(?:dob|date of birth|birth ?date|born on)\s*(?:is\s*)?[:=]?\s*(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2} [A-Za-z]{3,9} \d{4}|[A-Za-z]{3,9} \d{1,2},? \d{4})"),
]


# RAG-C: a lowercase-typed IBAN is the same account number; the
# mod-97 check below still keeps mere look-alikes readable.
_IBAN_CANDIDATE = re.compile(
    r"(?i)\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,3})?\b")


def _iban_valid(candidate: str) -> bool:
    """ISO 13616 mod-97 check — only a real IBAN is redacted, so
    grouped order/reference codes that merely look IBAN-shaped
    survive (FIX13-SEC)."""
    compact = candidate.replace(" ", "").upper()
    if not 15 <= len(compact) <= 34:
        return False
    rearranged = compact[4:] + compact[:4]
    remainder = 0
    for char in rearranged:
        digits = char if char.isdigit() else str(ord(char) - 55)
        for digit in digits:
            remainder = (remainder * 10 + int(digit)) % 97
    return remainder == 1


def redact_pii(text: str) -> str:
    """Redact machine-pattern PII (e-mail, phone, SSN-like, card-like, IPv4).

    See D-S3: personal names are out of scope for pattern redaction.
    """
    out = text or ""
    # IBAN first: the phone/card patterns would otherwise eat its
    # digit groups and leave the country/check prefix behind.
    out = _IBAN_CANDIDATE.sub(
        lambda m: "[REDACTED]" if _iban_valid(m.group(0)) else m.group(0),
        out)
    for pattern in _PII_PATTERNS:
        out = pattern.sub("[REDACTED]", out)
    return out


def redact_secrets_and_pii(text: str) -> str:
    """Redact both secrets and machine-pattern PII (log/audit boundary)."""
    return redact_pii(redact_secrets(text))


def normalize_finish_reason(reason: Any) -> FinishReason:  # noqa: PLR0911
    # FIX43-A: providers spell the same stop many ways ("MAX_TOKENS",
    # "model_context_window_exceeded", "max-completion-tokens").
    # Anything unrecognised read as UNKNOWN, so a length-cut reply
    # looked finished — silent incomplete, the owner's snake game.
    # FIX44-B: camelCase ("maxTokens") and the *_reached /
    # truncated / eos / tool_call spellings still read UNKNOWN.
    raw_value = str(reason or "").strip()
    value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", raw_value)
    value = value.lower().replace("-", "_").replace(" ", "_")
    value = re.sub(r"_+", "_", value).strip("_")
    # FIX46-B: enum/dotted spellings ("FinishReason.LENGTH",
    # "finish_reason.length", "STOP.") read UNKNOWN.
    value = value.rstrip(".")
    # FIX50-B: special-token spelling "<|endoftext|>".
    value = value.strip("<|>")
    for _prefix in ("finish_reason.", "finishreason_",
                    "finish_reason_"):
        if value.startswith(_prefix):
            value = value[len(_prefix):]
            break
    if value in {"stop", "end_turn", "done", "complete", "completed",
                 "eos", "end_of_turn", "stop_sequence", "finished",
                 "end", "normal", "success", "eos_token",
                 "stop_token", "end_of_sequence", "finished_ok",
                 # FIX50-B: eos_token_id/endoftext spellings.
                 "eos_token_id", "endoftext", "end_of_text",
                 # P51B2-C: <|im_end|> (strip leaves im_end),
                 # eot, turn/generation complete.
                 "im_end", "eot", "turn_complete",
                 "generation_complete"}:
        return FinishReason.STOP
    if value in {"length", "max_tokens", "max_output_tokens", "token_limit",
                 "max_completion_tokens", "output_limit", "output_token_limit",
                 "context_length_exceeded", "model_context_window_exceeded",
                 "context_window_exceeded", "max_context_length",
                 "token_limit_reached", "max_tokens_reached", "truncated",
                 "incomplete", "context_length", "context_exceeded",
                 "output_token_limit_reached", "generation_truncated",
                 "hit_token_limit", "limit_reached", "max_length",
                 "length_limit", "too_long", "over_length",
                 "exceeded_max_tokens", "max_token", "token_cap",
                 "output_truncated", "response_truncated",
                 # FIX45-B: context_window / window_exceeded /
                 # budget_exceeded read UNKNOWN (length-cut
                 # looked finished).
                 "context_window", "window_exceeded",
                 "budget_exceeded", "max_context",
                 "generation_limit", "reply_too_long",
                 # FIX46-B: max_new_tokens & friends.
                 "max_new_tokens", "max_tokens_exceeded",
                 "token_budget_exceeded", "context_limit",
                 "input_too_long", "prompt_too_long",
                 "length_limit_reached", "output_limit_reached",
                 "completion_limit", "num_predict",
                 "max_generation_tokens",
                 # FIX50-B: reached/exceeded/budget/overflow
                 # and request-size spellings.
                 "max_output_tokens_reached",
                 "output_tokens_exceeded", "token_budget",
                 "context_limit_exceeded", "context_overflow",
                 "generation_limit_reached", "response_too_long",
                 "max_seq_len", "input_limit",
                 "request_too_large", "payload_too_large",
                 # P51B2-C: bare length_reached /
                 # exceeded_token_limit read UNKNOWN.
                 "length_reached", "exceeded_token_limit"}:
        return FinishReason.LENGTH
    if value in {"tool_calls", "tool_use", "function_call", "tool",
                 "tool_call", "function_calls", "tool_result",
                 "pause_turn", "malformed_function_call",
                 "unexpected_tool_call", "waiting_for_tool",
                 "requires_action", "action_required",
                 # FIX47-B: bare pause twin of pause_turn.
                 "pause", "paused",
                 # FIX50-B: tool-choice/invoke spellings.
                 "tool_choice", "function_calling",
                 "invoke_tool", "tool_execution"}:
        return FinishReason.TOOL
    if value in {"cancelled", "canceled", "abort", "aborted",
                 "cancelled_by_user", "user_cancelled",
                 "aborted_by_user", "interrupted", "stopped_by_user",
                 # FIX45-B: disconnect/connection_lost.
                 "disconnect", "disconnected", "connection_lost",
                 "client_disconnected", "user_stopped",
                 "generation_stopped", "terminated", "halted",
                 # FIX47-B: user_cancel / bare cancel twins.
                 "user_cancel", "cancel", "cancel_by_user",
                 "stop_by_user", "client_cancelled",
                 # FIX48-B: user_stop/manual_stop/interrupt/
                 # client_disconnect read UNKNOWN.
                 "user_stop", "manual_stop", "interrupt",
                 "client_disconnect", "killed",
                 # FIX50-B: abort spellings.
                 "user_abort", "abort_by_user",
                 "request_cancelled", "client_abort"}:
        return FinishReason.CANCELLED
    if value in {"content_filter", "safety", "blocked", "recitation",
                 "safety_filter", "refusal", "content_filtered",
                 "blocked_by_safety", "filtered", "moderation",
                 # FIX45-B: refused/content_policy/harmful.
                 "refused", "content_policy", "harmful",
                 "policy_violation", "unsafe",
                 # FIX46-B: Gemini/Anthropic safety spellings.
                 "prohibited_content", "blocklist", "spii",
                 "image_safety", "safety_block",
                 "blocked_content", "model_refusal",
                 "sensitive_content", "no_image",
                 # FIX47-B: bare policy twin of content_policy.
                 "policy", "policy_block", "guardrail",
                 "guardrail_block", "jailbreak",
                 # FIX48-B: harm/self_harm and Gemini image
                 # safety spellings read UNKNOWN.
                 "harm", "self_harm", "image_prohibited_content",
                 "image_recitation", "image_other",
                 "hate", "violence", "sexual", "harassment",
                 # FIX49-B: copyright/plagiarism and the
                 # hate/violence compound spellings.
                 "copyright", "copyrighted_content",
                 "plagiarism", "hate_speech",
                 "violent_content",
                 # FIX50-B: blocked/toxicity spellings.
                 "safety_blocked", "content_blocked",
                 "policy_blocked", "moderation_block",
                 "toxicity", "profanity", "sexual_content",
                 "hateful_content", "spam"}:
        return FinishReason.CONTENT_FILTER
    if value in {"error", "failed", "error_occurred",
                 "failed_to_generate", "failure", "exception",
                 # FIX45-B: timeout/rate-limit/quota are errors,
                 # not an unknown (possibly finished) stop.
                 "timeout", "timed_out", "rate_limit",
                 "rate_limited", "quota", "quota_exceeded",
                 "overloaded", "unavailable",
                 # FIX46-B: provider error spellings.
                 "insufficient_quota", "server_error",
                 "internal_error", "service_unavailable",
                 "bad_gateway", "connection_error",
                 "network_error", "stream_error",
                 "premature_close", "deadline_exceeded",
                 "eof",
                 # FIX48-B: provider/api/auth/gateway error
                 # spellings and Gemini malformed/too-many-
                 # tool-calls read UNKNOWN.
                 "provider_error", "api_error", "auth_error",
                 "gateway_timeout", "malformed_response",
                 "too_many_tool_calls",
                 "missing_thought_signature",
                 "invalid_request", "bad_request",
                 # FIX49-B: model/account error spellings read
                 # UNKNOWN (a failed reply looked unfinished).
                 "model_not_found", "model_unavailable",
                 "not_found", "permission_denied",
                 "authentication_error", "billing_error",
                 # FIX50-B: *_error / balance / oom spellings.
                 "overloaded_error", "rate_limit_error",
                 "quota_error", "insufficient_balance",
                 "payment_required", "model_error",
                 "upstream_error", "internal_server_error",
                 "connection_closed", "premature_eof",
                 "generation_error", "inference_error",
                 "oom", "out_of_memory"}:
        return FinishReason.ERROR
    return FinishReason.UNKNOWN if value else FinishReason.STOP


def normalize_usage(raw: Any) -> UsageInfo | None:
    if raw is None:
        return None
    if hasattr(raw, "model_dump"):
        raw = raw.model_dump()
    elif not isinstance(raw, dict):
        raw = {k: getattr(raw, k) for k in dir(raw) if not k.startswith("_")}

    def _count(val: Any) -> int | None:
        # FIX45-B: bool is an int subclass —
        # prompt_tokens:true read as 1 token.
        # FIX46-B: a negative count is wrong shape too,
        # not -5 tokens billed/shown.
        # FIX47-B: some local providers send counts as digit
        # strings or integral floats ("10", 10.0) — the whole
        # usage read as None, so tokens vanished from the UI.
        # A non-integral float or an absurd count (>100M) is
        # wrong shape for that field only, never billed/shown.
        if isinstance(val, bool):
            return None
        if isinstance(val, int):
            return val if 0 <= val <= 100_000_000 else None
        if isinstance(val, float) and val.is_integer():
            return int(val) if 0 <= val <= 100_000_000 else None
        if isinstance(val, str) and re.fullmatch(r"\d{1,9}", val):
            return int(val)
        return None

    def first(*keys: str) -> int | None:
        for key in keys:
            count = _count(raw.get(key))
            if count is not None:
                return count
        return None

    def _detail(details: Any, key: str) -> int | None:
        # FIX46-B: cached/reasoning detail counts took bool
        # (True -> 1) and negatives verbatim.
        if isinstance(details, dict):
            return _count(details.get(key))
        return None

    # FIX49-B: some providers wrap the counts one level
    # down ({"usage": {...}} / Gemini usageMetadata) — the
    # whole usage read as None, tokens vanished from the UI.
    if isinstance(raw, dict):
        for _wrap in ("usage", "usageMetadata", "usage_metadata"):
            _inner = raw.get(_wrap)
            if isinstance(_inner, dict) and _inner:
                raw = {**_inner, **{
                    k: v for k, v in raw.items() if k != _wrap}}
                break
    prompt_details = raw.get("prompt_tokens_details") or raw.get("input_tokens_details") or {}
    completion_details = raw.get("completion_tokens_details") or raw.get("output_tokens_details") or {}
    # FIX48-B: Gemini camelCase usage (promptTokenCount /
    # candidatesTokenCount / totalTokenCount /
    # cachedContentTokenCount / thoughtsTokenCount) read as
    # no usage at all; flat cached_tokens/reasoning_tokens
    # are the detail shapes under their own names.
    usage = UsageInfo(
        input_tokens=first("input_tokens", "prompt_tokens",
                           "promptTokenCount", "inputTokens",
                           "input_token_count"),
        output_tokens=first("output_tokens", "completion_tokens",
                            "candidatesTokenCount",
                            "outputTokens", "output_token_count"),
        total_tokens=first("total_tokens", "totalTokenCount"),
        # FIX46-B: Anthropic cache_read_input_tokens is the
        # cached count under its own name.
        cached_input_tokens=_detail(prompt_details, "cached_tokens")
        if _detail(prompt_details, "cached_tokens") is not None
        else first("cache_read_input_tokens",
                   "cached_input_tokens", "cached_tokens",
                   "cachedContentTokenCount"),
        reasoning_tokens=_detail(completion_details,
                                 "reasoning_tokens")
        if _detail(completion_details, "reasoning_tokens")
        is not None
        else first("reasoning_tokens", "thoughtsTokenCount"),
    )
    # FIX47-B: a total smaller than input+output is wrong
    # shape (stale/partial provider math) — the parts are the
    # truth the user sees, so the total follows them. A larger
    # total may legitimately include reasoning/cache legs.
    if usage.input_tokens is not None \
            and usage.output_tokens is not None \
            and usage.total_tokens is not None \
            and usage.total_tokens < usage.input_tokens \
            + usage.output_tokens:
        usage.total_tokens = usage.input_tokens \
            + usage.output_tokens
    return usage if any(v is not None for v in usage.model_dump().values()) else None


_QUOTA_CODES = {"insufficient_quota", "billing_hard_limit_reached", "insufficient_balance",
                "insufficient_credits", "insufficient_funds", "payment_required",
                "credits_exhausted", "quota_exhausted"}
_RATE_CODES = {"rate_limit_exceeded", "rate_limit_error", "resource_exhausted"}

#: Fallback copy of the transient-error-code set for minimal
#: environments where :mod:`backend.providers.resilience` cannot be
#: imported. The canonical set is
#: ``backend.providers.resilience.TRANSIENT_ERROR_CODES``; keep the two
#: in sync (both are pinned by `tests/test_provider_resilience_contracts.py`).
_TRANSIENT_ERROR_CODES = frozenset({
    "overloaded",
    "server_error",
    "service_unavailable",
    "temporarily_unavailable",
    "internal_error",
})


def _provider_contract(provider: str | None):
    """Per-provider retry contract from ``resilience.py`` (lazy import).

    Returns ``(contract_or_None, transient_codes)``. The contract is
    None for unknown providers (the generic rules apply) and when the
    resilience module cannot be imported at all (standalone/minimal
    envs) — in that case the shared transient-code set still applies,
    so the generic 408/code rules hold everywhere.
    """
    try:
        from backend.providers.resilience import (
            PROVIDER_RETRY_CONTRACTS,
            TRANSIENT_ERROR_CODES,
        )
    except Exception:  # noqa: BLE001 — standalone/minimal envs
        return None, _TRANSIENT_ERROR_CODES
    contract = PROVIDER_RETRY_CONTRACTS.get(provider) if provider else None
    return contract, TRANSIENT_ERROR_CODES


def _is_retryable_server_status(status: int | None, contract) -> bool:
    """Whether an HTTP 5xx status is retryable (SG-0425).

    With a known provider the contract set decides — exotic 5xx such
    as 501 are NOT retried (they will not fix themselves). Without a
    known provider the historical generic 5xx range applies.
    """
    if status is None:
        return False
    if contract is not None:
        return status in contract.retryable_statuses
    return 500 <= status <= 599


def _retry_after_seconds(response: httpx.Response | None, provider_error: dict) -> int | None:
    header = getattr(response, "headers", {}).get("retry-after", "").strip()
    if re.fullmatch(r"[0-9]{1,7}", header):
        seconds = int(header)
        return seconds if 0 < seconds <= 604_800 else None
    if header and len(header) <= 64:
        try:
            timestamp = parsedate_to_datetime(header)
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=UTC)
            seconds = ceil((timestamp - datetime.now(UTC)).total_seconds())
            if 0 < seconds <= 604_800:
                return seconds
        except (TypeError, ValueError, OverflowError):
            pass
    details = provider_error.get("details")
    if isinstance(details, list):
        for item in details:
            if isinstance(item, dict) and item.get("@type") == "type.googleapis.com/google.rpc.RetryInfo":
                delay = item.get("retryDelay")
                if isinstance(delay, str) and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,9})?s", delay):
                    seconds = ceil(float(delay.removesuffix("s")))
                    if 0 < seconds <= 604_800:
                        return seconds
    return None


#: P51B120-A: the plain sentence for a provider failure no known
#: shape matched. The raw provider/internal text is logged
#: server-side (redacted) and never streamed to the main chat —
#: a wholly unknown message used to reach the person verbatim
#: (P51B117-A remaining), paths, ids and all.
_PLAIN_UNKNOWN_ERROR = (
    "The model could not answer. Your message is kept — try "
    "again, or pick another model.")

#: Sangam's own authored sentences that reach ``normalize_error``
#: as plain ValueError/RuntimeError (chat stream, key pool,
#: breaker, tool loop, model-id and output-cap guards). Each is
#: matched by its opening words and rebuilt as the constant on
#: the right, so nothing after the opening — typed or provider
#: text — can ride through. Category/retryable are untouched:
#: these stay UNKNOWN exactly as before, only the words change.
_PLAIN_AUTHORED_ERRORS = (
    ("the model stopped sending and did not answer",
     "The model stopped sending and did not answer. Your "
     "message is kept — send it again, or pick another model."),
    ("the provider connection ended before any reply arrived",
     "The provider connection ended before any reply arrived. "
     "Your message is kept — send it again."),
    ("the provider did not return the requested media",
     "The model did not return the media you asked for. Send "
     "again, or pick another model."),
    ("the reply did not contain a supported image or audio",
     "The reply did not include a picture or sound Sangam can "
     "show. Send again, or pick another model."),
    ("the provider returned no continuation text",
     "The model did not continue the reply. Send again to "
     "continue, or pick another model."),
    ("the provider returned no replacement reply",
     "The model did not write a replacement reply. Try again, "
     "or pick another model."),
    ("circuit breaker open",
     "That model kept failing, so Sangam is pausing it for a "
     "short while. Wait a moment, or pick another model and "
     "send again."),
    ("keys are unavailable for this account",
     "None of the saved keys for that model can be used right "
     "now. Re-enable or replace a key in Settings → Models, "
     "or pick another model."),
    ("unavailable tool",
     "The model tried to use something Sangam could not run, "
     "so this reply stopped. Send again, or pick another model."),
    ("valid tool continuation",
     "The model tried to use something Sangam could not run, "
     "so this reply stopped. Send again, or pick another model."),
    ("requested a tool that was not offered",
     "The model tried to use something Sangam could not run, "
     "so this reply stopped. Send again, or pick another model."),
    ("unknown provider",
     "That model could not be found. Pick another model in "
     "the model box, then send again."),
    ("invalid model id format",
     "That model could not be found. Pick another model in "
     "the model box, then send again."),
    ("static provider config missing",
     "That model could not be found. Pick another model in "
     "the model box, then send again."),
    ("ollama returned no visible text",
     "The local model finished without writing anything. Send "
     "again, raise the reply limit in Tune, or pick another "
     "model."),
)

#: Error types whose message Sangam authored for the person
#: (virtual-model guidance naming their own alias/combo, the
#: budget refusal, the privacy-filter stop). Matched by type
#: name + module so this low-level module imports none of them;
#: classification above still decides category/retryable, only
#: the authored words are restored over the generic shape text.
_AUTHORED_ERROR_TYPES = frozenset({
    ("VirtualModelError", "backend.auto_routing"),
    ("BudgetExceededError", "backend.budgets"),
    ("FilterBlockedError", "backend.declarative_ext"),
})


def _plain_unknown_message(msg: str) -> str:
    """Plain words for an unmatched provider/internal failure."""
    low = msg.lower()
    for opening, sentence in _PLAIN_AUTHORED_ERRORS:
        if opening in low:
            return sentence
    cap = re.search(r"supports at most ([\d,]{1,12}) output tokens", low)
    if cap:
        return (f"That model can write at most {cap.group(1)} "
                "tokens in one reply. Lower the reply limit in "
                "Tune, or pick another model.")
    if msg.strip():
        logger.debug("Provider error shown plainly in chat: %s",
                     msg[:500])
    return _PLAIN_UNKNOWN_ERROR


def normalize_error(  # noqa: PLR0912
    exc: BaseException, provider: str | None = None, model: str | None = None
) -> NormalizedError:
    response = getattr(exc, "response", None)
    # P7-6: an error response often carries the provider's quota
    # report (remaining/reset headers) — record it for routing.
    # Best-effort and account-scoped via the attempt context.
    if response is not None and provider:
        try:
            from .providers.quota_telemetry import record_headers_for_attempt

            record_headers_for_attempt(provider, getattr(response, "headers", None))
        except Exception:  # noqa: BLE001 — telemetry never breaks error handling
            pass
    status = getattr(response, "status_code", None) or getattr(exc, "status_code", None)
    status = status if type(status) is int and 100 <= status <= 599 else None
    msg = redact_secrets(str(exc))
    category = Errteamstegory.UNKNOWN
    retryable = False
    code = None
    provider_error = {}
    if response is not None:
        try:
            body = response.json()
            if isinstance(body, dict) and isinstance(body.get("error"), dict):
                provider_error = body["error"]
        except (ValueError, TypeError, AttributeError) + _httpx_excs("ResponseNotRead"):
            pass
    hints = [
        value.lower() for field in ("code", "type", "status")
        if isinstance(value := provider_error.get(field), str) and len(value) <= 64
    ]
    # Per-provider retry contract (SG-0425): consulted for
    # status-based retryability when the provider is known. The
    # transient-code rule below is generic (a transient code means
    # transient whatever the vendor).
    contract, transient_codes = _provider_contract(provider)
    transient_code = any(code in hint for hint in hints for code in transient_codes)
    supplied_message = provider_error.get("message")
    lower = (supplied_message[:2_000] if isinstance(supplied_message, str) else msg).lower()
    quota_code = next((hint for hint in hints if hint in _QUOTA_CODES), None)
    rate_code = next((hint for hint in hints if hint in _RATE_CODES), None)
    retry_after = _retry_after_seconds(response, provider_error) if status == 429 or rate_code else None
    # G1: "no credits" arrives under many statuses (402, 400, 429,
    # or a plain RuntimeError from a provider SDK) — the words, not
    # the status, decide. Telling a person with an empty balance to
    # "wait and retry" or "check the model name" sends them nowhere.
    billing = status == 402 or quota_code or any(indicator in lower for indicator in (
        "insufficient_quota", "insufficient balance", "credit balance is too low", "billing hard limit",
        "insufficient credits", "insufficient funds", "no credits", "out of credits",
        "out of funds", "payment required", "add credits", "balance is too low",
        "credits exhausted", "quota exhausted",
    ))
    quota = billing or (not (retry_after or rate_code) and ("quota exceeded" in lower or "current quota" in lower))
    if quota:
        category = Errteamstegory.QUOTA_EXCEEDED
        code = quota_code
        msg = ("The provider reached a usage or billing limit — it may be out of "
               "credits. Check your API account balance and limits, or pick "
               "another model.")
    elif "model_not_found" in hints or any(phrase in lower for phrase in (
            "do not have access to model", "does not have access to model",
            "no access to model", "not authorized to use model",
            "model is not available for your")):
        # G1: a 403 for a model the account cannot use is not a bad
        # key — "check your API key" sent the person to fix a key
        # that was fine. Name the model problem instead.
        category = Errteamstegory.MODEL_NOT_FOUND
        msg = ("That model is not available on your provider account. "
               "Pick another model, or check the model name in Settings.")
    elif status in {401, 403} or (status != 429 and not rate_code and any(
        indicator in lower for indicator in ("api key", "unauthorized", "authentication")
    )):
        category = Errteamstegory.AUTHENTICATION_ERROR
        msg = "The provider could not authenticate this request. Check the API key in Settings."
    elif status == 429 or rate_code or "rate limit" in lower:
        category = Errteamstegory.RATE_LIMIT
        code = rate_code
        retryable = True
        msg = "The provider is limiting requests."
        if retry_after:
            msg += f" Wait at least {retry_after} seconds before retrying."
        else:
            # RI-F: surfaces other than chat show this message as
            # the whole guidance; it named no next step.
            msg += " Wait a moment, then try again."
    elif "not downloaded in ollama yet" in lower:
        # FIX4 seam: Sangam's own plain local-model words (P38) name
        # the exact next step (ollama pull); the generic provider
        # wording below erased it. Keep the message, fix category.
        category = Errteamstegory.MODEL_NOT_FOUND
    elif "could not connect to ollama" in lower:
        category = Errteamstegory.NETWORK_ERROR
        retryable = True
    elif "ollama on this computer took too long" in lower:
        category = Errteamstegory.TIMEOUT
        retryable = True
    elif status == 404 or "model not found" in lower or "does not exist" in lower or "not available" in lower:
        category = Errteamstegory.MODEL_NOT_FOUND
        # FIX4-REL: plain recovery wording for every category below;
        # the raw provider/OS text ("Name or service not known",
        # "timed out") told a beginner nothing about what to do.
        msg = ("That model is not available from the provider. "
               "Pick another model, or check the model name in Settings.")
    elif status == 408:
        # HTTP 408 Request Timeout is transient by definition (SG-0425):
        # retryable for every provider, known or unknown.
        category = Errteamstegory.TIMEOUT
        retryable = True
        msg = "The provider request timed out."
    elif isinstance(exc, (TimeoutError,) + _httpx_excs("TimeoutException")) or "timeout" in lower or "timed out" in lower:
        category = Errteamstegory.TIMEOUT
        retryable = True
        msg = ("The provider took too long to answer and the request "
               "timed out. Your message is kept — try again, or pick "
               "a faster or local model.")
    elif isinstance(exc, _httpx_excs("NetworkError")) or any(
            phrase in lower for phrase in (
                "connection error", "connection refused",
                "connection reset", "connection closed",
                "connection aborted", "connection terminated",
                "peer closed", "server disconnected",
                "remote protocol", "failed to connect",
                "network error", "network is unreachable",
                "name or service not known", "nodename nor servname")):
        # Narrow phrases only: bare "connection" also matches
        # Sangam's own plain empty-stream wording ("connection ended
        # before any reply arrived"), which must pass through.
        category = Errteamstegory.NETWORK_ERROR
        retryable = True
        msg = ("Sangam could not reach the provider — check your "
               "internet connection, or use a local model. Your "
               "message is kept.")
    elif status and _is_retryable_server_status(status, contract):
        category = Errteamstegory.PROVIDER_UNAVAILABLE
        retryable = True
        msg = ("The provider is having trouble right now. Your "
               "message is kept — wait a moment and try again, or "
               "pick another model.")
    elif "context" in lower and (
            "length" in lower or "token" in lower or "fit" in lower):
        # Suite X: Sangam's own oversized-resume sentence
        # ("...do not fit this model's context") fell through
        # to the generic unknown message, hiding the fit
        # problem and its next step from the person.
        category = Errteamstegory.CONTEXT_LENGTH
        msg = ("This conversation is too long for that model. "
               "Start a new chat, shorten the message, or pick a "
               "model with a larger context.")
    elif "content filter" in lower or "safety" in lower or "blocked" in lower:
        category = Errteamstegory.CONTENT_FILTER
        msg = ("The provider blocked this request with its safety "
               "filter. Reword the message, or pick another model.")
    elif "json" in lower or "stream" in lower or "chunk" in lower:
        category = Errteamstegory.STREAM_ERROR
        msg = ("The provider's reply was interrupted or unreadable. "
               "Your message is kept — try again.")
    elif status and 400 <= status <= 499:
        category = Errteamstegory.INVALID_REQUEST
        msg = ("The provider refused this request as invalid. "
               "Check the model and settings, then try again.")
    else:
        # P51B120-A: no known shape matched — the raw provider
        # or internal text never reaches the main chat (or any
        # other surface reading this event). Sangam's authored
        # sentences are rebuilt plainly; the rest is one calm
        # generic, with the redacted raw text in the server log.
        msg = _plain_unknown_message(msg)
    if transient_code and category not in {
        Errteamstegory.AUTHENTICATION_ERROR, Errteamstegory.QUOTA_EXCEEDED,
        Errteamstegory.MODEL_NOT_FOUND, Errteamstegory.CONTEXT_LENGTH,
        Errteamstegory.CONTENT_FILTER,
    }:
        # A provider transient error code (overloaded / server_error /
        # ...) is retryable whatever the HTTP status (SG-0425) — except
        # where a more specific non-retryable category already matched
        # (auth, quota, model-not-found, context, content filter). The
        # provider's own code is more truthful than a bare 4xx status,
        # so an INVALID_REQUEST carrying one becomes PROVIDER_UNAVAILABLE.
        retryable = True
        if category in {Errteamstegory.UNKNOWN, Errteamstegory.INVALID_REQUEST}:
            category = Errteamstegory.PROVIDER_UNAVAILABLE
            msg = ("The provider is having trouble right now. Your "
                   "message is kept — wait a moment and try again, "
                   "or pick another model.")
    if (type(exc).__name__, type(exc).__module__) in _AUTHORED_ERROR_TYPES:
        authored = redact_secrets(str(exc)).strip()
        if authored:
            msg = authored[:500]
    return NormalizedError(
        category=category,
        message=msg or _PLAIN_UNKNOWN_ERROR,
        retryable=retryable,
        provider=provider,
        model=model,
        status=status,
        code=code,
        retry_after_seconds=retry_after if category == Errteamstegory.RATE_LIMIT else None,
    )


