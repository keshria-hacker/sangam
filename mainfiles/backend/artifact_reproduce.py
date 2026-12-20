"""backend/artifact_reproduce.py — artifact reproduce manifest (Phase 3 P3-48, #78 heretic).

The ``reproduce.json`` analogy: every generated artifact stores its
full recipe — prompt, model, seed, params, source version — so the
exact artifact can be rebuilt on demand. Design reference only
(AGPL-3.0, no heretic code copied).

Storage (D-P48-3): no new DB table and no Alembic revision in this
batch. ``Artifact`` / ``ArtifactVersion`` have no metadata/JSON column,
so a DB-native ``reproduce`` field genuinely needs a new column — that
is flagged to the coordinator as the cleaner long-term home. For this
batch the manifest rides the existing locked ``json_store`` mechanism
(the same one ``feature_flags`` / ``hook_monitor`` use): one store
file, ``mainfiles/history/artifact_reproduce.json`` (overridable with
``SANGAM_ARTIFACT_REPRODUCE_STORE`` for tests), keyed by artifact id.
Reads are owner-checked through the artifact row by the routes, so the
store itself never leaks across accounts. Manifests are saved only
after the artifact row commits; deleting an artifact deletes its
manifest entry.

Reproduce (``reproduce_artifact``) is READ-ONLY: it re-runs the
recorded recipe deterministically through the existing
``regenerate_content`` seam and compares the rebuild byte-for-byte
with the artifact's current content. It creates no new version and
reports ``match`` only on a byte-identical rebuild; anything else is
``differs`` with a diff summary. A recipe with no deterministic
rebuild path (it needs a live model call — prompt/model recorded but
no source text or rows) reports ``differs`` with that reason, never a
match and never an invented rebuild.
"""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from .artifact_capability import ARTIFACT_TYPES, regenerate_content
from .config import APP_VERSION, BASE_DIR
from .json_store import atomic_update, read_json_cached
from .line_diff import unified_diff  # P28-PERF: bounded diff

_DEFAULT_STORE = BASE_DIR / "history" / "artifact_reproduce.json"
_DIFF_LINE_LIMIT = 40
_DIFF_CHAR_LIMIT = 8_000


def store_path() -> Path:
    """Manifest store path; env-overridable so tests use a scratch file."""
    override = os.environ.get("SANGAM_ARTIFACT_REPRODUCE_STORE")
    return Path(override) if override else _DEFAULT_STORE


class ReproduceManifest(BaseModel):
    """The full recipe for one generated artifact.

    ``prompt`` / ``model`` / ``seed`` / ``params`` are the generation
    inputs as the caller gave them; anything unknown stays ``None``
    (never invented). ``source_version`` is the Sangam version that
    generated the artifact. ``source_text`` / ``rows`` are the
    deterministic rebuild inputs when the artifact was derived from
    one (diagram source, chart rows); without them the recipe needs a
    live model call and cannot be rebuilt deterministically.
    """

    kind: str = "artifact"
    prompt: str | None = None
    model: str | None = None
    seed: int | None = None
    params: dict = Field(default_factory=dict)
    source_version: str = APP_VERSION
    source_text: str | None = None
    rows: list[dict] | None = None

    def display_lines(self) -> list[tuple[str, str]]:
        """Human-readable (label, value) rows; unknowns read "unknown"."""
        params = self.params or {}
        extra = ", ".join(
            f"{key}: {value}" for key, value in sorted(params.items()) if value is not None
        )
        return [
            ("Prompt", self.prompt or "unknown"),
            ("Model", self.model or "unknown"),
            ("Seed", str(self.seed) if self.seed is not None else "unknown"),
            ("Parameters", extra or "unknown"),
            ("Source version", self.source_version or "unknown"),
            (
                "Rebuildable",
                "yes"
                if self.source_text is not None or self.rows is not None
                else "no — needs a live model call",
            ),
        ]


def build_manifest(  # noqa: PLR0913 — one builder call, all recipe inputs named; a params object would hide them
    *,
    kind: str = "artifact",
    prompt: str | None = None,
    model: str | None = None,
    seed: int | None = None,
    params: dict | None = None,
    source_text: str | None = None,
    rows: list[dict] | None = None,
) -> ReproduceManifest:
    """Build a manifest from generation inputs; unknowns stay ``None``."""
    return ReproduceManifest(
        kind=kind,
        prompt=(prompt or "").strip() or None,
        model=model,
        seed=seed,
        params={k: v for k, v in (params or {}).items() if v is not None},
        source_version=APP_VERSION,
        source_text=source_text,
        rows=rows,
    )


def manifest_from_dict(data: Any) -> ReproduceManifest | None:
    """Parse a stored manifest dict; ``None`` when there is none or it
    is malformed — a bad stored manifest is "unknown", never fatal."""
    if not isinstance(data, dict) or not data:
        return None
    try:
        return ReproduceManifest.model_validate(data)
    except Exception:  # noqa: BLE001 — a bad stored manifest is unknown, not fatal
        return None


def _empty_store() -> dict[str, Any]:
    return {"version": 1, "artifacts": {}}


