"""Agent/skill depth (P8-AGENT-1): pure helpers, no I/O beyond registry reads.

Ideas adapted at idea level only (no code copied; AGPL/GPL sources are
ideas-only): composable skills bound to an agent, permission tiers
(always ask / ask before writes / read-only), suggest-only routing with
reasons, portable agent bundles with dry-run import, config versioning,
and run-quality rollups. Single-person: bundles carry skill *references*
(id + version), never skill code — importing never installs code, so
there is no marketplace trust hole.
"""
from __future__ import annotations

import json
import re

from .permission_policy import PERMISSION_MATRIX

BUNDLE_FORMAT = "sangam-agent-bundle"
BUNDLE_VERSION = 1
APPROVAL_POLICIES = {"default", "automatic", "always_ask", "read_only"}
# Read-only tier: only tools the permission matrix marks allow (pure
# read/compute). Everything else is stripped before the loop starts,
# which is stronger than asking — the tool is never offered.
READ_ONLY_TOOLS = frozenset(
    t for t, tier in PERMISSION_MATRIX.items() if tier == "allow")

MAX_SKILLS = 12
MAX_TAGS = 12
MAX_SUGGESTED = 8
SKILL_CONTEXT_CHARS = 12000
_SKILL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_STOP = {"the", "a", "an", "and", "or", "to", "of", "for", "in", "on",
         "with", "my", "me", "please", "this", "that", "it", "is"}


def clean_str_list(values, *, cap: int, max_len: int = 200) -> list[str]:
    out: list[str] = []
    if not isinstance(values, (list, tuple)):
        return out
    # P12-STRESS: bound the scan — a million duplicates or one huge
    # nested value must not turn cleaning into a hang / giant str().
    for v in values[: cap * 20]:
        if not isinstance(v, (str, int, float)):
            continue
        s = str(v).strip()[:max_len]
        if s and s not in out:
            out.append(s)
        if len(out) >= cap:
            break
    return out


def clean_skill_names(values) -> list[str]:
    return [s for s in clean_str_list(values, cap=MAX_SKILLS, max_len=64)
            if _SKILL_ID_RE.match(s)]


def parse_json_list(raw) -> list[str]:
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError, RecursionError):
        return []
    return clean_str_list(data, cap=50) if isinstance(data, list) else []


def effective_tools(policy: str, tool_names: list[str]) -> list[str]:
    """Tools actually offered to the loop under a permission tier."""
    if (policy or "").strip().lower() == "read_only":
        return [t for t in tool_names if t in READ_ONLY_TOOLS]
    return list(tool_names)


def skill_context(skill_names: list[str]) -> tuple[str, list[str], list[str]]:
    """Resolve bound skills to a system-prompt block.

    Returns (block, applied_ids, missing_ids). Only skills already
    loaded in the registry apply; a bound-but-unloaded skill (pack
    disabled / removed) is reported missing, never silently fetched.
    Binding is an explicit user act, so user-only skills may bind.
    Bodies are capped in total; assertions declared by a skill are
    surfaced as checks the agent must honour (executor enforces them
    on the skill-run path; here they ride as instructions).
    """
    if not skill_names:
        return "", [], []
    from .skills.registry import get_registry  # noqa: PLC0415 — lazy: registry loads skill files

    registry = get_registry()
    blocks, applied, missing = [], [], []
    remaining = SKILL_CONTEXT_CHARS
    for sid in skill_names:
        skill = registry.get(sid)
        if skill is None:
            missing.append(sid)
            continue
        try:
            body = registry.build_prompt(sid)
        except Exception:  # noqa: BLE001 — required params unfilled: use raw body
            body = skill.prompt_template or skill.description
        body = (body or "").strip()
        if not body or remaining <= 0:
            missing.append(sid)
            continue
        chunk = body[:remaining]
        remaining -= len(chunk)
        extra = ""
        if getattr(skill, "assertions", None):
            extra = "\nChecks that must hold: " + "; ".join(skill.assertions)
        blocks.append(f"[Skill: {skill.name} ({sid} v{skill.version})]\n{chunk}{extra}")
        applied.append(sid)
    if not blocks:
        return "", applied, missing
    return ("Bound skills — follow these procedures when they apply:\n\n"
            + "\n\n".join(blocks)), applied, missing


def skill_refs(skill_names: list[str]) -> list[dict]:
    """Bundle references for bound skills: id + known version or null."""
    from .skills.registry import get_registry  # noqa: PLC0415 — lazy: registry loads skill files

    registry = get_registry()
    refs = []
    for sid in skill_names:
        skill = registry.get(sid)
        refs.append({"id": sid,
                     "version": skill.version if skill else None,
                     "installed": skill is not None})
    return refs


