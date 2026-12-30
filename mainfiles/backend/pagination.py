"""pagination.py — light list-pagination contract (Round O lane E).

``PaginationParams`` lived in ``backend.contracts`` (157 KB: error
envelope, run state machine, telemetry, artifact store), and the
eager chats route module imported it at startup — so cold start
compiled that whole module before first paint for one small model.
The class and ``paginate`` live here now; ``backend.contracts``
re-exports the identical objects, so existing importers are
unchanged, and contracts loads on first real use (the background
warm-up in ``backend.main`` already compiles it during
welcome/sign-in).
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

__all__ = ["PaginationParams", "paginate"]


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
