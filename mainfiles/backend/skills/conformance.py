"""skills/conformance.py — Phase 3 P3-52: Agent Skills spec conformance.

Sangam's skill format IS the Agent Skills standard (anthropics/skills,
Apache 2.0; spec at https://agentskills.io): a skill directory with a
``SKILL.md`` whose YAML frontmatter requires exactly ``name`` +
``description``, followed by instructions, examples and guidelines.
The bundled ``template-skill/SKILL.md`` is the starting point for every
new Sangam skill (adapted from upstream's ``template-skill``); the
``spec/`` directory of anthropics/skills is the conformance reference
(it is a reference, not copied into the product as a feature).

This module is the spec-level verdict that ``run_skill_checks``
(``verify.py``) is not: that function enforces Sangam's *superset*
authoring contract and tolerates a missing ``id``. This module enforces
only the spec's required rules:

* ``name`` — 1-64 chars, lowercase letters/digits/hyphens, and equal to
  the skill directory name;
* ``description`` — 1-1024 chars, saying what the skill does and when
  to use it;
* body — non-empty instructions, with ``## Examples`` and
  ``## Guidelines`` sections (the template's shape);
* ``SKILL.md`` — at most 500 lines.

Sangam's extra frontmatter keys (``id``, ``category``, ``invocation``,
``tags``, ``triggers``, ...) are reported as an informational warning,
never a failure: Sangam needs them operationally (routing keys on
``id``/``triggers``, the Library groups on ``category``) and the spec
tolerates unknown fields. Sangam's older skills keep the D-STAB11-4
dialect — ``name`` as the human display title, the slug in ``id`` —
so they report ``spec-name`` as failed here until converted; the four
document skills were converted in P3-52 and pass.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

SPEC_URL = "https://agentskills.io"
UPSTREAM_REPO = "https://github.com/anthropics/skills"

_SPEC_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_NAME_LEN = 64
MAX_DESC_LEN = 1024
MAX_SKILL_MD_LINES = 500

# Frontmatter fields the Agent Skills spec defines. Everything else a
# skill declares is Sangam-operational, not spec — see module docstring.
SPEC_FRONTMATTER_KEYS = {
    "name",
    "description",
    "license",
    "compatibility",
    "metadata",
    "allowed-tools",
}

TEMPLATE_DIR = Path(__file__).resolve().parent / "template-skill"
TEMPLATE_SKILL_MD = TEMPLATE_DIR / "SKILL.md"


def template_skill_text() -> str:
    """The bundled template-skill SKILL.md text (spec-minimal)."""
    return TEMPLATE_SKILL_MD.read_text(encoding="utf-8")


def _human_title(slug: str) -> str:
    return " ".join(word.capitalize() for word in slug.split("-"))


def validate_skill_slug(name: str) -> str:
    """Validate a spec skill name; return an error string or ""."""
    if not isinstance(name, str) or not name:
        return "name is required"
    if len(name) > MAX_NAME_LEN:
        return f"name is {len(name)} chars (max {MAX_NAME_LEN})"
    if not _SPEC_NAME_RE.match(name):
        return (
            f"name {name!r} must be lowercase letters, digits and "
            "hyphens only (^[a-z0-9]+(-[a-z0-9]+)*$)"
        )
    return ""


def render_template_skill(name: str, description: str) -> str:
    """Render the template-skill with ``name``/``description`` filled in.

    Raises ValueError on an invalid slug or a missing/oversize
    description. The rendered frontmatter carries exactly ``name`` +
    ``description`` — no extra required fields (D-P52-2).
    """
    err = validate_skill_slug(name)
    if err:
        raise ValueError(err)
    if not isinstance(description, str) or not description.strip():
        raise ValueError("description is required")
    if len(description) > MAX_DESC_LEN:
        raise ValueError(f"description is {len(description)} chars (max {MAX_DESC_LEN})")
    text = template_skill_text()
    text = text.replace("name: my-skill", f"name: {name}", 1)
    text = re.sub(
        r"^description:.*$",
        f"description: {description.strip()}",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    text = text.replace("# My Skill Name", f"# {_human_title(name)}", 1)
    return text


def scaffold_skill(name: str, description: str, target_dir: Path) -> dict:
    """Write a spec-conforming SKILL.md from the template into target_dir.

    ``target_dir`` is the skill directory itself (its name must equal
    ``name``). Returns {name, path, skill_md, conformance}. Raises
    ValueError on an invalid slug/description or when the directory
    already holds a SKILL.md (never silently overwrite an existing skill).
    """
    err = validate_skill_slug(name)
    if err:
        raise ValueError(err)
    target_dir = Path(target_dir)
    if target_dir.name != name:
        raise ValueError(
            f"skill directory {target_dir.name!r} must be named {name!r} "
            "(the spec requires name == directory name)"
        )
    md_path = target_dir / "SKILL.md"
    if md_path.exists():
        raise ValueError(f"SKILL.md already exists: {md_path}")
    text = render_template_skill(name, description)
    target_dir.mkdir(parents=True, exist_ok=True)
    md_path.write_text(text, encoding="utf-8")
    return {
        "name": name,
        "path": str(md_path),
        "skill_md": text,
        "conformance": check_agent_skills_conformance(target_dir),
    }


def _parse_conformance_frontmatter(text: str) -> tuple[dict | None, str | None, str | None]:
    """Split SKILL.md into (frontmatter, body, error). Error is "" on success."""
    if not text.startswith("---"):
        return None, None, "SKILL.md has no YAML frontmatter"
    try:
        _, fm, body = text.split("---", 2)
        from ..yaml_safety import safe_load_bounded

        data = safe_load_bounded(fm) or {}
    except (ValueError, yaml.YAMLError) as exc:
        # Unterminated frontmatter (split ValueError) and alias
        # bombs are a frontmatter error, not a crash (FIX14).
        return None, None, f"Frontmatter YAML error: {exc}"
    if not isinstance(data, dict):
        return None, None, "frontmatter is not a mapping"
    return data, body, ""


def _check_spec_name(data: dict, skill_dir: Path, add) -> None:
    name = data.get("name")
    if not isinstance(name, str) or not name:
        add("spec-name", "failed", "name missing")
    elif len(name) > MAX_NAME_LEN:
        add("spec-name", "failed", f"name is {len(name)} chars (max {MAX_NAME_LEN})")
    elif not _SPEC_NAME_RE.match(name):
        add(
            "spec-name",
            "failed",
            f"name {name!r} violates the spec name rule ^[a-z0-9]+(-[a-z0-9]+)*$ (1-64 chars)",
        )
    elif name != skill_dir.name:
        add(
            "spec-name",
            "failed",
            f"name {name!r} != directory {skill_dir.name!r} "
            "(the spec requires name == directory name)",
        )
    else:
        add("spec-name", "passed")


def _check_spec_description(data: dict, add) -> None:
    desc = data.get("description")
    if not isinstance(desc, str) or not desc.strip():
        add("spec-description", "failed", "description missing")
    elif len(desc) > MAX_DESC_LEN:
        add("spec-description", "failed", f"description is {len(desc)} chars (max {MAX_DESC_LEN})")
    else:
        add("spec-description", "passed")


def _check_spec_body(body: str, text: str, add) -> None:
    if not body.strip():
        add("spec-body", "failed", "no instructions below the frontmatter")
    else:
        add("spec-body", "passed")
    # spec-sections: the template's shape — Examples + Guidelines.
    missing_sections = [s for s in ("Examples", "Guidelines") if f"## {s}" not in body]
    if missing_sections:
        add(
            "spec-sections",
            "failed",
            "missing sections: " + ", ".join(f"## {s}" for s in missing_sections),
        )
    else:
        add("spec-sections", "passed")
    # spec-lines: SKILL.md at most 500 lines (spec recommendation).
    total_lines = len(text.splitlines())
    if total_lines > MAX_SKILL_MD_LINES:
        add(
            "spec-lines",
            "failed",
            f"SKILL.md is {total_lines} lines (max {MAX_SKILL_MD_LINES}); "
            "move depth to references/ and lazy-load it",
        )
    else:
        add("spec-lines", "passed")


def _check_spec_extra_keys(data: dict, add) -> None:
    # Informational only — Sangam-operational keys are not spec fields,
    # but the spec tolerates unknown fields.
    extra = sorted(set(data) - SPEC_FRONTMATTER_KEYS)
    if extra:
        add(
            "spec-extra-keys",
            "warning",
            "non-spec frontmatter keys (Sangam-operational, tolerated by "
            "the spec): " + ", ".join(extra),
        )
    else:
        add("spec-extra-keys", "passed")


def check_agent_skills_conformance(skill_dir: Path) -> dict:
    """Validate one skill directory against the Agent Skills spec.

    Returns {skill, checks: [{check, status, detail}], passed, failed,
    skipped, conformant}. Statuses mirror ``run_skill_checks``:
    passed / failed / skipped / warning. ``conformant`` is True when no
    check failed (warnings do not block — see module docstring).
    """
    skill_dir = Path(skill_dir)
    checks: list[dict] = []

    def add(check: str, status: str, detail: str = "") -> None:
        checks.append({"check": check, "status": status, "detail": detail})

    md = skill_dir / "SKILL.md"
    if not md.exists():
        add("spec-frontmatter", "failed", "SKILL.md missing")
        return {
            "skill": skill_dir.name,
            "checks": checks,
            "passed": 0,
            "failed": 1,
            "skipped": 0,
            "conformant": False,
        }
    text = md.read_text(encoding="utf-8")
    data, body, error = _parse_conformance_frontmatter(text)
    if error:
        add("spec-frontmatter", "failed", error)
        return {
            "skill": skill_dir.name,
            "checks": checks,
            "passed": 0,
            "failed": 1,
            "skipped": 0,
            "conformant": False,
        }
    _check_spec_name(data, skill_dir, add)
    _check_spec_description(data, add)
    _check_spec_body(body, text, add)
    _check_spec_extra_keys(data, add)
    passed = sum(1 for c in checks if c["status"] == "passed")
    failed = sum(1 for c in checks if c["status"] == "failed")
    skipped = sum(1 for c in checks if c["status"] == "skipped")
    return {
        "skill": skill_dir.name,
        "checks": checks,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "conformant": failed == 0,
    }
