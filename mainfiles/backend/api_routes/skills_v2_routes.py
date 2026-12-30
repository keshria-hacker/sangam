"""
api_routes/skills_v2_routes.py — Batch 5 skill-system endpoints.

Registers onto the existing skills router (from skills/api_skills.py),
so no main.py change is needed — api.py imports this module and the
skills router is already mounted at /api/skills.

  POST /skills/install            {source, version?} — hash-verified install + auto-scan
  POST /skills/install/dry-run    {source} — preview files+hashes, writes nothing
  POST /skills/verify             recompute lockfile hashes -> OK/MISMATCH per skill
  POST /skills/{name}/scan        server-side supply-chain / injection scan
  GET  /skills/{name}/checks      per-skill checks (frontmatter, links, parse, eval)
  POST /skills/{name}/run         approval-gated script execution (see below)
  POST /skills/packs/{pack}/pin   {version} — record pin in packs-lock.json
  DELETE /skills/packs/{pack}/pin — unpin
  POST /skills/recommend          {stack?} — stack-aware recommendations
  POST /skills/documents/generate {format, title, sections?, rows?} — file download
  POST /skills/documents/edit     {format, document_b64, find, replace} — edited file download
  POST /skills/scaffold           {name, description} — Agent Skills template scaffold (draft only)
  GET  /skills/{name}/conformance Agent Skills spec conformance verdict
  (GET /skills/template lives in api_skills.py, before the GET /{sid}
  route, so it is not shadowed by it — FastAPI matches routes in
  registration order.)
  (GET /skills/checks, GET /skills/lock and GET /skills/config-audit live
  in api_skills.py, before the GET /{sid} route, so they are not shadowed
  by it — FastAPI matches routes in registration order.)

Script execution approval flow (reuses the code agent's exact gate):
  1. POST /skills/{name}/run {script, args} -> 202 {status:
     "approval_needed", approval_id}
  2. POST /api/agent/approve/{approval_id} {approved: true}
     (the existing code-agent approval endpoint)
  3. POST /skills/{name}/run {approval_id} -> runs the script.
  Scripts run with python3 (venv interpreter) or bash only, inside a
  fresh temp cwd, with a 60s timeout and captured stdout/stderr.
  Scripts outside the skill dir, absolute-path escapes, and other
  interpreters are rejected. A hash MISMATCH blocks execution (403)
  until the skill is re-installed.
"""
from __future__ import annotations

import asyncio
import base64
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from backend.python_child import no_window_kwargs, script_argv
from backend.skills.conformance import (
    check_agent_skills_conformance,
    scaffold_skill,
)
from backend.skills.audit import audit_for, audit_summary, refresh_manifest
from backend.skills.docgen import (
    EXTENSIONS,
    MEDIA_TYPES,
    UNSUPPORTED_EDIT,
    UNSUPPORTED_GENERATE,
    edit_document,
    generate_document,
    normalize_format,
)
from backend.skills.packs import enable_pack
from backend.skills.recommend import (
    recommend as recommend_skills,
    skill_index_for_suggestions,
    suggest_for_project,
)
from backend.skills.registry import get_registry, reload_registry
from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, StrictBool

from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..code_agent import create_approval_gate, resolve_approval
from ..database import get_db
from ..resource_limits import MAX_SKILL_OUTPUT_CHARS, truncate_text
from ..response_events import redact_secrets_and_pii
from ..skills.api_skills import router
from ..skills.checklist import checklist_items_for_dir, validate_step_for_dir
from ..skills.scan import scan_skill_dir
from ..skills.verify import (
    assert_hash_ok,
    dry_run_install,
    file_hash,
    find_skill_dir,
    install_skill,
    is_user_skill_dir,
    pin_pack,
    remove_skill,
    run_skill_checks,
    skill_dependents,
    verify_lock,
)

# approval_id -> the account's reviewed script, arguments, and decision gate
_pending_skill_runs: dict[str, dict] = {}

_RUN_TIMEOUT_S = 60

# FIX9-SPEED: abandoned skill/bootstrap approvals accumulated
# forever (each first call minted an entry + a live gate, and
# nothing expired them — the FIX8-recorded remainder). Pending
# approvals now expire after 30 minutes and each store caps at
# 256, evicting oldest first; eviction resolves the gate as
# denied so the live-gate registry cannot leak either. A resumed
# expired/evicted approval is the same plain 404 as unknown.
_PENDING_MAX = 256
_PENDING_TTL_S = 1800.0


def _drop_pending(store: dict, approval_id: str) -> None:
    pending = store.pop(approval_id, None)
    if pending is not None:
        resolve_approval(approval_id, False,
                         owner_id=pending["gate"]["owner_id"])


def _remember_pending(store: dict, approval_id: str, entry: dict) -> None:
    now = time.monotonic()
    entry["created_at"] = now
    for stale_id, pending in list(store.items()):
        created = pending.get("created_at")
        if created is not None and now - created > _PENDING_TTL_S:
            _drop_pending(store, stale_id)
    store[approval_id] = entry
    while len(store) > _PENDING_MAX:
        # FIX31-BACKEND: evict the flooding owner's own oldest
        # pending first — one account minting approvals must not
        # evict (deny) another account's reviewed run.
        owner = entry["gate"].get("owner_id")
        victim = next(
            (pid for pid, pending in store.items()
             if pid != approval_id
             and pending["gate"].get("owner_id") == owner),
            next(iter(store)))
        _drop_pending(store, victim)


