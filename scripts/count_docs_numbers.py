"""Count the tree numbers that ARCHITECTURE.md cites (stabilisation batch 13,
D-STAB13-8).

Every number in ARCHITECTURE.md §2/§3.4/§12/§13.3 that can be computed from
the tree is computed here, so a doc edit never hand-invents a count. Run:
``python scripts/count_docs_numbers.py`` (prints JSON; exit 0). The §3.4
router table is checked, not generated: every ``api_routes/*.py`` module
must be listed in ARCHITECTURE.md §3.4 and every module listed there must
exist (run with ``--check-arch`` to enforce it, exit 2 on a mismatch).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCH = ROOT / "ARCHITECTURE.md"


def table_inventory() -> dict[str, str]:
    """Table name -> defining module (relative path), from __tablename__."""
    tables: dict[str, str] = {}
    for py in (ROOT / "mainfiles" / "backend").rglob("*.py"):
        text = py.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r'__tablename__\s*=\s*"([^"]+)"', text):
            tables[m.group(1)] = str(py.relative_to(ROOT))
    return tables


def count() -> dict:
    route_modules = sorted(
        p.name
        for p in (ROOT / "mainfiles" / "backend" / "api_routes").glob("*.py")
        if p.name != "__init__.py"
    )
    test_files = sorted(
        str(p.relative_to(ROOT)) for p in (ROOT / "tests").rglob("test_*.py")
    )
    js_files = sorted(
        str(p.relative_to(ROOT / "mainfiles" / "frontend" / "js"))
        for p in (ROOT / "mainfiles" / "frontend" / "js").rglob("*.js")
    )
    js_by_dir: dict[str, int] = {}
    for rel in js_files:
        js_by_dir[rel.split("/")[0]] = js_by_dir.get(rel.split("/")[0], 0) + 1
    ci_text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    # Top-level YAML keys under `jobs:` only (exclude `on:` triggers).
    jobs_section = ci_text.split("jobs:", 1)[1]
    ci_jobs = re.findall(r"^  ([a-z][a-z0-9_-]*):\s*$", jobs_section, flags=re.M)
    tables = table_inventory()
    revisions = sorted(
        p.name.split("_")[0]
        for p in (ROOT / "mainfiles" / "backend" / "migrations" / "versions").glob("*.py")
    )
    skill_files = sorted(
        str(p.relative_to(ROOT)) for p in ROOT.rglob("SKILL.md")
        if ".venv-linux" not in p.parts and "node_modules" not in p.parts
    )
    features_js = (ROOT / "mainfiles" / "frontend" / "js" / "features" / "tabs" / "features.js").read_text(encoding="utf-8")
    tabs = len(re.findall(r"\{\s*id: '", features_js))
    return {
        "route_modules": len(route_modules),
        "route_module_names": route_modules,
        "test_files": len(test_files),
        "frontend_js_files": len(js_files),
        "frontend_js_by_top_dir": js_by_dir,
        "ci_jobs": ci_jobs,
        "tables": len(tables),
        "table_names": sorted(tables),
        "alembic_revisions": len(revisions),
        "skill_md_files": len(skill_files),
        "feature_tabs": tabs,
    }


def check_arch(numbers: dict) -> list[str]:
    """Every route module listed in ARCHITECTURE §3.4, and no stale entry."""
    text = ARCH.read_text(encoding="utf-8")
    section = text[text.index("### 3.4 Router Mounting"):text.index("## 4. Frontend Architecture")]
    listed = set(re.findall(r"\| `([a-z0-9_]+\.py)` \|", section))
    actual = set(numbers["route_module_names"])
    problems = []
    for missing in sorted(actual - listed):
        problems.append(f"§3.4 missing route module: {missing}")
    for stale in sorted(listed - actual):
        problems.append(f"§3.4 lists a module that does not exist: {stale}")
    return problems


def main() -> int:
    if "--arch-13-3" in sys.argv:
        tables = table_inventory()
        print("| Table | Defined in |")
        print("| --- | --- |")
        for name in sorted(tables):
            print(f"| `{name}` | `{tables[name]}` |")
        print(f"\n<!-- {len(tables)} tables. Regenerate: python scripts/count_docs_numbers.py --arch-13-3 -->")
        return 0
    numbers = count()
    print(json.dumps(numbers, indent=1))
    if "--check-arch" in sys.argv:
        problems = check_arch(numbers)
        if problems:
            print("ARCHITECTURE §3.4 mismatches:", file=sys.stderr)
            for p in problems:
                print(f"  - {p}", file=sys.stderr)
            return 2
        print("ARCHITECTURE §3.4 covers all route modules.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
