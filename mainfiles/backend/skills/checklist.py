"""skills/checklist.py — Phase 3 P3-22 (reference #7,
K-Dense-AI/scientific-agent-skills, MIT): validation checklists
inside skills.

The transferable pattern from the source repo is that each skill
carries its own validation checklist — the domain conventions and
the checks for its tool — and the agent loop must run the checklist
before declaring the step done. Sangam's form of it:

* A skill declares its checklist as a ``## Validation checklist``
  section in SKILL.md, one requirement per ``- [ ]`` line. An item
  may carry a backticked machine key (``- [ ] `claims-cited`: ...``)
  when a deterministic evaluator exists for it (currently only the
  research pipeline's report gate evaluates keys); items without a
  key are evidence for a human or an agent loop to supply.
* :func:`validate_step` is the generic agent-loop gate: evidence is
  supplied per item (by index or by key) and the step is complete
  only when every item passes. It fails closed — a skill with no
  checklist cannot gate a step, and missing evidence fails the item
  instead of passing it silently.
* :func:`parse_validation_checklist` is the single parser; the
  ``validation-checklist`` check in ``verify.run_skill_checks``
  uses it too, so the authoring contract and the runtime gate can
  never drift apart.

No upstream text is copied here; the parser and the gate are
original Sangam code. The checklist ITEMS live in the SKILL.md
files and are original Sangam wording.
"""
from __future__ import annotations

import re
from pathlib import Path

# A level-2 "Validation checklist" heading; the section runs until
# the next level-2 heading (or end of file).
_CHECKLIST_HEADING_RE = re.compile(
    r"^##\s+validation checklist\b.*$", re.IGNORECASE | re.MULTILINE
)
_NEXT_HEADING_RE = re.compile(r"^##\s", re.MULTILINE)
# `- [ ] item` or `- [x] item`, with an optional backticked machine
# key (`- [ ] `key`: item`). The `[x]` form is still a requirement —
# the box is authoring state, not evidence; evidence is supplied to
# validate_step, never read from the file.
_ITEM_RE = re.compile(
    r"^\s*-\s*\[[ xX]\]\s*(?:`([^`]+)`:\s*)?(.+?)\s*$"
)

# Minimum items for a checklist to count as a real checklist (the
# verify.py authoring check enforces this when a section is present).
MIN_CHECKLIST_ITEMS = 2


def parse_validation_checklist(text: str) -> list[dict]:
    """Parse the ``## Validation checklist`` section of SKILL.md text.

    Returns a list of ``{"index": int, "key": str | None, "item": str}``
    in file order, or ``[]`` when there is no such section. Items
    stop at the next level-2 heading, so a checklist cannot swallow
    the rest of the file by accident.
    """
    match = _CHECKLIST_HEADING_RE.search(text or "")
    if match is None:
        return []
    section = (text or "")[match.end():]
    next_heading = _NEXT_HEADING_RE.search(section)
    if next_heading is not None:
        section = section[: next_heading.start()]
    items: list[dict] = []
    for line in section.splitlines():
        parsed = _ITEM_RE.match(line)
        if parsed is None:
            continue
        key, item = parsed.group(1), parsed.group(2).strip()
        if not item:
            continue
        items.append({"index": len(items), "key": key, "item": item})
    return items


def _repo_root(repo_root: Path | None) -> Path:
    if repo_root is not None:
        return Path(repo_root)
    # mainfiles/backend/skills/checklist.py -> repo root is parents[3].
    return Path(__file__).resolve().parents[3]


def _find_skill_md(skill_id: str, repo_root: Path | None = None) -> Path | None:
    """Locate a skill's SKILL.md by id (dir name).

    Search order mirrors the discovery sources: bundled pack skills
    first, then user-installed config skills. Returns None when the
    id matches no skill dir on disk.
    """
    wanted = (skill_id or "").strip()
    if not wanted:
        return None
    root = _repo_root(repo_root)
    candidates = [
        root / "mainfiles" / "backend" / "skills" / "packs",
        root / "mainfiles" / "config" / "skills",
    ]
    # Packs: packs/<pack>/skills/<id>/SKILL.md
    packs_root = candidates[0]
    if packs_root.is_dir():
        for pack_dir in sorted(packs_root.iterdir()):
            md = pack_dir / "skills" / wanted / "SKILL.md"
            if md.is_file():
                return md
    # User skills: config/skills/<id>/SKILL.md
    config_root = candidates[1]
    if config_root.is_dir():
        md = config_root / wanted / "SKILL.md"
        if md.is_file():
            return md
    return None


