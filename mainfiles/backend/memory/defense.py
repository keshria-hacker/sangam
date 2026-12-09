"""
memory/defense.py — Batch 9: retain-time PII/secret scan (the observation ledger
"Memory Defense" pattern, Sangam-native).

Runs BEFORE a fact, observation, or markdown note is stored. It never
calls a model and never invents content:

- ``allow``  — no sensitive pattern found; store as-is.
- ``redact`` — a low-severity pattern (e.g. an e-mail address) was
  found; the caller stores the redacted text and the finding list.
- ``block``  — a high-severity pattern (private key, token-like
  credential) was found; the caller must refuse the write.

Patterns reuse the vocabulary of ``contracts.redact_error_message``
(API-key/token/password shapes) plus private-key and bearer-token
shapes. This is a heuristic guard, not a guarantee: it catches
common accidental pastes, it does not prove text secret-free.
"""
from __future__ import annotations

import fnmatch
import re

# (name, pattern, severity) — severity "block" refuses the write,
# "redact" replaces the match with [REDACTED] and lets it through.
_PATTERNS: list[tuple[str, re.Pattern, str]] = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "block"),
    ("bearer_token", re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/=]{20,}"), "block"),
    ("api_key_assignment", re.compile(
        r"(?i)(api[_-]?key|secret|password|passwd|token)\s*[:=]\s*"
        r"['\"]?[A-Za-z0-9\-._~+/=]{16,}['\"]?"), "block"),
    ("aws_key", re.compile(r"AKIA[0-9A-Z]{16}"), "block"),
    ("github_token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), "block"),
    # D-STAB3-1/D-STAB3-2: same coverage as the canonical response_events
    # set (this list stays separate — it needs (name, severity) metadata
    # and block-vs-redact semantics the canonical list does not carry).
    ("openai_key", re.compile(r"sk-[A-Za-z0-9\-_]{20,}"), "block"),
    ("anthropic_key", re.compile(r"sk-ant-[A-Za-z0-9\-_]{20,}"), "block"),
    ("google_key", re.compile(r"AIza[A-Za-z0-9\-_]{35}"), "block"),
    ("nvidia_key", re.compile(r"nvapi-[A-Za-z0-9\-_]{20,}"), "block"),
    ("together_key", re.compile(r"tgp_v1_[A-Za-z0-9\-_]{20,}"), "block"),
    ("groq_key", re.compile(r"gsk_[A-Za-z0-9\-_]{20,}"), "block"),
    ("openrouter_key", re.compile(r"sk-or-v1-[A-Za-z0-9\-_]{20,}"), "block"),
    ("github_fine_token", re.compile(r"github_pat_[A-Za-z0-9_]{20,}"), "block"),
    ("slack_token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), "block"),
    ("huggingface_token", re.compile(r"hf_[A-Za-z0-9]{20,}"), "block"),
    ("gitlab_token", re.compile(r"glpat-[A-Za-z0-9\-_]{20,}"), "block"),
    ("jwt", re.compile(r"eyJ[a-zA-Z0-9\-_]{10,}\.eyJ[a-zA-Z0-9\-_]{10,}\.[a-zA-Z0-9\-_]{10,}"), "block"),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "redact"),
]

# Filenames that must never be packed or stored verbatim (the workspace pack-style
# security filter, shared by the packer in backend/research/pack.py).
SECRET_FILENAME_PATTERNS: tuple[str, ...] = (
    ".env", ".env.*", "*.pem", "*.key", "id_rsa*", "id_ed25519",
    "*credentials*", "*secret*", "*.p12", "*.pfx",
)


def secret_patterns() -> list[tuple[str, re.Pattern, str]]:
    """Return the shared (name, pattern, severity) list.

    The single source of truth for secret shapes: ``scan_text`` above
    and the P3-7 defensive scanner (``backend/security_scan.py``) both
    read this list, so a new secret shape is added once and both
    callers see it. Callers must apply each pattern to the ORIGINAL
    text (not sequentially-redacted text) when they need every shape
    that matches one line — ``scan_text`` redacts as it goes, so a
    second shape on the same line would be masked by the first.
    """
    return list(_PATTERNS)


def scan_text(text: str) -> dict:
    """Scan ``text``. Returns {action, redacted_text, findings}.

    ``findings`` is a list of {pattern, severity} — match VALUES are
    never echoed back, so a scan report cannot itself leak the secret.
    """
    findings: list[dict] = []
    redacted = text or ""
    action = "allow"
    for name, pattern, severity in _PATTERNS:
        if pattern.search(redacted):
            findings.append({"pattern": name, "severity": severity})
            # Mask the match in the returned text for BOTH severities:
            # "block" used to leave the secret in ``redacted_text`` even
            # though the module promises a scan report cannot itself leak
            # the secret. Callers discard the text on block anyway, so
            # this only makes the report safe to log or return.
            redacted = pattern.sub("[REDACTED]", redacted)
            if severity == "block":
                action = "block"
            elif action == "allow":
                action = "redact"
    return {"action": action, "redacted_text": redacted, "findings": findings}


def secret_filename(name: str) -> bool:
    """True when a filename looks like a credential store."""
    base = (name or "").rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(base, pat) or fnmatch.fnmatchcase(name, pat)
               for pat in SECRET_FILENAME_PATTERNS)
