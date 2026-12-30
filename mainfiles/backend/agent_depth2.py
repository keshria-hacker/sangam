"""Agent/skill depth, second pass (P8-AGENT-2): pure helpers.

Ideas adapted at idea level only (no code copied; AGPL/GPL sources are
ideas-only): a workspace agent's avatar/background/voice/share shape,
a per-agent diary (the agent's own home), per-model skill bindings, a
skill graph view, a local registry freshness check, and a two-axis
(Standards vs Spec) code review run as two parallel passes whose
findings are never merged into one score.

Trust: single-person. Sharing is an opt-in read-only card behind an
unguessable token the owner can revoke; the card never carries the
system prompt, tools, skills or knowledge sources. Freshness is a
local check only — it never fetches or installs anything.
"""
from __future__ import annotations

import asyncio
import re
import secrets
from datetime import UTC, datetime

AVATAR_COLORS = ("slate", "teal", "amber", "rose", "indigo", "green", "stone")
BACKGROUNDS = ("plain", "soft", "grid", "dots", "lines")
SHARE_VISIBILITIES = ("private", "link")
DIARY_KINDS = ("note", "run", "decision")
MAX_TIMER_SECONDS = 300
_VOICE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_INITIALS_RE = re.compile(r"[^A-Za-z0-9]")


def clean_avatar(name: str, initials, color, background, voice_id) -> dict:
    """Validate the workspace-agent shape fields. Unknown preset
    values fall back to plain defaults rather than being stored."""
    raw = _INITIALS_RE.sub("", str(initials or ""))[:2].upper()
    if not raw:
        words = [w for w in re.split(r"\s+", (name or "").strip()) if w]
        raw = "".join(w[0] for w in words[:2]).upper() or "A"
    voice = str(voice_id or "").strip()
    return {
        "avatar_initials": raw,
        "avatar_color": color if color in AVATAR_COLORS else "slate",
        "background": background if background in BACKGROUNDS else "plain",
        "voice_id": voice if _VOICE_RE.match(voice) else None,
    }


def new_share_token() -> str:
    return secrets.token_urlsafe(24)[:40]


def share_card(agent) -> dict:
    """The public read-only card for a link-shared agent. Deliberately
    excludes system_prompt, tool_names, skill_names, knowledge and
    budgets — a viewer sees who the agent is, not how it is built."""
    from .agent_depth import parse_json_list  # noqa: PLC0415 — avoid cycle at import

    return {
        "name": agent.name,
        "description": agent.description,
        "avatar_initials": getattr(agent, "avatar_initials", None),
        "avatar_color": getattr(agent, "avatar_color", None) or "slate",
        "background": getattr(agent, "background", None) or "plain",
        "voice_id": getattr(agent, "voice_id", None),
        "tags": parse_json_list(getattr(agent, "tags", None)),
        "suggested_prompts": parse_json_list(
            getattr(agent, "suggested_prompts", None)),
        "shared": True,
    }


def diary_context(entries: list, *, cap_chars: int = 3000) -> str:
    """Newest-first diary entries as a system-prompt block (capped).
    ``entries`` are rows/dicts with kind/title/body/created_at."""
    if not entries:
        return ""
    lines, used = [], 0
    for e in entries:
        get = (lambda k, e=e: e.get(k)) if isinstance(e, dict) else (
            lambda k, e=e: getattr(e, k, None))
        when = get("created_at")
        stamp = when.date().isoformat() if hasattr(when, "date") else ""
        line = f"- [{get('kind') or 'note'}{(' ' + stamp) if stamp else ''}] " \
               f"{get('title') or ''}: {(get('body') or '')[:400]}"
        if used + len(line) > cap_chars:
            break
        lines.append(line)
        used += len(line)
    if not lines:
        return ""
    return ("Your diary — your own notes and past run summaries, newest "
            "first. Use them; do not repeat work they say is done:\n"
            + "\n".join(lines))


def clean_timer_seconds(value) -> int | None:
    """A wait_timer duration: 1..300s, or None when invalid. The cap
    is the point — a timer is a pause inside a run, not a scheduler
    (automations own long waits)."""
    # P18-AUTO-AGENT: true is not 1 second, and int(inf) raised
    # OverflowError out of the loop.
    if isinstance(value, bool):
        return None
    try:
        seconds = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return seconds if 1 <= seconds <= MAX_TIMER_SECONDS else None