def _get_pending(store: dict, approval_id: str) -> dict | None:
    pending = store.get(approval_id)
    if pending is None:
        return None
    created = pending.get("created_at")
    if created is not None \
            and time.monotonic() - created > _PENDING_TTL_S:
        _drop_pending(store, approval_id)
        return None
    return pending


class InstallIn(BaseModel):
    source: str
    version: str = "1.0.0"
    # SB-07: signed preview token from /install/dry-run.
    preview_token: str = Field(default="", max_length=4000)


def _install_preview_digest(source: str, preview: dict) -> str:
    from ..preview_tokens import digest_of

    return digest_of({
        "source": str(Path(source).resolve()),
        "name": preview["name"],
        "files": preview["files"],
        "will_replace": preview["will_replace"],
    })


class RunIn(BaseModel):
    script: str | None = None
    args: list[str] = Field(default_factory=list)
    approval_id: str | None = None


class PinIn(BaseModel):
    version: str


class RecommendIn(BaseModel):
    stack: list[str] | None = None


class DocGenIn(BaseModel):
    format: str
    title: str = "Untitled"
    # P51B3-B: a plain ``content`` string is how people (and small
    # models) naturally ask; it used to be ignored and the file came
    # back empty with a success status. It becomes the first section.
    content: str = ""
    sections: list[dict] = Field(default_factory=list)
    rows: list[list] = Field(default_factory=list)


def _skill_dir_or_404(name: str) -> Path:
    skill_dir = find_skill_dir(name)
    if skill_dir is None:
        raise HTTPException(404, f"Skill not found: {name}")
    return skill_dir


def _resolve_script(skill_dir: Path, requested: str | None) -> Path:
    scripts_dir = skill_dir / "scripts"
    root = scripts_dir.resolve()
    if requested:
        if Path(requested).is_absolute() or ".." in Path(requested).parts:
            raise HTTPException(400, "Script path escapes the skill directory")
        candidate = (scripts_dir / requested).resolve()
        if root not in candidate.parents or not candidate.is_file():
            raise HTTPException(404, f"Script not found in skill: {requested}")
        return candidate
    if not scripts_dir.exists():
        raise HTTPException(404, "Skill has no scripts/ directory")
    for p in sorted(scripts_dir.iterdir()):
        candidate = p.resolve()
        if root in candidate.parents and candidate.is_file() and candidate.suffix in (".py", ".sh"):
            return candidate
    raise HTTPException(404, "Skill has no runnable script")


def _reviewed_script_hash(script: Path) -> str:
    try:
        return file_hash(script)
    except OSError as error:
        raise HTTPException(409, "The script is unavailable. Review the current skill before running it.") from error


def _invalidate_pending_skill_runs(name: str) -> list[str]:
    """Drop pending approval-gated runs for a skill being updated/removed.

    A script reviewed before its skill changed must never execute
    afterwards (SG-0101, D-SK-2): the pending gate is resolved as
    denied for its owning account, so a later resume with the old
    approval id gets a 404, not a run. Returns the invalidated ids.
    """
    invalidated: list[str] = []
    for approval_id, pending in list(_pending_skill_runs.items()):
        if pending["name"] != name:
            continue
        _pending_skill_runs.pop(approval_id, None)
        resolve_approval(approval_id, False,
                         owner_id=pending["gate"]["owner_id"])
        invalidated.append(approval_id)
    return invalidated


def _update_skill_sync(name: str, payload: InstallIn) -> dict:
    """Sync half of update (FIX12-PERF: filesystem walk/hash/scan
    ran on the event loop). Pending-run invalidation stays on the
    loop in the endpoint (it resolves asyncio gates)."""
    """Update an installed skill in place (SG-0101, D-SK-2).

    The unified update flow: the skill must already be installed, its
    installed hash must match the lock (a tampered install refuses —
    re-install via /install is the recovery), and the update source
    must name the same skill. Re-installs in place (same install +
    lock rewrite as /install) and reports the scan + whether anything
    changed. Pending approval-gated runs for the skill are invalidated.
    """
    skill_dir = find_skill_dir(name)
    if skill_dir is None:
        raise HTTPException(404, f"Skill not found: {name}")
    if not is_user_skill_dir(skill_dir):
        raise HTTPException(
            409, f"Skill {name!r} is a bundled pack skill; update its pack instead")
    ok, reason = assert_hash_ok(name)
    if not ok:
        raise HTTPException(403, reason)
    source = Path(payload.source)
    if not source.is_dir():
        raise HTTPException(404, f"Update source not found: {payload.source}")
    try:
        preview = dry_run_install(source)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if preview["name"] != name:
        raise HTTPException(
            409, f"Update source is skill {preview['name']!r}, not {name!r}")
    from ..skills.verify import compute_skill_hash, read_lock

    previous_version = (read_lock().get(name) or {}).get("version")
    previous_hash = compute_skill_hash(skill_dir)
    try:
        result = install_skill(source, version=payload.version)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    changed = result["hash"] != previous_hash
    # P3-52: same staleness as /install — reload so the updated skill
    # is visible to the registry immediately (see install endpoint).
    reload_registry()
    new_dir = find_skill_dir(name)
    scan = scan_skill_dir(new_dir) if new_dir else {"findings": []}
    return {**result, "previous_version": previous_version,
            "changed": changed, "scan": scan}