def checklist_items_for_skill(
    skill_id: str, repo_root: Path | None = None
) -> list[dict]:
    """Parsed validation-checklist items for a skill id, or []."""
    md = _find_skill_md(skill_id, repo_root)
    if md is None:
        return []
    try:
        return parse_validation_checklist(md.read_text(encoding="utf-8"))
    except OSError:
        return []


def checklist_items_for_dir(skill_dir: Path) -> list[dict]:
    """Parsed validation-checklist items for a skill directory."""
    md = Path(skill_dir) / "SKILL.md"
    try:
        return parse_validation_checklist(md.read_text(encoding="utf-8"))
    except OSError:
        return []


def _evidence_outcome(value: object) -> tuple[bool, str]:
    """Normalise one evidence value to (passed, note).

    Accepted forms: a bool, or ``{"passed": bool, "note": str}``.
    Anything else fails the item — malformed evidence is not
    evidence.
    """
    if isinstance(value, bool):
        return value, ""
    if isinstance(value, dict):
        return bool(value.get("passed")), str(value.get("note") or "")
    return False, (
        "evidence must be a bool or {\"passed\": bool, \"note\": str}, "
        f"got {type(value).__name__}"
    )


def _lookup_evidence(evidence: dict, item: dict) -> tuple[bool, object | None]:
    """Find the evidence entry for one checklist item, by key or index."""
    if not isinstance(evidence, dict):
        return False, None
    key = item.get("key")
    if key is not None and key in evidence:
        return True, evidence[key]
    if item["index"] in evidence:
        return True, evidence[item["index"]]
    if str(item["index"]) in evidence:
        return True, evidence[str(item["index"])]
    return False, None


def validate_step(
    skill_id: str,
    evidence: dict | None,
    repo_root: Path | None = None,
) -> dict:
    """Run a skill's validation checklist against supplied evidence.

    ``evidence`` maps each checklist item — by machine ``key`` when
    the item has one, else by 0-based ``index`` (int or str) — to a
    bool or ``{"passed": bool, "note": str}``. The step is complete
    only when every item passes. Fails closed: an unknown skill
    raises ValueError, a skill with no checklist returns
    ``complete: False`` with an error (a missing checklist cannot
    declare a step done), and an item with no evidence fails with
    the reason named.
    """
    if _find_skill_md(skill_id, repo_root) is None:
        raise ValueError(f"Skill not found: {skill_id}")
    items = checklist_items_for_skill(skill_id, repo_root)
    return _validate_items(skill_id, items, evidence or {})


def validate_step_for_dir(skill_dir: Path, evidence: dict | None) -> dict:
    """Same gate as :func:`validate_step`, for an already-resolved dir."""
    skill_dir = Path(skill_dir)
    items = checklist_items_for_dir(skill_dir)
    return _validate_items(skill_dir.name, items, evidence or {})


def _validate_items(skill_id: str, items: list[dict], evidence: dict) -> dict:
    if not items:
        return {
            "skill_id": skill_id,
            "complete": False,
            "passed": 0,
            "failed": [],
            "total": 0,
            "items": [],
            "error": "skill has no validation checklist",
        }
    checked: list[dict] = []
    failed: list[dict] = []
    for item in items:
        found, value = _lookup_evidence(evidence, item)
        if not found:
            passed, reason = False, "no evidence supplied for this item"
        else:
            passed, note = _evidence_outcome(value)
            reason = note or ("" if passed else "evidence reports the item as not passed")
        entry = {
            "index": item["index"],
            "key": item["key"],
            "item": item["item"],
            "passed": passed,
        }
        if reason:
            entry["reason"] = reason
        checked.append(entry)
        if not passed:
            failed.append(entry)
    return {
        "skill_id": skill_id,
        "complete": not failed,
        "passed": len(checked) - len(failed),
        "failed": failed,
        "total": len(checked),
        "items": checked,
    }
