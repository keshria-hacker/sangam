"""Artifact render-check service (Phase 3 batch P3-55, D-P55-5/6, #29 taste-skill).

The finish-path wiring for the P3-53 render gate. Two halves:

1. ``run_artifact_render_check`` — the finish path itself. It runs the
   P3-53 gate (``finish_generated_html``) over one generated HTML page
   with the production server-side render (``render_browser``), no
   fixer (no server-side fixer exists; a model fixer is out of scope),
   and returns the gate outcome: ``done`` is True only when the gate
   passed — a fixable FAIL outstanding means ``done`` is False and the
   verdict is ``"not-converged"``, never a silent pass. A caller may
   pass its own ``render`` (tests do) instead of launching a browser.
   With a fixer supplied the gate runs up to its hard 3-round cap and
   still reports ``"not-converged"`` when the third round fails.
2. The latest-check store — the record of the last check per artifact,
   riding the existing locked ``json_store`` mechanism (the P3-48
   reproduce-manifest precedent): one store file,
   ``mainfiles/history/artifact_render_check.json`` (overridable with
   ``SANGAM_ARTIFACT_RENDER_CHECK_STORE`` for tests), keyed by artifact
   id. No new DB table, no Alembic revision. The record is bound to
   the artifact version it checked; readers surface it only for that
   version, so a stale verdict is never presented as current.

The route (``api_routes/artifacts_routes.py``) is the thin HTTP shell
over this module; the UI reads the stored record from
``GET /api/artifacts/{id}``.
"""
from __future__ import annotations

import copy
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import BASE_DIR
from .json_store import atomic_update, read_json_cached
from .render_browser import BrowserRenderSession
from .render_finish_gate import finish_generated_html

_DEFAULT_STORE = BASE_DIR / "history" / "artifact_render_check.json"


def store_path() -> Path:
    """Render-check store path; env-overridable so tests use a scratch file."""
    override = os.environ.get("SANGAM_ARTIFACT_RENDER_CHECK_STORE")
    return Path(override) if override else _DEFAULT_STORE


def _empty_store() -> dict:
    return {"artifacts": {}}


def run_artifact_render_check(html: str, *, render=None, fix=None,
                              source_values=None, label: str = "") -> dict:
    """Run the render finish gate over one generated HTML page.

    ``render`` defaults to the production server-side browser render
    (one Chromium session for the whole gate, all rounds). Returns the
    ``finish_generated_html`` outcome: ``{done, verdict, rounds, html,
    report, failing_rules, reason}`` — ``done`` True only on pass.
    """
    if render is None:
        with BrowserRenderSession() as session:
            return finish_generated_html(
                html, render=session, fix=fix,
                source_values=source_values, label=label)
    return finish_generated_html(
        html, render=render, fix=fix,
        source_values=source_values, label=label)


def build_record(artifact_id: str, version: int, outcome: dict) -> dict:
    """The storable summary of one gate outcome (no report body — the
    full per-width/per-rule report is returned by the route, not kept;
    the record is the verdict a later read surfaces)."""
    report = outcome.get("report") or {}
    return {
        "artifact_id": artifact_id,
        "version": version,
        "verdict": outcome.get("verdict"),
        "done": bool(outcome.get("done")),
        "rounds": outcome.get("rounds", 0),
        "failing_rules": list(outcome.get("failing_rules") or []),
        "reason": outcome.get("reason") or "",
        "counts": dict(report.get("counts") or {}),
        "checked_at": datetime.now(UTC).isoformat(),
    }


def save_render_check(artifact_id: str, version: int, outcome: dict) -> dict:
    """Persist the latest check for one artifact (atomic, locked)."""
    record = build_record(artifact_id, version, outcome)

    def _mutate(current: Any) -> tuple[Any, Any]:
        store = (
            current
            if isinstance(current, dict) and isinstance(current.get("artifacts"), dict)
            else _empty_store()
        )
        store["artifacts"][artifact_id] = record
        return store, record

    atomic_update(store_path(), _mutate, default=_empty_store())
    return record


def load_render_check(artifact_id: str) -> dict | None:
    """Load the latest check record for one artifact, or ``None``."""
    # FIX23-SPEED: stat-validated parsed cache (see json_store).
    store = read_json_cached(store_path(), _empty_store())
    if not isinstance(store, dict):
        return None
    artifacts = store.get("artifacts")
    if not isinstance(artifacts, dict):
        return None
    record = artifacts.get(artifact_id)
    if not isinstance(record, dict):
        return None
    # The cached store is shared; hand out a copy of the one record.
    return copy.deepcopy(record)


def delete_render_check(artifact_id: str) -> None:
    """Drop one artifact's render-check record (best effort, on delete)."""

    def _mutate(current: Any) -> tuple[Any, None]:
        store = (
            current
            if isinstance(current, dict) and isinstance(current.get("artifacts"), dict)
            else _empty_store()
        )
        store["artifacts"].pop(artifact_id, None)
        return store, None

    atomic_update(store_path(), _mutate, default=_empty_store())


def delete_render_checks(artifact_ids) -> None:
    """Drop many entries in ONE store rewrite (FIX12-PERF: the
    retention prune used to leave these behind entirely, and a
    per-id loop would rewrite the whole store per artifact)."""
    ids = {str(i) for i in artifact_ids}
    if not ids:
        return

    def _mutate(current):
        store = (
            current
            if isinstance(current, dict) and isinstance(current.get("artifacts"), dict)
            else _empty_store()
        )
        for artifact_id in ids:
            store["artifacts"].pop(artifact_id, None)
        return store, None

    atomic_update(store_path(), _mutate, default=_empty_store())