@router.post("/{name}/update")
async def update_skill_endpoint(name: str, payload: InstallIn,
                                request: Request):
    from ..preview_tokens import require_session

    require_session(request)  # SB-07 session-only
    out = await asyncio.to_thread(_update_skill_sync, name, payload)
    out["invalidated_approvals"] = _invalidate_pending_skill_runs(name)
    return out


def _remove_skill_sync(name: str) -> dict:
    """Sync half of remove (FIX12-PERF, see _update_skill_sync)."""
    """Remove an installed skill (SG-0101, D-SK-2).

    The unified removal flow: the skill must be user-installed (a
    bundled pack skill is refused — disable its pack instead), and
    no other installed skill may depend on it (the response names
    the dependents; remove or update them first — no force flag).
    Deletes the directory + lock entry and invalidates pending runs.
    """
    skill_dir = find_skill_dir(name)
    if skill_dir is None:
        raise HTTPException(404, f"Skill not found: {name}")
    if not is_user_skill_dir(skill_dir):
        raise HTTPException(
            409, f"Skill {name!r} is a bundled pack skill; disable its pack instead")
    dependents = skill_dependents(name)
    if dependents:
        raise HTTPException(
            409, f"Skill {name!r} is required by installed skill(s): "
                 f"{', '.join(dependents)}")
    try:
        result = remove_skill(name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return result


@router.delete("/{name}")
async def remove_skill_endpoint(name: str):
    out = await asyncio.to_thread(_remove_skill_sync, name)
    out["invalidated_approvals"] = _invalidate_pending_skill_runs(name)
    return out


def _install_skill_sync(payload: InstallIn,
                        expected_files: list[dict] | None = None) -> dict:
    """Sync half of install (FIX12-PERF, see _update_skill_sync)."""
    source = Path(payload.source)
    if not source.is_dir():
        raise HTTPException(404, f"Install source not found: {payload.source}")
    try:
        result = install_skill(source, version=payload.version,
                               expected_files=expected_files)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    # P3-52: the registry is a process singleton — without a reload the
    # just-installed skill stays invisible (GET /api/skills/{name} 404s)
    # until the server restarts. Reload so it appears immediately.
    reload_registry()
    skill_dir = find_skill_dir(result["name"])
    scan = scan_skill_dir(skill_dir) if skill_dir else {"findings": []}
    return {**result, "scan": scan}


@router.post("/install")
async def install_skill_endpoint(payload: InstallIn, request: Request,
                                 user=Depends(get_current_user)):
    # SB-07 session-only + signed preview: install exactly the
    # manifest the owner previewed in dry-run, nothing else.
    from ..preview_tokens import redeem_preview_token, require_session

    require_session(request)
    source = Path(payload.source)
    if not source.is_dir():
        raise HTTPException(404, f"Install source not found: {payload.source}")
    try:
        preview = await asyncio.to_thread(dry_run_install, source)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not redeem_preview_token(
            payload.preview_token, kind="skill-install",
            user_id=user.id,
            digest=_install_preview_digest(payload.source, preview)):
        raise HTTPException(
            422, "Preview this install first (dry-run) — the preview "
                 "expired or the skill changed since you saw it.")
    return await asyncio.to_thread(
        _install_skill_sync, payload, preview["files"])


@router.post("/install/dry-run")
async def install_dry_run(payload: InstallIn, request: Request,
                          user=Depends(get_current_user)):
    from ..preview_tokens import mint_preview_token, require_session

    require_session(request)
    try:
        preview = await asyncio.to_thread(
            dry_run_install, Path(payload.source))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    preview["preview_token"] = mint_preview_token(
        kind="skill-install", user_id=user.id,
        digest=_install_preview_digest(payload.source, preview))
    return preview


@router.post("/verify")
async def verify_skills_endpoint():
    return {"skills": await asyncio.to_thread(verify_lock)}


@router.post("/{name}/scan")
async def scan_skill_endpoint(name: str):
    return await asyncio.to_thread(scan_skill_dir, _skill_dir_or_404(name))


@router.get("/{name}/checks")
async def skill_checks_endpoint(name: str):
    return await asyncio.to_thread(run_skill_checks, _skill_dir_or_404(name))


# Phase 3 P3-52: Agent Skills spec conformance (anthropics/skills).
# The spec-level verdict — name slug == directory, description 1-1024,
# instructions with Examples + Guidelines, <= 500 lines — as opposed
# to run_skill_checks, which enforces Sangam's superset authoring
# contract (see skills/conformance.py).
@router.get("/{name}/conformance")
async def skill_conformance_endpoint(name: str):
    return await asyncio.to_thread(
        check_agent_skills_conformance, _skill_dir_or_404(name))


# Phase 3 P3-22 (reference #7): validation checklists inside skills.
# GET returns the skill's checklist items parsed from its SKILL.md
# (empty list when the skill carries none); POST runs the generic
# agent-loop gate over supplied evidence — the step is complete only
# when every item passes, and a skill with no checklist fails the
# gate (see skills/checklist.py). The endpoint reports the result
# with 200 even when incomplete; it is the CALLER (agent loop, or
# the research report endpoint) that refuses to declare the step
# done on complete=False.
class ChecklistValidateIn(BaseModel):
    evidence: dict = Field(default_factory=dict)


@router.get("/{name}/checklist")
async def skill_checklist_endpoint(name: str):
    skill_dir = _skill_dir_or_404(name)
    items = await asyncio.to_thread(checklist_items_for_dir, skill_dir)
    return {"skill": name, "checklist": items, "count": len(items)}


@router.post("/{name}/checklist/validate")
async def validate_skill_checklist_endpoint(name: str, payload: ChecklistValidateIn):
    skill_dir = _skill_dir_or_404(name)
    return await asyncio.to_thread(
        validate_step_for_dir, skill_dir, payload.evidence)


# Phase D P3-71: versioned skill saves. Every edit over an existing
# SKILL.md (draft save or install/update) archives the prior content
# under .skill-history/ and appends a changelog entry; this reads it.
@router.get("/{name}/changelog")
async def skill_changelog_endpoint(name: str):
    from ..skills.versioning import read_changelog  # noqa: PLC0415 — lazy: avoids import cycle / keeps module light

    skill_dir = _skill_dir_or_404(name)
    entries = await asyncio.to_thread(read_changelog, skill_dir)
    return {"skill": name, "changelog": entries, "count": len(entries)}


@router.post("/{name}/run")
async def run_skill_script(name: str, payload: RunIn, db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    skill_dir = _skill_dir_or_404(name)
    ok, reason = await asyncio.to_thread(assert_hash_ok, name)
    if not ok:
        raise HTTPException(403, reason)
    if len(payload.args) > 50 or any(len(a) > 500 for a in payload.args):
        raise HTTPException(400, "Too many or too long script arguments")
    if payload.approval_id:
        pending = _get_pending(_pending_skill_runs, payload.approval_id)
        if pending is None or pending["name"] != name or pending["gate"]["owner_id"] != user.id:
            raise HTTPException(404, "Approval not found or expired")
        script = _resolve_script(skill_dir, pending["script"])
        args = pending["args"]
        changed_script = payload.script is not None and _resolve_script(skill_dir, payload.script) != script
        changed_args = "args" in payload.model_fields_set and payload.args != args
        if changed_script or changed_args:
            raise HTTPException(409, "Script or arguments changed. Review a new request.")
        gate = pending["gate"]
        if gate["decision"] is None:
            return JSONResponse(status_code=202, content={
                "status": "approval_needed", "approval_id": payload.approval_id})
        # FIX31-BACKEND: claim the pending approval synchronously,
        # before the hash re-check await — two concurrent resumes
        # both passed the pending check, both awaited the hash,
        # and both ran the script on one approval. Only the
        # claim winner proceeds; the loser reads as unknown.
        if _pending_skill_runs.pop(payload.approval_id, None) \
                is not pending:
            raise HTTPException(404, "Approval not found or expired")
        if gate["decision"] is not True:
            raise HTTPException(403, "Script run denied by user")
        if await asyncio.to_thread(_reviewed_script_hash, script) \
                != pending["script_hash"]:
            resolve_approval(payload.approval_id, False, owner_id=user.id)
            raise HTTPException(409, "The script changed after review. Review a new request.")
    else:
        import uuid as _uuid

        script = _resolve_script(skill_dir, payload.script)
        script_hash = await asyncio.to_thread(
            _reviewed_script_hash, script)
        approval_id = f"skill-appr-{_uuid.uuid4().hex[:12]}"
        gate = create_approval_gate(approval_id, owner_id=user.id)
        _remember_pending(_pending_skill_runs, approval_id, {
            "name": name, "script": script.relative_to((skill_dir / "scripts").resolve()).as_posix(),
            "script_hash": script_hash, "args": list(payload.args), "gate": gate,
        })
        return JSONResponse(status_code=202, content={
            "status": "approval_needed", "approval_id": approval_id,
            "script": script.name, "args": payload.args})
    if script.suffix == ".py":
        cmd = script_argv(script, args)  # frozen: exe is not Python
    elif script.suffix == ".sh":
        bash = shutil.which("bash")
        if not bash:
            raise HTTPException(500, "bash not available")
        cmd = [bash, str(script)]
    else:
        raise HTTPException(400, f"Unsupported script interpreter for {script.suffix}")
    tmp = tempfile.mkdtemp(prefix="sangam-skill-run-")
    try:
        # P45-PERF: off the event loop. subprocess.run here froze the
        # WHOLE app (chat, phone polls, every request) for the script's
        # full runtime, up to the 60 s timeout — measured 0 ticker
        # ticks during a 0.5 s script vs ~50 via to_thread. Same argv,
        # cwd, capture and timeout; TimeoutExpired still propagates.
        result = await asyncio.to_thread(
            subprocess.run, cmd if script.suffix == ".py" else cmd + args, cwd=tmp,
            capture_output=True, text=True, timeout=_RUN_TIMEOUT_S,
            **no_window_kwargs())
    except subprocess.TimeoutExpired:
        raise HTTPException(500, "Script timed out") from None
    finally:
        # FIX9-SPEED: cleanup off the loop too (a script can fill
        # its temp cwd; rmtree on the loop stalled every request).
        await asyncio.to_thread(shutil.rmtree, tmp, ignore_errors=True)
    # SG-0110: script output is an execution log — redact secrets + PII
    # before returning it. SG-0145: the run is durably audited (the audit
    # row carries only the script name, return code and owner — never
    # arguments or output, which may contain secrets). Audit failure must
    # never break the run response.
    stdout = redact_secrets_and_pii(truncate_text(result.stdout, MAX_SKILL_OUTPUT_CHARS))
    stderr = redact_secrets_and_pii(truncate_text(result.stderr, MAX_SKILL_OUTPUT_CHARS))
    try:
        from ..security_guardrails import audit_row
        db.add(audit_row(
            run_id=f"skill:{name}", user_id=user.id, action="skill.run",
            summary=f"Skill script {script.name} ran for {user.id}; returncode {result.returncode}.",
        ))
        await db.commit()
    except Exception:  # noqa: BLE001 — audit must never break the run
        pass
    return {"status": "ok", "script": script.name, "returncode": result.returncode,
            "stdout": stdout, "stderr": stderr}


@router.post("/packs/{pack}/pin")
async def pin_pack_endpoint(pack: str, payload: PinIn):
    from ..skills.packs import get_pack
    if get_pack(pack) is None:
        raise HTTPException(404, f"Skill pack not found: {pack}")
    pin_pack(pack, payload.version)
    return {"pack": pack, "pinned_version": payload.version}


@router.delete("/packs/{pack}/pin")
async def unpin_pack_endpoint(pack: str):
    from ..skills.packs import get_pack
    if get_pack(pack) is None:
        raise HTTPException(404, f"Skill pack not found: {pack}")
    pin_pack(pack, None)
    return {"pack": pack, "pinned_version": None}


@router.post("/recommend")
async def recommend_endpoint(payload: RecommendIn):
    workspace_root = Path.cwd()
    try:
        from ..tools.builtin import _get_workspace_root
        workspace_root = _get_workspace_root()
    except Exception:  # noqa: BLE001 — fall back to cwd
        pass
    try:
        installed = set(get_registry().skills.keys())
    except Exception:  # noqa: BLE001
        installed = set()
    return await asyncio.to_thread(
        recommend_skills, stack=payload.stack,
        workspace_root=workspace_root, installed_ids=installed)


# ------------------------------------------------ Phase 3 P3-57 (autoskills,
# ADAPT): stack detection -> skill suggestion/install + audited registry.
# Suggest-only by default (D-P57-1): nothing here installs anything;
# the install is a separate explicit POST /skills/stack-install.
class StackSuggestIn(BaseModel):
    project_path: str | None = None
    dry_run: StrictBool = True  # FIX49-B


def _resolve_project_path(project_path: str | None) -> Path:
    """The project to scan: the workspace root by default, or an
    explicit path that must resolve INSIDE the workspace root
    (a path outside it is refused — the scan never reads arbitrary
    server paths)."""
    try:
        from ..tools.builtin import _get_workspace_root  # noqa: PLC0415, TID252 — lazy: same pattern as recommend_endpoint
        workspace_root = _get_workspace_root()
    except Exception:  # noqa: BLE001 — fall back to cwd
        workspace_root = Path.cwd()
    if not project_path:
        return workspace_root
    candidate = (workspace_root / project_path).resolve() \
        if not Path(project_path).is_absolute() \
        else Path(project_path).resolve()
    root = workspace_root.resolve()
    if root not in candidate.parents and candidate != root:
        raise HTTPException(400, "project_path must be inside the workspace")
    if not candidate.is_dir():
        raise HTTPException(404, f"Project path not found: {project_path}")
    return candidate


@router.post("/stack-suggest")
async def stack_suggest_endpoint(payload: StackSuggestIn):
    """Detect the stack of one project and suggest the matching
    Sangam registry skills (D-P57-1, D-P57-2).

    Suggest-only: every suggestion carries its install action
    (``none`` / ``enable-pack`` / ``unavailable``) plus a dry-run
    preview of what the action would do — nothing is installed by
    this call. ``unmapped_stack`` lists detected techs with no
    registry skill, reported instead of invented suggestions.
    """
    project_root = _resolve_project_path(payload.project_path)
    try:
        installed = set(get_registry().skills.keys())
    except Exception:  # noqa: BLE001
        installed = set()
    result = await asyncio.to_thread(
        suggest_for_project, project_root, installed_ids=installed)
    return {"project_path": str(project_root), **result}


class StackInstallIn(BaseModel):
    skill: str


def _stack_install_sync(payload: StackInstallIn) -> dict:
    """Sync half of stack-install (FIX12-PERF: index walk, pack
    enable/hash and registry reload ran on the event loop)."""
    """One-click install of a suggested skill (explicit user act).

    The skill must be a real registry skill: already-loaded skills
    report ``already_loaded``; a skill in a disabled pack enables
    that pack (hash-verified against the recorded manifest — a
    tampered pack is refused with 409, never silently installed);
    an unknown or unparseable skill is a 404/409. The install is
    recorded in the global skills-lock (source + bundle hash).
    """
    name = (payload.skill or "").strip()
    if not name:
        raise HTTPException(422, "Name the skill first.")
    try:
        installed = set(get_registry().skills.keys())
    except Exception:  # noqa: BLE001
        installed = set()
    if name in installed:
        return {"skill": name, "installed": True, "already_loaded": True,
                "action": "none"}
    index = skill_index_for_suggestions()
    entry = index.get(name)
    if entry is None:
        raise HTTPException(404, f"Skill not found in the registry: {name}")
    if entry["status"] == "unparseable":
        raise HTTPException(409, f"Skill {name!r} is unparseable and cannot be installed")
    pack_name = entry["pack"]
    if not pack_name:
        raise HTTPException(409, f"Skill {name!r} has no install path (not in a pack)")
    try:
        pack = enable_pack(pack_name)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if pack is None:
        raise HTTPException(404, f"Skill pack not found: {pack_name}")
    reload_registry()
    audit = audit_for(name)
    return {"skill": name, "installed": True, "already_loaded": False,
            "action": "enable-pack", "pack": pack_name,
            "audit": ({"verdict": audit["verdict"],
                       "reviewed_at": audit["reviewed_at"]}
                      if audit else None)}


@router.post("/stack-install")
async def stack_install_endpoint(payload: StackInstallIn):
    return await asyncio.to_thread(_stack_install_sync, payload)


@router.post("/registry-audit")
async def refresh_registry_audit_endpoint():
    """Maintainer refresh of the audited registry (P3-57, D-P57-3/4):
    review every discovered skill (deterministic prompt-injection
    scan), store the audit records, and (re)write the SHA-256
    registry manifest. Returns the manifest summary + verification
    against the files as they are now (all ``ok`` right after a
    refresh — a later ``mismatch`` means the files changed)."""
    manifest = await asyncio.to_thread(refresh_manifest)
    summary = await asyncio.to_thread(audit_summary)
    return {"manifest": manifest, "verification": summary["verification"],
            "totals": summary["totals"]}


@router.post("/documents/generate")
async def generate_document_endpoint(payload: DocGenIn):
    fmt = normalize_format(payload.format)
    if fmt not in EXTENSIONS:
        # P51B107-F: plain words, no echo of the asked-for format.
        raise HTTPException(400, UNSUPPORTED_GENERATE +
                            " Nothing was downloaded.")
    sections = list(payload.sections)
    # P51B107-F: a blank request (default title, no words, no
    # table) used to download a blank "Untitled" file with
    # success. Refuse plainly; a real title alone still makes
    # a title document.
    _words = payload.content.strip() or any(
        str(sec.get(k) or "").strip()
        for sec in sections if isinstance(sec, dict)
        for k in ("heading", "title", "body", "text", "content")
    ) or any(str(cell).strip() for row in payload.rows
             for cell in (row if isinstance(row, list) else [row]))
    if not _words and payload.title.strip() in ("", "Untitled"):
        raise HTTPException(
            400, "There is nothing to put in this document "
            "yet. Add a title, some words or a table first, "
            "then make the file again. Nothing was "
            "downloaded.")
    if payload.content.strip():
        sections.insert(0, {"heading": "", "body": payload.content})
    try:
        data = await asyncio.to_thread(
            generate_document, fmt, payload.title,
            sections=sections, rows=payload.rows)
    except ValueError as exc:
        detail = str(exc)
        if "Nothing was" not in detail:
            detail += " Nothing was downloaded."
        raise HTTPException(400, detail) from exc
    # P51-C: keep the title's own script. Combining marks (Devanagari
    # vowel signs) are not alnum, so the old slug turned a Hindi title
    # into "-------2026"; only path/header-unsafe chars become "-".
    safe_title = "-".join(
        "".join("-" if c in '/\\:*?"<>|' else c for c in word)
        for word in payload.title.split()).strip(" .-")[:80] or "document"
    from .common import content_disposition  # noqa: PLC0415

    return Response(
        content=data, media_type=MEDIA_TYPES[fmt],
        headers={"Content-Disposition":
                 content_disposition(f"{safe_title}.{EXTENSIONS[fmt]}")})


class DocEditIn(BaseModel):
    format: str
    document_b64: str
    find: str
    replace: str = ""


@router.post("/documents/edit")
async def edit_document_endpoint(payload: DocEditIn):
    """Find-and-replace in an existing document (P3-52).

    The document arrives base64-encoded and the edited file is
    returned as a download; the replacement count rides in the
    ``X-Sangam-Replacements`` header. PDF has no in-place edit (400
    with a regenerate-instead message — see skills/docgen.py).
    """
    fmt = normalize_format(payload.format)
    if fmt not in EXTENSIONS:
        raise HTTPException(400, UNSUPPORTED_EDIT +
                            " Nothing was changed or downloaded.")
    # FIX16-SPEED: decode + edit in one thread hop. The decode ran
    # on the event loop (a near-8 MiB body is ~6 MiB of document,
    # ~16 ms of pure CPU here) while the edit already threaded.
    def _decode_and_edit():
        try:
            data = base64.b64decode(payload.document_b64, validate=True)
        except (ValueError, base64.binascii.Error) as exc:
            # P51B107-F: plain words, no field/encoding jargon.
            raise HTTPException(
                422, "That document could not be read. Send "
                "the file again, then try the edit once "
                "more. Nothing was changed or downloaded."
            ) from exc
        return edit_document(fmt, data, payload.find, payload.replace)

    try:
        edited, count = await asyncio.to_thread(_decode_and_edit)
    except ValueError as exc:
        detail = str(exc)
        if "Nothing was" not in detail:
            detail += " Nothing was changed or downloaded."
        raise HTTPException(400, detail) from exc
    return Response(
        content=edited, media_type=MEDIA_TYPES[fmt],
        headers={"Content-Disposition":
                 f'attachment; filename="edited.{EXTENSIONS[fmt]}"',
                 "X-Sangam-Replacements": str(count)})


# ------------------------------------------------ Batch 10: skill runtime v2
# Reverse-skill drafts, trigger evals, blind A/B gate, bootstrap skills.
# Drafts are NEVER auto-saved as live skills: propose returns a draft,
# /drafts/save writes it to a drafts dir OUTSIDE the skills root (so it
# is not auto-loaded), and only an explicit install publishes it.

class TranscriptIn(BaseModel):
    transcript: list[dict] = Field(default_factory=list)
    name_hint: str | None = None


@router.post("/propose-from-transcript")
async def propose_from_transcript(payload: TranscriptIn):
    from ..skills.reverse import propose_skill_from_transcript
    try:
        return await asyncio.to_thread(
            propose_skill_from_transcript, payload.transcript,
            name_hint=payload.name_hint)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class RunsIn(BaseModel):
    runs: list[dict] = Field(default_factory=list)
    min_cluster: int = 2


@router.post("/propose-from-runs")
async def propose_from_runs(payload: RunsIn):
    from ..skills.reverse import propose_skills_from_runs
    return {"drafts": await asyncio.to_thread(
        propose_skills_from_runs, payload.runs,
        min_cluster=payload.min_cluster)}


class DraftSaveIn(BaseModel):
    name: str
    description: str
    body: str
    category: str = "misc"
    invocation: str = "both"
    tags: list[str] = Field(default_factory=list)
    triggers: list[str] = Field(default_factory=list)
    assertions: list[str] = Field(default_factory=list)


def _skill_drafts_root() -> Path:
    """Draft skills folder; frozen desktop points it at SangamData
    (the bundle _internal/config is program folder, lost on update)."""
    override = os.environ.get("SANGAM_SKILL_DRAFTS_ROOT", "").strip()
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[2] / "config" / "skill-drafts"


@router.post("/drafts/save")
async def save_skill_draft(payload: DraftSaveIn):
    from ..skills.creator import draft_skill
    from ..skills.verify import run_skill_checks
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in payload.name)[:80]
    if not safe:
        raise HTTPException(422, "draft name must contain a usable slug")
    drafts_root = _skill_drafts_root()
    try:
        md = draft_skill(drafts_root / safe, payload.name, payload.description,
                         payload.body, category=payload.category,
                         invocation=payload.invocation, tags=payload.tags,
                         triggers=payload.triggers,
                         assertions=payload.assertions or None)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"saved": str(md), "draft": safe,
            "checks": run_skill_checks(drafts_root / safe),
            "note": "Draft only: it is NOT installed or auto-loaded. "
                    "Install it explicitly to publish."}


