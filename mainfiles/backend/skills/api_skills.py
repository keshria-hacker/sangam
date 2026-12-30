"""
api_skills.py — REST endpoints for the skills/plug-in system.

Provides listing, detail, execution, chaining, and auto-suggest
endpoints consumed by the frontend Skills browser.
"""


from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db

# FIX6-SPEED: registry/router/conformance load on first /skills
# request, not at startup (main mounts this router eagerly).
# Helpers keep handler bodies unchanged.
def get_registry():
    from .registry import get_registry as _get

    return _get()


def get_router():
    from .router import get_router as _get

    return _get()

router = APIRouter(prefix="/skills", tags=["skills"])


class SkillExecuteRequest(BaseModel):
    skill_id: str
    params: dict = {}
    stream: bool = False
    # SG-0102: tools this runtime offers; None = the full runtime universe.
    available_tools: list[str] | None = None


class SkillChainRequest(BaseModel):
    chain: list[dict]
    available_tools: list[str] | None = None


@router.get("")
@router.get("/", include_in_schema=False)
async def list_skills(
    cat: str | None = None,
    inv: str | None = None,
    q: str | None = None,
):
    """List all registered skills, optionally filtered by category / invocation / search."""
    rg = get_registry()
    skills = rg.search(q.strip()) if q and q.strip() else list(rg.skills.values())

    if cat:
        skills = [s for s in skills if s.category.value == cat]
    if inv:
        skills = [s for s in skills if s.invocation.value in (inv, "both")]
    return [
        {
            "id": s.id,
            "name": s.name,
            "cat": s.category.value,
            "inv": s.invocation.value,
            "desc": s.description,
            "tags": s.tags,
            "src": s.source_repo,
            "version": s.version,
        }
        for s in skills
    ]


@router.get("/categories")
async def list_categories():
    """Return all known skill categories."""
    from .registry import SkillCategory

    return [c.value for c in SkillCategory]


@router.post("/execute")
async def execute_skill(r: SkillExecuteRequest):
    """Execute a single skill with the given parameters."""
    rt = get_router()
    ex = await rt.execute(r.skill_id, r.params, r.stream,
                          available_tools=r.available_tools)
    if ex.error:
        # FIX17-BACKEND: plain status by failure kind — an unknown
        # skill is a 404 and bad parameters a 422, not a bare 500
        # that reads as a server crash.
        if ex.error.startswith("Skill not found"):
            raise HTTPException(404, ex.error)
        if ex.error.startswith(("Parameter validation failed",
                                "Skill assertion failed",
                                "Skill id must", "Skill parameters must",
                                "Skill dependency depth exceeded")) \
                or "requires tools not available" in ex.error:
            raise HTTPException(422, ex.error)
        if ex.error.startswith("Execution timed out"):
            raise HTTPException(504, ex.error)
        raise HTTPException(502, ex.error)
    return {
        "id": ex.skill_id,
        "name": ex.skill_name,
        "result": ex.result,
        "duration_ms": ex.duration_ms,
    }


@router.post("/chain")
async def chain_skills(r: SkillChainRequest):
    """Execute a chain of skills sequentially."""
    rt = get_router()
    results = await rt.chain(r.chain, available_tools=r.available_tools)
    return {
        "results": [
            {
                "id": x.skill_id,
                "name": x.skill_name,
                "result": x.result,
                "error": x.error,
                "duration_ms": x.duration_ms,
            }
            for x in results
        ]
    }


@router.post("/auto-suggest")
async def suggest_skills(ctx: dict):
    """
    Given a conversation context dict, return auto-invocation and
    user-invocation skill suggestions ranked by relevance.
    """
    rg = get_registry()
    # FIX17-BACKEND: wrong shapes refuse plainly instead of a
    # join() TypeError 500.
    def _ctx_text(field: str) -> str:
        value = ctx.get(field, "")
        if value is None:
            return ""
        if not isinstance(value, str):
            raise HTTPException(422, f"{field} must be text")
        return value

    keywords = ctx.get("keywords", [])
    if keywords is None:
        keywords = []
    if not isinstance(keywords, list) or not all(
            isinstance(k, str) for k in keywords):
        raise HTTPException(422, "keywords must be a list of text")
    query = " ".join([
        _ctx_text("last_user_message"),
        _ctx_text("current_task"),
        " ".join(keywords),
    ])
    matches = rg.search(query)
    from .registry import InvocationType

    auto = [s for s in matches if s.invocation in (InvocationType.AUTO, InvocationType.BOTH)]
    user = [s for s in matches if s.invocation == InvocationType.USER]

    return {
        "auto": [
            {"id": s.id, "name": s.name, "reason": f"Match: {query[:100]}"}
            for s in auto[:5]
        ],
        "user": [
            {"id": s.id, "name": s.name, "cat": s.category.value}
            for s in user[:10]
        ],
    }


