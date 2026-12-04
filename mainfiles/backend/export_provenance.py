"""Ownership provenance carried by chat / project exports (SG-0094 / SG-0147).

Exports-owner-fields batch (2026-12-04): chat, project and memory
exports used to drop every owner field, so a re-imported legacy item
was silently re-owned by the importer. Exports now carry provenance
instead of re-owning on import — but only as an *opaque* signal:

* ``User.id`` is a random installation-local 12-hex value
  (``models.py:327``), so an owner id is NOT comparable across
  installations and must never be treated as cross-install identity.
  The portable signal is a legacy flag plus the opaque owner id;
  no owner identity (email, name) is ever exported.
* ``legacy`` means the item has no *effective* owner at all: no
  direct owner, and no project owner to inherit from. A chat that
  is ownerless in the direct column but lives in an owned project
  is NOT legacy — its effective owner is the project owner
  (``owner_kind == "project"``).
* ``owner_kind`` is ``"direct"`` when the direct owner column is
  set, ``"project"`` when ownership is inherited from the project,
  and ``"none"`` when there is no effective owner.
* ``owner_id`` is the effective owner's opaque id, omitted when
  there is none. Importers compare it for equality with their own
  id only; a mismatch never re-owns the item — it is imported
  ownerless instead.

Old exports carry no provenance at all; imports keep today's
importer-owned behaviour for them (already-exported files cannot
be fixed retroactively). This module is the single place that
builds and interprets the shape so the chat and project routes
cannot drift apart.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ExportProvenance(BaseModel):
    """Ownership provenance as carried in an export payload."""

    legacy: bool = False
    owner_kind: Literal["direct", "project", "none"] = "direct"
    owner_id: str | None = Field(default=None, max_length=32)


def chat_provenance(owner_id: str | None, project_user_id: str | None = None) -> dict:
    """Build the provenance dict for a chat from its direct and project owners.

    ``owner_id`` is the chat's direct ``Chat.owner_id`` (None for a
    legacy row); ``project_user_id`` is the owning user of the chat's
    project, if any. The effective owner is the direct owner when
    set, else the project owner, else None.
    """
    if owner_id is not None:
        return {"legacy": False, "owner_kind": "direct", "owner_id": owner_id}
    if project_user_id is not None:
        return {"legacy": False, "owner_kind": "project", "owner_id": project_user_id}
    return {"legacy": True, "owner_kind": "none", "owner_id": None}


def provenance_is_legacy(provenance: ExportProvenance | None) -> bool:
    """True only when the provenance explicitly says the item is legacy."""
    return provenance is not None and provenance.legacy is True


def provenance_owner_matches(provenance: ExportProvenance | None, user_id: str) -> bool:
    """True when the provenance names the given account as effective owner.

    A missing provenance (old export) is treated as "no information",
    not as a match — callers fall back to today's importer-owned
    behaviour for it. A legacy provenance never matches.
    """
    if provenance is None or provenance.legacy:
        return False
    return provenance.owner_id is not None and provenance.owner_id == user_id
