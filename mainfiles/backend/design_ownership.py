"""Account ownership for generated Design projects.

Design files live on disk under ``designs/<project_id>/`` with no
ownership record of their own. This module is the single place that
decides who may read, preview, download, or write a design project:

* No ``design_projects`` row, or a row with ``owner_id`` NULL, is a
  legacy project. It stays readable by any authenticated account, the
  same compatibility rule the codebase already uses for legacy
  ownerless chats and uploads. No historic file is rewritten to
  establish this.
* A row with an owner is readable and writable only by that account.
  Any other authenticated account gets 403 from the serve route and a
  denied tool call from the Code Agent, before any file is read or
  written.
* The first authenticated Code Agent write to a legacy project, or an
  explicit ``POST /designs/{project_id}/claim``, records the writer as
  owner. Claiming never overwrites an existing owner.
* Claiming is recorded twice, never silent: the row itself (its
  ``owner_id``) and a durable audit row in ``security_audit``
  (action ``design.claim``, ``run_id`` carrying the project id — the
  audit table's only key). Only an actual transition writes an audit
  row; a no-op re-claim by the current owner writes nothing. This
  follows the file/chat claim precedent (``file_ownership.py`` /
  ``chat_ownership.py``); the Code Agent write path claims through the
  same function, so an implicit claim is audited the same way.

CSS ``@import``, JavaScript module imports, and dynamic asset requests
are out of scope here: the preview inliner leaves them untouched (see
``design_preview.py``), so they are served, if at all, only through the
same owner-checked ``/designs/{project_id}/{filename}`` route.
"""
from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

# Project ids minted by the Design Studio (``proj-<base36>-<random>``),
# the browser fixture (``proj-browser-fixture``), and ad-hoc fixtures
# (``fixture-project``). Keep this in step with the route validation in
# ``api_routes/code_agent_routes.py``.
_PROJECT_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")


def is_valid_design_project_id(project_id: str) -> bool:
    return bool(project_id) and bool(_PROJECT_ID_RE.fullmatch(project_id))


def design_project_id_from_path(path: str | None) -> str | None:
    """Return the design project id for a workspace path, or None.

    Accepts ``designs/<project>/...``, an absolute path containing a
    ``designs/<project>/`` segment, and Windows-style separators.
    A bare ``designs`` directory or a path with no ``designs`` segment
    has no single project, so it returns None.
    """
    if not isinstance(path, str) or not path:
        return None
    parts = [part for part in re.split(r"[\\/]+", path.strip()) if part not in ("", ".")]
    if "designs" not in parts:
        return None
    index = parts.index("designs")
    if index + 1 >= len(parts):
        return None
    project_id = parts[index + 1]
    return project_id if is_valid_design_project_id(project_id) else None


async def get_design_owner_id(db: Any, project_id: str) -> str | None:
    """Return the recorded owner id, or None for a legacy project.

    Returns None when there is no row, the row has no owner, the
    session is unavailable, or the lookup itself fails. Callers treat
    None as legacy (installation scope), never as an error.
    """
    if db is None or not is_valid_design_project_id(project_id):
        return None
    try:
        from .models import DesignProject

        row = await db.get(DesignProject, project_id)
        return row.owner_id if row is not None else None
    except Exception as exc:  # noqa: BLE001 — ownership must never break a read
        logger.warning("design ownership lookup failed for %s: %s", project_id, exc)
        return None


async def can_access_design(db: Any, project_id: str, user_id: str | None) -> bool:
    """True when ``user_id`` may read or write ``project_id``.

    Unauthenticated callers never pass this check; the serve route
    already rejects them with 401 before this is consulted. A legacy
    project (no owner) is open to any authenticated account.
    """
    if not user_id or not is_valid_design_project_id(project_id):
        return False
    owner_id = await get_design_owner_id(db, project_id)
    return owner_id is None or owner_id == user_id


async def claim_design_project(db: Any, project_id: str, owner_id: str | None) -> dict | None:
    """Record ``owner_id`` for ``project_id`` if it has no owner yet.

    Returns ``{"project_id", "owner_id", "legacy"}`` where ``legacy``
    says whether the project was ownerless before this call, or None
    when there is no session, no owner, or the project already belongs
    to someone else. An existing owner is never overwritten. The claim
    is committed so a later request on another session can see it; a
    commit failure rolls back and returns None instead of raising.
    A real transition (legacy project, or no row yet) also writes a
    ``design.claim`` row to ``security_audit`` in the same commit; a
    no-op re-claim by the current owner writes nothing.
    """
    if db is None or not owner_id or not is_valid_design_project_id(project_id):
        return None
    try:
        from .models import DesignProject
        from .security_guardrails import audit_row

        row = await db.get(DesignProject, project_id)
        if row is not None and row.owner_id is not None and row.owner_id != owner_id:
            return None
        legacy = row is None or row.owner_id is None
        if row is None:
            row = DesignProject(project_id=project_id, owner_id=owner_id)
            db.add(row)
        elif row.owner_id is None:
            row.owner_id = owner_id
        if legacy:
            # Durable audit record for the transition (see module
            # docstring): run_id carries the project id — the audit
            # table's only key — with the claim action. A no-op
            # re-claim by the current owner writes nothing.
            db.add(audit_row(
                run_id=project_id,
                user_id=owner_id,
                action="design.claim",
                summary=(f"Design project {project_id} claimed by "
                         f"{owner_id}; was legacy (owner NULL)."),
            ))
        await db.flush()
        await db.commit()
        return {"project_id": project_id, "owner_id": owner_id, "legacy": legacy}
    except Exception as exc:  # noqa: BLE001 — a failed claim must not break the run
        logger.warning("design ownership claim failed for %s: %s", project_id, exc)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001 — best effort after a failed claim
            pass
        return None
