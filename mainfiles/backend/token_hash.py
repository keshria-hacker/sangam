"""token_hash.py — the single home for SHA-256 token hashing (SG-0592, D-CQ-8).

``auth.py``, ``lan_pairing.py`` and ``phone_approval.py`` each carried an
identical one-line ``_hash_token`` helper; ``lan_pairing`` even recorded
the duplication as a circular-import avoidance (``auth`` imports
``lan_pairing``, so ``lan_pairing`` could not import ``auth``). This leaf
module imports nothing from the app — stdlib only — so every caller can
import it without creating a cycle. Callers keep a ``_hash_token`` alias
for compatibility with existing imports and tests.
"""
from __future__ import annotations

import hashlib

__all__ = ["hash_token"]


def hash_token(token: str) -> str:
    """SHA-256 hex of a token (sessions, pairing codes, phone approvals)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