@router.get("/packs")
async def list_skill_packs():
    """List all bundled skill packs with their enabled state."""
    from .packs import list_packs

    return [p.to_dict() for p in list_packs()]


@router.post("/packs/{name}/enable")
async def enable_skill_pack(
    name: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Enable a skill pack (its skills become visible to the registry).

    P3-57: a pack failing hash verification against the recorded
    registry manifest is refused with 409, never silently enabled.
    """
    from ..analytics import events as _ae, optional_user_id, record_event as _record
    from .packs import enable_pack

    try:
        pack = enable_pack(name)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if pack is None:
        raise HTTPException(404, f"Skill pack not found: {name}")
    await _record(db, await optional_user_id(request, db), _ae.PACK_ENABLED,
                  {"pack": name})
    return pack.to_dict()


@router.post("/packs/{name}/disable")
async def disable_skill_pack(name: str):
    """Disable a skill pack."""
    from .packs import disable_pack

    pack = disable_pack(name)
    if pack is None:
        raise HTTPException(404, f"Skill pack not found: {name}")
    return pack.to_dict()


# Batch 5: these GET routes MUST stay above GET /{sid} — FastAPI matches
# in registration order, and /{sid} would otherwise swallow them.
@router.get("/checks")
async def repo_wide_skill_checks():
    """Repo-wide skill checks: one summary per skill dir on disk."""
    # FIX8-PERF: filesystem scan off the event loop (checks
    # measured 1.5 s on-loop; chat/phone share the loop).
    return await run_in_threadpool(_repo_wide_skill_checks_sync)


def _repo_wide_skill_checks_sync():
    from .packs import PACKS_ROOT
    from .verify import USER_SKILLS_ROOT, run_skill_checks

    dirs: list = []
    if USER_SKILLS_ROOT.exists():
        dirs.extend(p for p in USER_SKILLS_ROOT.iterdir() if p.is_dir())
    if PACKS_ROOT.exists():
        for pack_dir in PACKS_ROOT.iterdir():
            skills_root = pack_dir / "skills"
            if skills_root.exists():
                dirs.extend(p for p in skills_root.iterdir() if p.is_dir())
    seen: set[str] = set()
    out = []
    for d in sorted(dirs, key=lambda p: p.name):
        if d.name in seen or not (d / "SKILL.md").exists():
            continue
        seen.add(d.name)
        out.append(run_skill_checks(d))
    return {"skills": out}


@router.get("/lock")
async def skills_lock_status():
    """Lockfile status: recomputed hash verification for locked skills."""
    # FIX8-PERF: filesystem scan off the event loop (checks
    # measured 1.5 s on-loop; chat/phone share the loop).
    return await run_in_threadpool(_skills_lock_status_sync)


def _skills_lock_status_sync():
    from .verify import verify_lock

    return {"skills": verify_lock()}


@router.get("/config-audit")
async def skills_config_audit():
    """AgentShield-style config audit: flags plaintext-looking secrets in
        skill configs. Returns key name + file ONLY — never secret values."""
    # FIX8-PERF: filesystem scan off the event loop (checks
    # measured 1.5 s on-loop; chat/phone share the loop).
    return await run_in_threadpool(_skills_config_audit_sync)


def _skills_config_audit_sync():
    from .packs import PACKS_ROOT
    from .scan import audit_skill_configs
    from .verify import USER_SKILLS_ROOT

    dirs: list = []
    if USER_SKILLS_ROOT.exists():
        dirs.extend(p for p in USER_SKILLS_ROOT.iterdir() if p.is_dir())
    if PACKS_ROOT.exists():
        for pack_dir in PACKS_ROOT.iterdir():
            skills_root = pack_dir / "skills"
            if skills_root.exists():
                dirs.extend(p for p in skills_root.iterdir() if p.is_dir())
    findings = []
    for d in sorted(dirs, key=lambda p: p.name):
        for f in audit_skill_configs(d):
            findings.append({"skill": d.name, **f})
    return {"findings": findings}


@router.get("/registry-audit")
async def registry_audit_summary():
    """P3-57 (D-P57-3/4): the audited-registry state — the stored
        SHA-256 manifest (or null when no refresh has recorded one) plus
        one verification row per discovered skill (ok / mismatch /
        missing / unrecorded) and totals. A ``mismatch`` row means the
        skill's files changed since the manifest was recorded."""
    # FIX8-PERF: filesystem scan off the event loop (checks
    # measured 1.5 s on-loop; chat/phone share the loop).
    return await run_in_threadpool(_registry_audit_summary_sync)


def _registry_audit_summary_sync():
    from .audit import audit_summary  # noqa: PLC0415 — lazy: keeps this module importable without the audit store

    return audit_summary()


@router.get("/discover")
async def discover_repo_skills():
    """SG-0099 (D-SK2-1): discover supported skills already present in
        the repository — every SKILL.md under the config + pack sources with
        its load status (loaded / discovered / unparseable), plus the external
        cooking reference workspace record. Discovery never enables packs.
        Each skill also carries its SG-0109 provenance fields (license,
        author, attribution) so the Skills surface shows them in one call.
        P3-57: each skill also carries its audit record (ingest review
        verdict, or null when unrecorded) and its lock status, so the
        Library skills browser shows provenance + audit state in one call."""
    # FIX8-PERF: filesystem scan off the event loop (checks
    # measured 1.5 s on-loop; chat/phone share the loop).
    return await run_in_threadpool(_discover_repo_skills_sync)


def _discover_repo_skills_sync():
    from .audit import read_audits  # noqa: PLC0415 — lazy: same reason as above
    from .discovery import discover_skills
    from .provenance import skill_provenance
    from .verify import find_skill_dir, lock_status  # noqa: PLC0415 — lazy: same reason as above

    result = discover_skills()
    prov = {r["id"]: r for r in skill_provenance()["skills"]}
    audits = read_audits()
    for skill in result["skills"]:
        record = prov.get(skill["id"])
        if record is not None:
            skill["license"] = record["license"]
            skill["author"] = record["author"]
            skill["attribution_required"] = record["attribution_required"]
        audit = audits.get(skill["id"])
        skill["audit"] = (
            {"verdict": audit["verdict"],
             "reviewed_at": audit["reviewed_at"]}
            if audit else None)
        skill_dir = find_skill_dir(skill["id"])
        skill["lock_status"] = (
            lock_status(skill_dir, skill["id"]) if skill_dir else "missing")
    return result


@router.get("/provenance")
async def skill_provenance_review():
    """SG-0109 (D-SK2-5): complete per-skill provenance review — one
        record per discovered skill (source, author, license, attribution)."""
    # FIX8-PERF: filesystem scan off the event loop (checks
    # measured 1.5 s on-loop; chat/phone share the loop).
    return await run_in_threadpool(_skill_provenance_review_sync)


def _skill_provenance_review_sync():
    from .provenance import skill_provenance

    return skill_provenance()


# Phase 3 P3-52: the Agent Skills template (anthropics/skills
# template-skill, adapted). This literal route MUST stay above
# GET /{sid} — FastAPI matches in registration order, and /{sid}
# would swallow "template" as a skill id.
@router.get("/template")
async def skill_template():
    """Return the bundled template-skill SKILL.md — the starting point
    for every new Sangam skill — plus the spec reference URL."""
    from backend.skills.conformance import SPEC_URL, template_skill_text

    return {"skill_md": template_skill_text(), "spec": SPEC_URL}


@router.get("/{sid}")
async def get_skill(sid: str):
    """Return full detail for a single skill, excluding the full prompt template."""
    rg = get_registry()
    sk = rg.get(sid)
    if not sk:
        raise HTTPException(404, f"Skill not found: {sid}")

    prompt = sk.prompt_template
    return {
        "id": sk.id,
        "name": sk.name,
        "cat": sk.category.value,
        "inv": sk.invocation.value,
        "desc": sk.description,
        "params": [
            {
                "n": p.name,
                "t": p.type,
                "d": p.description,
                "r": p.required,
                "def": p.default,
            }
            for p in sk.parameters
        ],
        "deps": sk.dependencies,
        "allowed_tools": sk.allowed_tools,
        "assertions": getattr(sk, "assertions", []),
        "compatibility": sk.compatibility,
        "model_invocation": sk.model_invocation,
        "tags": sk.tags,
        "src": sk.source_repo,
        "prompt": (prompt[:500] + "...") if len(prompt) > 500 else prompt,
        "skill_md": sk.prompt_template,  # Phase 7: full SKILL.md for preview
        "version": getattr(sk, "version", None),
        "pinned_version": getattr(sk, "pinned_version", None),
    }


class SkillPinIn(BaseModel):
    version: str | None = None


@router.post("/{sid}/pin")
async def pin_skill_version(sid: str, payload: SkillPinIn):
    """Pin a skill to a specific version (or unpin with null)."""
    rg = get_registry()
    sk = rg.get(sid)
    if not sk:
        raise HTTPException(404, f"Skill not found: {sid}")
    # Store pin on the skill object (in-memory; persists for session)
    sk.pinned_version = payload.version
    return {"id": sid, "pinned_version": payload.version}