def agent_snapshot(agent) -> dict:
    """Config snapshot stored per version / exported in a bundle."""
    return {
        "name": agent.name,
        "description": agent.description,
        "system_prompt": agent.system_prompt,
        "model_id": agent.model_id,
        "tool_names": parse_json_list(agent.tool_names),
        "skill_names": parse_json_list(getattr(agent, "skill_names", None)),
        "tags": parse_json_list(getattr(agent, "tags", None)),
        "suggested_prompts": parse_json_list(
            getattr(agent, "suggested_prompts", None)),
        "max_steps": int(agent.max_steps or 8),
        "approval_policy": agent.approval_policy or "default",
        "cost_budget": float(agent.cost_budget or 0.0),
        "mcp_enabled": bool(getattr(agent, "mcp_enabled", False)),
        # P8-AGENT-2 shape rides in snapshots/bundles; share state
        # never does (an imported/restored agent starts private).
        "avatar_initials": getattr(agent, "avatar_initials", None),
        "avatar_color": getattr(agent, "avatar_color", None),
        "background": getattr(agent, "background", None),
        "voice_id": getattr(agent, "voice_id", None),
    }


def export_bundle(agent) -> dict:
    snap = agent_snapshot(agent)
    return {
        "format": BUNDLE_FORMAT,
        "version": BUNDLE_VERSION,
        "agent": snap,
        # References only — never skill code, never knowledge-source
        # ids (meaningless on another install), never credentials.
        "skills": skill_refs(snap["skill_names"]),
        "notes": "Skills are references: install/enable them separately. "
                 "Knowledge sources are not exported.",
    }


def _capped_prompt(raw: dict, report: dict) -> str | None:
    """System prompt capped at 100k chars (the distribution-package
    bound), with the truncation reported, never silent."""
    prompt = str(raw.get("system_prompt") or "").strip()
    if len(prompt) > 100_000:
        report["warnings"].append(
            "System prompt was truncated to 100,000 characters.")
        prompt = prompt[:100_000]
    return prompt or None


def validate_bundle(payload, known_tools: set[str]) -> tuple[dict | None, dict]:
    """Validate an import payload. Returns (clean_agent, report).

    Unknown tools/skills/policies are dropped and reported, never
    silently kept; a structurally invalid bundle returns (None, report).
    """
    report: dict = {"errors": [], "dropped_tools": [], "missing_skills": [],
                    "warnings": []}
    if not isinstance(payload, dict):
        report["errors"].append(
            "That file could not be read as an agent. Choose "
            "an agent file exported from Sangam. Nothing was "
            "imported.")
        return None, report
    if payload.get("format") not in (None, BUNDLE_FORMAT):
        report["errors"].append(
            "That file is not a Sangam agent file. Choose an "
            "agent file exported from Sangam. Nothing was "
            "imported.")
        return None, report
    raw = payload.get("agent") if isinstance(payload.get("agent"), dict) else payload
    name = str(raw.get("name") or "").strip()[:100]
    if not name:
        report["errors"].append(
            "That agent file has no name in it. Choose an "
            "agent file exported from Sangam. Nothing was "
            "imported.")
        return None, report
    tools_in = clean_str_list(raw.get("tool_names"), cap=50, max_len=64)
    tools = [t for t in tools_in if t in known_tools]
    # P51B124-A: dropped names that are not plain tool ids
    # never echo back (a hand-edited file could carry
    # anything); the count still tells the owner.
    dropped = [t for t in tools_in if t not in known_tools]
    report["dropped_tools"] = [
        t for t in dropped
        if re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", t)]
    if len(report["dropped_tools"]) != len(dropped):
        count = len(dropped) - len(report["dropped_tools"])
        report["warnings"].append(
            f"{count} tool name{'' if count == 1 else 's'} "
            "in that file could not be recognised and "
            f"{'was' if count == 1 else 'were'} left out.")
    skills = clean_skill_names(raw.get("skill_names"))
    raw_skills = clean_str_list(raw.get("skill_names"),
                                cap=50, max_len=64)
    if len(raw_skills) != len(skills):
        count = len(raw_skills) - len(skills)
        report["warnings"].append(
            f"{count} skill name{'' if count == 1 else 's'} "
            "in that file could not be recognised and "
            f"{'was' if count == 1 else 'were'} left out.")
    refs = {r["id"]: r for r in skill_refs(skills)}
    report["missing_skills"] = [s for s in skills if not refs[s]["installed"]]
    if report["missing_skills"]:
        report["warnings"].append(
            "These skills are not installed/enabled here; the agent will "
            "keep the binding and use them once available: "
            + ", ".join(report["missing_skills"]))
    policy = str(raw.get("approval_policy") or "default").strip().lower()
    if policy not in APPROVAL_POLICIES:
        report["warnings"].append(
            "That file's approval choice could not be "
            "recognised, so the usual approval choice will "
            "be used.")
        policy = "default"
    try:
        # P12-STRESS: int(inf) raises OverflowError; NaN cost would be
        # stored as a fake budget. Both degrade to the defaults.
        # RAE-A: bool is junk here too — max_steps:true imported as
        # a 1-step agent, cost_budget:true as a $1 budget, and an
        # infinite budget clamped to the $100 cap instead of the
        # default.
        raw_steps = raw.get("max_steps")
        if isinstance(raw_steps, bool):
            raise TypeError("bool is not a step count")
        max_steps = max(1, min(int(raw_steps or 8), 25))
    except (TypeError, ValueError, OverflowError):
        max_steps = 8
    try:
        raw_cost = raw.get("cost_budget")
        if isinstance(raw_cost, bool):
            raise TypeError("bool is not a budget")
        cost = float(raw_cost or 0.0)
        cost = (max(0.0, min(cost, 100.0))
                if cost == cost and abs(cost) != float("inf")
                else 0.0)
    except (TypeError, ValueError, OverflowError):
        cost = 0.0
    clean = {
        "name": name,
        "description": (str(raw.get("description") or "").strip()[:500] or None),
        "system_prompt": _capped_prompt(raw, report),
        "model_id": (str(raw.get("model_id") or "").strip()[:128] or None),
        "tool_names": tools,
        "skill_names": skills,
        "tags": clean_str_list(raw.get("tags"), cap=MAX_TAGS, max_len=40),
        "suggested_prompts": clean_str_list(
            raw.get("suggested_prompts"), cap=MAX_SUGGESTED, max_len=300),
        "max_steps": max_steps,
        "approval_policy": policy,
        # Imported agents never arrive exposed: MCP stays off until the
        # owner turns it on here.
        "mcp_enabled": False,
        "cost_budget": cost,
    }
    from .agent_depth2 import clean_avatar  # noqa: PLC0415 — lazy, avoids cycle

    clean.update(clean_avatar(name, raw.get("avatar_initials"),
                              raw.get("avatar_color"), raw.get("background"),
                              raw.get("voice_id")))
    if raw.get("mcp_enabled"):
        report["warnings"].append(
            "Outside access was on in that file; it stays "
            "off after import until you turn it on.")
    if policy == "automatic":
        # RAE-A: import/restore downgrade automatic to the usual
        # choice (SAFE-0), but the dry-run preview showed
        # "automatic" with no warning — the preview promised
        # authority the import would not grant.
        report["warnings"].append(
            "That file's agent was set to run tools without "
            "asking (automatic); after import it will use the "
            "usual approval choice until you change it here.")
    return clean, report


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower())
            if len(t) > 2 and t not in _STOP}


