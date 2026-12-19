"""text_preview.py — the one-line preview truncator, light.

FIX17-SPEED: ``truncate_preview`` lived at the end of
``backend.document`` (58 KB of extractors), so the eager
``backend.file_preview`` helper (chat attachments, P33-PERF)
compiled the whole document module at startup for a three-line
string function. It lives here now; ``backend.document``
re-exports the identical function, so existing importers are
unchanged.
"""
from __future__ import annotations


def truncate_preview(text: str, length: int = 300) -> str:
    text = text.strip()
    return text if len(text) <= length else text[:length].rstrip() + "…"