# Phase 3 P3-52: "New skill" scaffold (Agent Skills template).
# Like /drafts/save, the scaffold is a DRAFT only: it is written to
# config/skill-drafts/<slug> (outside the skills root, never
# auto-loaded) and must be explicitly installed to publish. The
# scaffolded SKILL.md is spec-minimal — frontmatter carries exactly
# name + description — and its conformance verdict is returned
# alongside, so the Library can show pass/fail immediately.
class ScaffoldIn(BaseModel):
    name: str
    description: str


@router.post("/scaffold")
async def scaffold_skill_endpoint(payload: ScaffoldIn):
    drafts_root = _skill_drafts_root()
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in payload.name)[:80]
    if not safe or safe != payload.name:
        raise HTTPException(
            422, "skill name must be a lowercase slug (letters, digits, hyphens)")
    try:
        result = scaffold_skill(payload.name, payload.description,
                                drafts_root / safe)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {**result, "draft": safe,
            "note": "Draft only: it is NOT installed or auto-loaded. "
                    "Install it explicitly to publish."}


@router.get("/{name}/trigger-eval")
async def trigger_eval_endpoint(
        name: str,
        positive: list[str] = Query(default_factory=list),
        negative: list[str] = Query(default_factory=list)):
    from ..skills.creator import trigger_eval
    skill_dir = _skill_dir_or_404(name)
    try:
        return await asyncio.to_thread(
            trigger_eval, skill_dir, positive, negative)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class BlindCase(BaseModel):
    prompt: str
    expected_substrings: list[str] = Field(default_factory=list)