def skill_graph(*, skills: list[dict], agents: list[dict],
                model_bindings: list[dict], packs: list[dict]) -> dict:
    """Nodes + edges for the skill graph view.

    skills: [{id, name, dependencies, pack?}]; agents: [{id, name,
    skill_names}]; model_bindings: [{model_id, skill_names}];
    packs: [{name, skills, enabled}]. Bound-but-uninstalled skills
    still appear as nodes (marked missing) so a stale binding is
    visible in the graph, not silently dropped.
    """
    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    def node(nid: str, kind: str, label: str, **extra) -> None:
        nodes.setdefault(nid, {"id": nid, "kind": kind, "label": label, **extra})

    known = set()
    for s in skills:
        known.add(s["id"])
        node(f"skill:{s['id']}", "skill", s.get("name") or s["id"],
             installed=True)
        for dep in s.get("dependencies") or []:
            node(f"skill:{dep}", "skill", dep, installed=dep in known)
            edges.append({"from": f"skill:{s['id']}", "to": f"skill:{dep}",
                          "kind": "depends_on"})
    for p in packs:
        node(f"pack:{p['name']}", "pack", p["name"],
             enabled=bool(p.get("enabled")))
        for sid in p.get("skills") or []:
            node(f"skill:{sid}", "skill", sid, installed=sid in known)
            edges.append({"from": f"pack:{p['name']}", "to": f"skill:{sid}",
                          "kind": "contains"})
    for a in agents:
        node(f"agent:{a['id']}", "agent", a.get("name") or a["id"])
        for sid in a.get("skill_names") or []:
            node(f"skill:{sid}", "skill", sid, installed=sid in known)
            edges.append({"from": f"agent:{a['id']}", "to": f"skill:{sid}",
                          "kind": "binds"})
    for b in model_bindings:
        node(f"model:{b['model_id']}", "model", b["model_id"])
        for sid in b.get("skill_names") or []:
            node(f"skill:{sid}", "skill", sid, installed=sid in known)
            edges.append({"from": f"model:{b['model_id']}",
                          "to": f"skill:{sid}", "kind": "binds"})
    # A dependency node created before its skill was seen may carry a
    # stale installed flag; recompute from the final known set.
    for n in nodes.values():
        if n["kind"] == "skill":
            n["installed"] = n["id"][len("skill:"):] in known
    counts: dict[str, int] = {}
    for n in nodes.values():
        counts[n["kind"]] = counts.get(n["kind"], 0) + 1
    return {"nodes": sorted(nodes.values(),
                             key=lambda n: (n["kind"], n["label"].lower())),
            "edges": edges, "counts": counts,
            "missing_skills": sorted(
                n["id"][len("skill:"):] for n in nodes.values()
                if n["kind"] == "skill" and not n["installed"])}


def freshness_report(*, packs: list[dict], skill_count: int,
                     bound_skill_ids: list[str],
                     installed_skill_ids: set[str]) -> dict:
    """Local registry freshness: pack pins vs on-disk versions and
    bound-but-missing skills. No network, no installs — an update is
    reported, applying it stays a user act (enable/pin in Skills)."""
    pack_rows, updates = [], []
    for p in packs:
        pinned, available = p.get("pinned_version"), p.get("version")
        update = bool(pinned and available and pinned != available)
        if update:
            updates.append(p["name"])
        pack_rows.append({
            "name": p["name"], "version": available,
            "pinned_version": pinned, "enabled": bool(p.get("enabled")),
            "skill_count": len(p.get("skills") or []),
            "update_available": update,
            "unpinned": pinned is None,
        })
    missing = sorted({s for s in bound_skill_ids
                      if s not in installed_skill_ids})
    return {
        "checked_at": datetime.now(UTC).isoformat(),
        "scope": "local only — no network fetch, nothing installed",
        "skills_loaded": skill_count,
        "packs": pack_rows,
        "packs_with_updates": updates,
        "bound_missing_skills": missing,
        "fresh": not updates and not missing,
    }


# ------------------------------------------------------- two-axis review
# Standards (does the code follow the codebase's own rules?) and Spec
# (does it do what was asked?) are judged in parallel and reported
# side by side. They are never averaged: code can be clean and wrong,
# or correct and unmaintainable, and the reader needs both verdicts.

def two_axis_prompts(diff: str, spec: str, standards: str = "") -> dict:
    diff = (diff or "")[:60000]
    spec = (spec or "")[:8000]
    standards = (standards or "")[:8000]
    return {
        "standards": [
            {"role": "system", "content":
             "You review code ONLY against coding standards: naming, "
             "structure, error handling, tests, and the codebase rules "
             "given. Ignore whether it implements the right feature. "
             "List findings worst-first, each citing the file/line or "
             "hunk. End with exactly one line: "
             "VERDICT: pass | pass-with-fixes | rework"},
            {"role": "user", "content":
             f"Codebase standards:\n{standards or '(general good practice)'}\n\n"
             f"Change under review:\n{diff}"},
        ],
        "spec": [
            {"role": "system", "content":
             "You review a change ONLY against its specification: does "
             "it do what was asked, cover the stated edge cases, and "
             "avoid doing things that were not asked? Ignore code "
             "style. List gaps worst-first, each naming the spec point "
             "it violates. End with exactly one line: "
             "VERDICT: pass | pass-with-fixes | rework"},
            {"role": "user", "content":
             f"Specification:\n{spec}\n\nChange under review:\n{diff}"},
        ],
    }


_VERDICT_RE = re.compile(
    r"VERDICT:\s*(pass-with-fixes|pass|rework)", re.IGNORECASE)


def parse_axis_verdict(text: str) -> str | None:
    match = _VERDICT_RE.search(text or "")
    return match.group(1).lower() if match else None


async def two_axis_review(completer, *, diff: str, spec: str,
                          standards: str = "") -> dict:
    """Run both axes in parallel (one completer call each). A missing
    VERDICT line is reported as null, never guessed from prose."""
    prompts = two_axis_prompts(diff, spec, standards)
    standards_text, spec_text = await asyncio.gather(
        completer(prompts["standards"]), completer(prompts["spec"]))
    return {
        "standards": {"findings": standards_text,
                      "verdict": parse_axis_verdict(standards_text)},
        "spec": {"findings": spec_text,
                 "verdict": parse_axis_verdict(spec_text)},
        "note": "Two separate verdicts by design — never averaged. "
                "Clean-but-wrong and correct-but-messy both need fixing.",
    }
