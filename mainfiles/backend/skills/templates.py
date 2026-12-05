"""skills/templates.py — agent task templates (SG-0107, D-SK-5/D-SK-6).

One template per agent task kind the requirement names: code review,
research, debugging, testing, docs and project planning. Each template
maps to one bundled skill with typed inputs, plus default budgets.
``resolve_template`` validates the caller's params against the skill's
declared parameter schema (the executor's validation model — the same
rules execution would apply, so a template cannot accept what
execution would reject) and renders the skill prompt with those
values (``SkillRegistry.build_prompt`` substitutes ``{{param}}``
placeholders, D-SK-5).

Budgets are defaults recorded on the template, not a new enforcement
layer: enforcement is the existing code-agent ``max_iterations`` /
``max_tools_per_run`` and the executor timeout. Testing gets more
iterations (RED–GREEN–REFACTOR loops legitimately iterate); docs
gets fewer tools (writing is tool-light).
"""
from __future__ import annotations

from typing import Any

from .registry import SkillRegistry, get_registry

# template -> {skill_id, description, budgets}
AGENT_TASK_TEMPLATES: dict[str, dict[str, Any]] = {
    "code-review": {
        "skill_id": "code-review",
        "description": "Review code on two axes (Standards + Spec) with severity-graded findings.",
        "budgets": {"max_iterations": 8, "max_tools_per_run": 5, "timeout_seconds": 60},
    },
    "research": {
        "skill_id": "literature-review",
        "description": "Structured literature review — map what is known, find the gaps, synthesize.",
        "budgets": {"max_iterations": 8, "max_tools_per_run": 5, "timeout_seconds": 60},
    },
    "debugging": {
        "skill_id": "debugging",
        "description": "Systematically debug an error — symptoms, hypotheses, isolation, verified fix.",
        "budgets": {"max_iterations": 8, "max_tools_per_run": 5, "timeout_seconds": 60},
    },
    "testing": {
        "skill_id": "tdd",
        "description": "Test-driven development, one vertical slice at a time: RED, GREEN, REFACTOR.",
        "budgets": {"max_iterations": 12, "max_tools_per_run": 5, "timeout_seconds": 60},
    },
    "docs": {
        "skill_id": "docs-writing",
        "description": "Write clear, structured documentation for a stated topic and audience.",
        "budgets": {"max_iterations": 8, "max_tools_per_run": 3, "timeout_seconds": 60},
    },
    "project-planning": {
        "skill_id": "sdd-workflow",
        "description": "Spec-driven planning — constitution, specify, plan, tasks, then implement.",
        "budgets": {"max_iterations": 8, "max_tools_per_run": 5, "timeout_seconds": 60},
    },
}


def list_templates() -> list[dict[str, Any]]:
    """Every template with its skill id, description and budgets."""
    return [{"template": name, "skill_id": entry["skill_id"],
             "description": entry["description"],
             "budgets": dict(entry["budgets"])}
            for name, entry in AGENT_TASK_TEMPLATES.items()]


def resolve_template(name: str, params: dict[str, Any] | None = None,
                     registry: SkillRegistry | None = None) -> dict[str, Any]:
    """Resolve a template + typed params to a skill prompt and budgets.

    Raises ValueError for an unknown template, an unknown skill, a
    missing required parameter, or a wrong-typed parameter (the
    executor's validation message is preserved).
    """
    entry = AGENT_TASK_TEMPLATES.get(name)
    if entry is None:
        raise ValueError(
            f"Unknown agent task template: {name!r} "
            f"(known: {', '.join(sorted(AGENT_TASK_TEMPLATES))})")
    reg = registry if registry is not None else get_registry()
    skill = reg.get(entry["skill_id"])
    if skill is None:
        raise ValueError(
            f"Template {name!r} maps to skill {entry['skill_id']!r}, "
            "which is not installed")
    values = dict(params or {})
    # Same validation as execution (executor._build_validation_model):
    # a template must not accept what execution would reject.
    from pydantic import ValidationError

    from .executor import _build_validation_model

    try:
        validated = _build_validation_model(skill)(**values)
        values = validated.model_dump()
    except ValidationError as exc:
        errors = []
        for error in exc.errors():
            field = " -> ".join(str(loc) for loc in error["loc"])
            errors.append(f"{field}: {error['msg']}")
        raise ValueError(f"Parameter validation failed: {'; '.join(errors)}") from exc
    prompt = reg.build_prompt(entry["skill_id"], **values)
    return {"template": name, "skill_id": entry["skill_id"],
            "prompt": prompt, "budgets": dict(entry["budgets"])}