def save_manifest(artifact_id: str, manifest: ReproduceManifest) -> ReproduceManifest:
    """Persist one artifact's manifest (atomic, locked). Call only
    after the artifact row has committed."""

    def _mutate(current: Any) -> tuple[Any, Any]:
        store = (
            current
            if isinstance(current, dict) and isinstance(current.get("artifacts"), dict)
            else _empty_store()
        )
        store["artifacts"][artifact_id] = manifest.model_dump(mode="json")
        return store, manifest

    atomic_update(store_path(), _mutate, default=_empty_store())
    return manifest


def load_manifest(artifact_id: str) -> ReproduceManifest | None:
    """Load one artifact's manifest, or ``None`` when it has none."""
    # FIX23-SPEED: stat-validated parsed cache — opening one
    # artifact no longer re-parses every manifest ever stored.
    store = read_json_cached(store_path(), _empty_store())
    if not isinstance(store, dict):
        return None
    artifacts = store.get("artifacts")
    if not isinstance(artifacts, dict):
        return None
    return manifest_from_dict(copy.deepcopy(artifacts.get(artifact_id)))


def delete_manifest(artifact_id: str) -> None:
    """Drop one artifact's manifest entry (best effort, on delete)."""

    def _mutate(current: Any) -> tuple[Any, None]:
        store = (
            current
            if isinstance(current, dict) and isinstance(current.get("artifacts"), dict)
            else _empty_store()
        )
        store["artifacts"].pop(artifact_id, None)
        return store, None

    atomic_update(store_path(), _mutate, default=_empty_store())

def delete_manifests(artifact_ids) -> None:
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


def _diff_summary(original: str, rebuilt: str) -> dict[str, Any]:
    """Unified-diff summary between original and rebuild (truncated)."""
    old_lines = (original or "").splitlines()
    new_lines = (rebuilt or "").splitlines()
    diff_lines = list(
        unified_diff(
            old_lines,
            new_lines,
            fromfile="original",
            tofile="rebuilt",
            lineterm="",
        )
    )
    added = sum(1 for line in diff_lines if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in diff_lines if line.startswith("-") and not line.startswith("---"))
    shown = diff_lines[:_DIFF_LINE_LIMIT]
    diff_text = "\n".join(shown)[:_DIFF_CHAR_LIMIT]
    return {
        "added_lines": added,
        "removed_lines": removed,
        "diff": diff_text,
        "truncated": len(diff_lines) > _DIFF_LINE_LIMIT
        or len("\n".join(diff_lines)) > _DIFF_CHAR_LIMIT,
    }


def reproduce_artifact(
    artifact_type: str,
    current_content: str,
    manifest: ReproduceManifest | None,
) -> dict[str, Any]:
    """Re-run the recorded recipe and compare with the current content.

    Returns ``{"outcome": "match" | "differs", "match": bool, ...}``.
    ``match`` is True ONLY when the rebuild is byte-identical to the
    current content. A recipe with no deterministic rebuild path, or
    a rebuild that raises, reports ``differs`` with the reason — never
    a match that did not happen. No version is created (read-only).
    """
    if manifest is None:
        return {
            "outcome": "differs",
            "match": False,
            "reason": "No reproduce manifest is stored for this artifact.",
            "diff_summary": None,
        }
    if artifact_type not in ARTIFACT_TYPES:
        return {
            "outcome": "differs",
            "match": False,
            "reason": f"Unknown artifact type: {artifact_type!r}.",
            "diff_summary": None,
        }
    if manifest.source_text is None and manifest.rows is None:
        return {
            "outcome": "differs",
            "match": False,
            "reason": (
                "This recipe has no deterministic rebuild path: it was "
                "generated by a model call (prompt/model recorded, seed "
                f"{manifest.seed if manifest.seed is not None else 'unknown'}) "
                "and re-running it needs a live provider. The stored "
                "content was not rebuilt."
            ),
            "diff_summary": None,
        }
    # SWARM-B-PERF: call-time import (see artifact_capability).
    from .document_capability import DocumentCapabilityError

    try:
        rebuilt = regenerate_content(
            artifact_type,
            current_content or "",
            source_text=manifest.source_text,
            rows=manifest.rows,
        )
    except DocumentCapabilityError as exc:
        return {
            "outcome": "differs",
            "match": False,
            "reason": f"The recorded recipe no longer rebuilds: {exc}",
            "diff_summary": None,
        }
    if rebuilt == (current_content or ""):
        return {
            "outcome": "match",
            "match": True,
            "reason": "Rebuild is byte-identical to the stored artifact.",
            "diff_summary": {"added_lines": 0, "removed_lines": 0, "diff": "", "truncated": False},
        }
    return {
        "outcome": "differs",
        "match": False,
        "reason": "Rebuild differs from the stored artifact.",
        "diff_summary": _diff_summary(current_content or "", rebuilt),
    }


__all__ = [
    "ReproduceManifest",
    "build_manifest",
    "delete_manifest",
    "load_manifest",
    "manifest_from_dict",
    "reproduce_artifact",
    "save_manifest",
    "store_path",
]
