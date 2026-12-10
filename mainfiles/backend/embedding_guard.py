"""embedding_guard.py — embedding-consistency guard (Phase 3 P3-64).

PentAGI documents "Why Consistent Embedding Providers Matter":
stored vectors belong to the model that produced them, so changing
the embedding model without re-embedding silently corrupts retrieval.
Sangam adopts the rule as a correctness property (D-P64-5):

* The configured model is the identity in ``embeddings.py``
  (``EMBEDDING_MODEL_NAME`` / ``EMBEDDING_MODEL_VERSION``).
* The recorded baseline is one row in ``embedding_consistency``:
  ``{embedding_model, embedding_version, last_reembed_at}``.
* A configured model that differs from the recorded baseline is
  ``model_changed`` (blocked): approach retrieval degrades to
  keyword matching and surfaces the warning, never silently
  searching stale vectors.
* A fresh install with no baseline is ``never_recorded`` — a warning
  that prompts the operator to record the baseline, not a block.
* Recording a re-embed (``POST /api/memory/embedding-reembed``)
  writes the current configured model + now, clearing the block.

Migration note (wording for the coordinator's docs consolidation):
changing Sangam's embedding model requires a re-embed pass — re-embed
every stored vector with the new model, then record it with
``POST /api/memory/embedding-reembed``. Until the re-embed is
recorded, vector-backed retrieval is degraded and the guard reports
``model_changed``. A model change is a migration, never a silent
config change.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import AsyncSessionLocal, Base
from .embeddings import EMBEDDING_MODEL_NAME, EMBEDDING_MODEL_VERSION

logger = logging.getLogger("sangam.embedding_guard")

_SINGLETON_ID = "singleton"


class EmbeddingConsistency(Base):
    """The one-row baseline for the embedding guard."""

    __tablename__ = "embedding_consistency"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    embedding_model: Mapped[str] = mapped_column(Text)
    embedding_version: Mapped[str] = mapped_column(Text)
    last_reembed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC)
    )


def configured_embedding() -> dict[str, str]:
    """The embedding identity the code is actually using."""
    return {"model": EMBEDDING_MODEL_NAME, "version": EMBEDDING_MODEL_VERSION}


def check_consistency(
    *,
    configured_model: str,
    configured_version: str,
    recorded_model: str | None = None,
    recorded_version: str | None = None,
    last_reembed_at: Any = None,
) -> dict:
    """Pure guard check (D-P64-5).

    ``never_recorded`` warns but never blocks (fresh install);
    ``model_changed`` blocks vector-backed retrieval until a
    re-embed is recorded; ``ok`` means the configured model matches
    the recorded baseline.
    """
    if not recorded_model:
        return {
            "status": "never_recorded",
            "blocked": False,
            "configured_model": configured_model,
            "configured_version": configured_version,
            "recorded_model": None,
            "recorded_version": None,
            "last_reembed_at": None,
            "message": (
                "No embedding baseline recorded yet. Record one "
                "after the first re-embed pass so a later model "
                "change is caught instead of silently corrupting "
                "retrieval."
            ),
        }
    if recorded_model != configured_model or (recorded_version or "") != (configured_version or ""):
        return {
            "status": "model_changed",
            "blocked": True,
            "configured_model": configured_model,
            "configured_version": configured_version,
            "recorded_model": recorded_model,
            "recorded_version": recorded_version,
            "last_reembed_at": (
                last_reembed_at.isoformat()
                if isinstance(last_reembed_at, datetime)
                else last_reembed_at
            ),
            "message": (
                f"Embedding model changed ({recorded_model} "
                f"{recorded_version or ''} -> {configured_model} "
                f"{configured_version}): stored vectors belong to the old "
                "model. Re-embed every stored vector, then record the "
                "re-embed before vector-backed retrieval resumes."
            ),
        }
    return {
        "status": "ok",
        "blocked": False,
        "configured_model": configured_model,
        "configured_version": configured_version,
        "recorded_model": recorded_model,
        "recorded_version": recorded_version,
        "last_reembed_at": (
            last_reembed_at.isoformat()
            if isinstance(last_reembed_at, datetime)
            else last_reembed_at
        ),
        "message": "",
    }


async def get_consistency_status() -> dict:
    """The guard status for the currently configured model."""
    configured = configured_embedding()
    try:
        async with AsyncSessionLocal() as db:
            row = await db.get(EmbeddingConsistency, _SINGLETON_ID)
            if row is None:
                return check_consistency(
                    configured_model=configured["model"], configured_version=configured["version"]
                )
            return check_consistency(
                configured_model=configured["model"],
                configured_version=configured["version"],
                recorded_model=row.embedding_model,
                recorded_version=row.embedding_version,
                last_reembed_at=row.last_reembed_at,
            )
    except Exception:  # noqa: BLE001 — guard failure degrades, never breaks
        logger.warning("embedding guard status check failed", exc_info=True)
        return check_consistency(
            configured_model=configured["model"], configured_version=configured["version"]
        )


async def record_reembed(*, model: str | None = None, version: str | None = None) -> dict:
    """Record that a re-embed pass completed for the given model.

    Defaults to the currently configured model: the operator runs
    the re-embed pass, then calls this to clear the block. Never
    raises.
    """
    configured = configured_embedding()
    model = model or configured["model"]
    version = version or configured["version"]
    now = datetime.now(UTC)
    try:
        async with AsyncSessionLocal() as db:
            row = await db.get(EmbeddingConsistency, _SINGLETON_ID)
            if row is None:
                row = EmbeddingConsistency(
                    id=_SINGLETON_ID,
                    embedding_model=model,
                    embedding_version=version,
                    last_reembed_at=now,
                )
                db.add(row)
            else:
                row.embedding_model = model
                row.embedding_version = version
                row.last_reembed_at = now
            await db.commit()
    except Exception:  # noqa: BLE001
        logger.warning("record_reembed failed", exc_info=True)
    return check_consistency(
        configured_model=configured["model"],
        configured_version=configured["version"],
        recorded_model=model,
        recorded_version=version,
        last_reembed_at=now,
    )