def route_agents(task: str, agents: list[dict]) -> list[dict]:
    """Suggest-only routing: rank agents for a task with reasons.

    Deterministic keyword overlap over name/description/tags/skills/
    suggested prompts. Never runs anything; the user picks.
    """
    want = _tokens(task)
    if not want:
        return []
    scored = []
    for a in agents:
        fields = {
            "name": a.get("name") or "",
            "description": a.get("description") or "",
            "tags": " ".join(a.get("tags") or []),
            "skills": " ".join(a.get("skill_names") or []),
            "prompts": " ".join(a.get("suggested_prompts") or []),
        }
        score, reasons = 0, []
        for label, text in fields.items():
            hits = sorted(want & _tokens(text.replace("-", " ").replace("_", " ")))
            if hits:
                weight = 3 if label in ("name", "tags") else 2 if label == "skills" else 1
                score += weight * len(hits)
                reasons.append(f"{label}: {', '.join(hits)}")
        if score:
            scored.append({"agent_id": a["id"], "name": a.get("name"),
                           "score": score, "reasons": reasons})
    return sorted(scored, key=lambda r: (-r["score"], r["name"] or ""))[:5]


def run_stats(rows: list) -> dict:
    """Run-quality rollup over AgentRun rows for one agent."""
    total = len(rows)
    done = sum(1 for r in rows if r.status == "done")
    errors = sum(1 for r in rows if r.status in ("error", "interrupted"))
    cancelled = sum(1 for r in rows if r.status in ("cancelled", "denied"))
    running = sum(1 for r in rows if r.status == "running")
    finished = done + errors + cancelled
    approvals = tool_calls = error_steps = 0
    for r in rows:
        try:
            steps = json.loads(r.steps_json or "[]")
        except (ValueError, TypeError, RecursionError):
            steps = []
        for s in steps if isinstance(steps, list) else []:
            kind = s.get("kind") if isinstance(s, dict) else None
            approvals += kind == "approval_needed"
            tool_calls += kind == "tool_call"
            error_steps += kind == "error"
    last = max((r.created_at for r in rows if r.created_at), default=None)
    return {
        "runs": total, "done": done, "errors": errors,
        "cancelled": cancelled, "running": running,
        "success_rate": round(done / finished, 3) if finished else None,
        "tokens": sum(int(r.tokens or 0) for r in rows),
        "cost_usd": round(sum(float(r.cost_usd or 0.0) for r in rows), 4),
        "tool_calls": tool_calls, "approvals_asked": approvals,
        "error_steps": error_steps,
        "last_run_at": last.isoformat() if last else None,
    }