class BlindIn(BaseModel):
    cases: list[BlindCase] = Field(default_factory=list)
    with_outputs: list[str] = Field(default_factory=list)
    without_outputs: list[str] = Field(default_factory=list)


@router.post("/{name}/eval-blind")
async def eval_blind_endpoint(name: str, payload: BlindIn):
    """Blind A/B gate scored from SUPPLIED run outputs (labelled honestly).

    The caller supplies recorded with-skill and without-skill outputs
    per case; the gate scores both with the same substring rubric and
    passes only when with-skill beats without-skill strictly. This is
    a scoring endpoint, not a live run — no model is invoked here, so
    no live-run pass is claimed.
    """
    from ..skills.creator import evaluate_blind
    skill_dir = _skill_dir_or_404(name)
    if not payload.cases:
        raise HTTPException(422, "Add at least one test case first.")
    if len(payload.with_outputs) != len(payload.cases) or \
            len(payload.without_outputs) != len(payload.cases):
        raise HTTPException(422, "with_outputs and without_outputs must each "
                                 "have one entry per case")
    cases = [{"prompt": c.prompt, "expected_substrings": c.expected_substrings}
             for c in payload.cases]
    with_iter = iter(payload.with_outputs)
    without_iter = iter(payload.without_outputs)
    report = evaluate_blind(
        skill_dir, cases,
        runner_with=lambda prompt, d: next(with_iter),
        runner_without=lambda prompt, d: next(without_iter))
    return {**report, "scored_from": "supplied run outputs (no live model run)"}


class BootstrapIn(BaseModel):
    approval_id: str | None = None


_pending_bootstrap: dict[str, dict] = {}


@router.post("/{name}/bootstrap")
async def bootstrap_skill_endpoint(name: str, payload: BootstrapIn, user=Depends(get_current_user)):
    """Resolve a bootstrap skill body, approval-gated (the bootstrap command pattern).

    First call (no approval_id): creates an approval gate and returns
    approval_needed + approval_id — approve via POST /api/agent/approve/{id}.
    Second call (approval_id, after approval): runs the skill's declared
    bootstrap_command and returns the capped, scanned body.
    """
    from ..skills.bootstrap import resolve_bootstrap_body
    from ..skills.registry import get_registry
    skill = get_registry().get(name)
    if skill is None:
        skill_dir = find_skill_dir(name)
        if skill_dir is None:
            raise HTTPException(404, f"Skill not found: {name}")
        from ..skills.registry import SkillRegistry
        skill = next((s for s in SkillRegistry(
            skills_root=skill_dir.parent).skills.values()
            if s.source_dir is not None
            and Path(s.source_dir).resolve() == skill_dir.resolve()), None)
    if skill is None or not getattr(skill, "bootstrap_command", ""):
        raise HTTPException(422, f"Skill {name!r} declares no bootstrap_command")
    if payload.approval_id is None:
        import uuid
        approval_id = f"boot-{uuid.uuid4().hex[:12]}"
        gate = create_approval_gate(approval_id, owner_id=user.id)
        _remember_pending(_pending_bootstrap, approval_id, {
            "name": name, "skill_dir": str(skill.source_dir), "command": skill.bootstrap_command,
            "gate": gate})
        return {"status": "approval_needed", "approval_id": approval_id,
                "command": skill.bootstrap_command,
                "detail": "Approve via POST /api/agent/approve/{id}, then "
                          "re-call with approval_id."}
    pending = _get_pending(_pending_bootstrap, payload.approval_id)
    if pending is None or pending["name"] != name or pending["gate"]["owner_id"] != user.id:
        raise HTTPException(404, "bootstrap approval not found or expired")
    if pending["skill_dir"] != str(skill.source_dir) or pending["command"] != skill.bootstrap_command:
        raise HTTPException(409, "Bootstrap command changed. Review a new request.")
    if pending["gate"]["decision"] is None:
        return {"status": "approval_needed", "approval_id": payload.approval_id, "command": pending["command"]}
    # FIX31-BACKEND: claim-by-identity, the skill-run precedent —
    # a second resume of one approval must not run it again.
    if _pending_bootstrap.pop(payload.approval_id, None) is not pending:
        raise HTTPException(404, "bootstrap approval not found or expired")
    # FIX9-SPEED: the bootstrap command is a subprocess with a
    # 30 s timeout — it ran on the event loop, freezing chat and
    # every poll for its whole runtime.
    return await asyncio.to_thread(
        resolve_bootstrap_body, pending["skill_dir"],
        pending["command"], approval=pending["gate"])
