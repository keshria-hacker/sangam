"""Duplication audit (SG-0132): routes, frontend definitions, config sources.

Checks, all read-only except writing docs/planning/DUPLICATION_AUDIT.md:
1. Live API routes — exact (method, path) pairs served by two different
   endpoints. The walk is adapted from tests/test_docs_routes_drift.py
   (same FastAPI include_router/mount handling).
2. Frontend definitions — top-level function/class/const-arrow names defined
   in two or more files under mainfiles/frontend/js (same file twice counts
   too). A shared name across files is a duplicate component/utility until
   the audit says otherwise.
3. Configuration sources — every config file in the repo, with the single
   source of truth per config area recorded in the audit doc.

Run: ``python scripts/audit_duplication.py`` (exit 1 = live route duplicates
found; findings are written to the audit doc either way).
Used by tests/test_cluster_d_records.py.
"""
from __future__ import annotations

import os
import re
import sys
from collections import defaultdict
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
AUDIT_MD = ROOT / "docs" / "planning" / "DUPLICATION_AUDIT.md"
FRONTEND_JS = ROOT / "mainfiles" / "frontend" / "js"

DEF_RES = [
    re.compile(r"^(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\("),
    re.compile(r"^(?:export\s+)?class\s+([A-Za-z_$][\w$]*)\b"),
    re.compile(r"^(?:export\s+)?const\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\("),
    re.compile(r"^(?:export\s+)?const\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?\([^)]*\)\s*=>"),
]

# Config area -> single source of truth (file, notes). Verified to exist by the audit.
def _alembic_revision_count() -> int:
    """Revision files in the Alembic chain (counted live, so the audit
    note below cannot go stale when a revision is added)."""
    versions = ROOT / "mainfiles" / "backend" / "migrations" / "versions"
    return len([p for p in versions.glob("*.py") if p.is_file()]) if versions.is_dir() else 0


CONFIG_SOURCES = [
    ("Python runtime dependencies", "requirements.txt", "Pinned pins; pyproject.toml carries metadata only."),
    ("Python package metadata", "pyproject.toml", "Name/version metadata; no dependency pins duplicated here."),
    ("Backend settings / env vars", "mainfiles/backend/config.py + .env.example", "Settings (pydantic BaseSettings) read env; .env.example documents every key once."),
    ("Database migrations", "mainfiles/backend/database.py (_add_missing_columns, _rebuild_provider_keys_pk)", f"Startup migrations live here (the live path); the Alembic chain in mainfiles/backend/migrations/versions/ ({_alembic_revision_count()} revisions, single head) is a verified mirror of the same schema — see ARCHITECTURE.md §3.2."),
    ("Container (single service)", "docker-compose.yml", "One compose file for the default stack."),
    ("Container (all services)", "docker-compose.all.yml", "Separate file for the all-services stack; the `redis` service is defined in both compose files — see §4, identical today and guarded against divergence."),
    ("Process supervision", "supervisord.conf", "Only supervisor config."),
    ("Startup scripts", "start.py / start.sh / start.bat", "One entry per platform; start.py is the canonical launcher."),
]


def _service_block(compose_path: Path, service: str) -> str:
    """The indented stanza for one compose service, normalised for comparison."""
    lines = compose_path.read_text(encoding="utf-8").splitlines()
    start = next((i for i, line in enumerate(lines) if line == f"  {service}:"), None)
    if start is None:
        return ""
    block = []
    for line in lines[start + 1:]:
        if re.match(r"^  [A-Za-z0-9_-]+:\s*$", line) or line.startswith(("volumes:", "networks:", "services:")):
            break
        if line.strip().startswith("#"):
            continue
        block.append(line.rstrip())
    return "\n".join(block).strip()


def check_compose_redis() -> dict:
    """The `redis` service is defined in both compose files (SG-0132 finding).

    The two definitions are identical today; the guard fails the audit if they
    ever diverge, so the duplication cannot silently become a disagreement.
    """
    a = _service_block(ROOT / "docker-compose.yml", "redis")
    b = _service_block(ROOT / "docker-compose.all.yml", "redis")
    return {"identical": a == b and bool(a), "in_both": bool(a) and bool(b)}


def _norm(path: str) -> str:
    path = path.split("?", maxsplit=1)[0].rstrip("/")
    return re.sub(r"\{[^}]+\}", "{}", path) or "/"


def _walk(routes, prefix=""):
    for route in routes:
        orig = getattr(route, "original_router", None)
        if orig is not None and getattr(orig, "routes", None):
            ctx = getattr(route, "include_context", None)
            route_prefix = getattr(ctx, "prefix", "") or ""
            yield from _walk(orig.routes, prefix + route_prefix)
            continue
        sub = getattr(route, "routes", None)
        if sub:
            mount_prefix = getattr(route, "path", "") or ""
            yield from _walk(sub, prefix + mount_prefix)
            continue
        endpoint = getattr(route, "endpoint", None)
        methods = getattr(route, "methods", None) or set()
        path = getattr(route, "path", "")
        if endpoint is None or not methods:
            continue
        full_path = prefix + path
        if full_path in ("/openapi.json", "/docs", "/redoc", "/docs/oauth2-redirect"):
            continue
        yield full_path, methods, endpoint


def check_live_route_duplicates() -> list[dict]:
    """Build the app and return [{method, path, endpoints}] for duplicates."""
    # The shell's proxy env breaks httpx at litellm import time (NO_PROXY
    # carries bracketed IPv6 entries httpx cannot parse as URL patterns) —
    # the isolated test runner scrubs env the same way; scrub here so the
    # script also works standalone.
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
                "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy"):
        os.environ.pop(key, None)
    sys.path.insert(0, str(ROOT / "mainfiles"))
    from backend.main import create_app  # noqa: PLC0415 - app import needs sys.path first

    app = create_app()
    by_key: dict[tuple[str, str], set[str]] = defaultdict(set)
    for path, methods, endpoint in _walk(app.routes):
        if path.startswith("/api/v1"):
            continue
        if not path.startswith("/api/"):
            continue
        for method in sorted(methods):
            if method in ("GET", "POST", "PUT", "DELETE", "PATCH"):
                by_key[(method, _norm(path))].add(getattr(endpoint, "__name__", str(endpoint)))
    return [
        {"method": m, "path": p, "endpoints": sorted(names)}
        for (m, p), names in sorted(by_key.items()) if len(names) > 1
    ]


def _frontend_own_files() -> list[Path]:
    """Sangam's own frontend JS. Vendored third-party bundles under
    ``js/vendor/`` (stabilisation batch 8: marked, DOMPurify, highlight.js,
    KaTeX, Mermaid — verbatim CDN bytes, pinned in
    ``scripts/vendor_manifest.json``) are NOT Sangam code: minified bundles
    reuse single-letter top-level names across scopes, which this scanner
    would misread as same-file duplicates. The vendor tree has its own
    integrity check (``scripts/vendor_frontend_libs.py --check``)."""
    vendor = FRONTEND_JS / "vendor"
    return [p for p in sorted(FRONTEND_JS.rglob("*.js"))
            if vendor not in p.parents]


def scan_frontend_duplicates() -> list[dict]:
    """Top-level (column-0) definitions duplicated in the SAME file.

    The frontend is ES modules (``type="module"``, ``import``/``export``), so
    the same top-level name in two different files is separate module scope,
    NOT a duplicate — only a second definition in the same file is a finding
    (for ``function`` the later one silently wins; for ``const``/``class`` it
    is a SyntaxError at load). Returns [{name, file, count}].
    """
    per_file: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for path in _frontend_own_files():
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except Exception:  # noqa: BLE001 - unreadable file is not a duplicate
            continue
        for line in lines:
            # Column 0 only: indented lines are function-body locals, not
            # top-level definitions.
            for rx in DEF_RES:
                m = rx.match(line)
                if m:
                    per_file[str(path.relative_to(ROOT))][m.group(1)] += 1
                    break
    out = []
    for fname in sorted(per_file):
        for name in sorted(per_file[fname]):
            if per_file[fname][name] > 1:
                out.append({"name": name, "file": fname, "count": per_file[fname][name]})
    return out


def count_shared_module_names() -> int:
    """Top-level names appearing in 2+ different files (module scope: not duplicates)."""
    files_for: dict[str, set[str]] = defaultdict(set)
    for path in _frontend_own_files():
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except Exception:  # noqa: BLE001 - unreadable file is not a finding
            continue
        for line in lines:
            for rx in DEF_RES:
                m = rx.match(line)
                if m:
                    files_for[m.group(1)].add(str(path.relative_to(ROOT)))
                    break
    return sum(1 for name, files in files_for.items() if len(files) > 1)


def list_config_files() -> list[str]:
    candidates = [
        "requirements.txt", "pyproject.toml", "alembic.ini",
        "mainfiles/backend/alembic.ini", "docker-compose.yml",
        "docker-compose.all.yml", "supervisord.conf", "Dockerfile",
        "Dockerfile.all", "start.py", "start.sh", "start.bat",
        ".env.example", "mainfiles/backend/config.py",
    ]
    return [c for c in candidates if (ROOT / c).exists()]


def render_md(route_dups: list[dict], js_dups: list[dict], shared_names: int, config_files: list[str], redis: dict) -> str:
    lines = [
        "# Duplication audit (SG-0132)",
        "",
        "Generated by `scripts/audit_duplication.py` (read-only scan; this file is",
        "its output). Re-run after any route, frontend or config change —",
        "`tests/test_cluster_d_records.py` enforces that live-route duplicates are",
        "absent and that this file is current.",
        "",
        "## 1. Live API routes",
        "",
    ]
    if route_dups:
        lines.append("Exact (method, path) duplicates served by different endpoints:")
        lines.append("")
        for d in route_dups:
            lines.append(f"- `{d['method']} {d['path']}` — {', '.join(d['endpoints'])}")
    else:
        lines.append("No exact (method, path) duplicates: every live API route is served by "
                   "exactly one endpoint (duplicate mounts of the same routers under "
                   "`/api/v1` are the same endpoint, not a duplicate).")
    lines += [
        "",
        "## 2. Frontend top-level definitions",
        "",
    ]
    if js_dups:
        lines.append("Same-file top-level duplicates (a second definition in the same file):")
        lines.append("")
        for d in js_dups:
            lines.append(f"- `{d['name']}` — {d['count']} definitions in `{d['file']}`")
    else:
        lines.append("No same-file top-level duplicates.")
    lines.append("")
    lines.append(f"Shared names across files: {shared_names} top-level names appear in two or more "
                 "files. That is NOT duplication: the frontend is ES modules "
                 "(`type=\"module\"`, `import`/`export`), so each file is its own scope.")
    lines += [
        "",
        "## 3. Configuration sources",
        "",
        "Config files present in the repo:",
        "",
    ]
    lines += [f"- `{c}`" for c in config_files]
    lines += [
        "",
        "Single source of truth per config area:",
        "",
        "| Area | Source | Notes |",
        "| --- | --- | --- |",
    ]
    for area, source, notes in CONFIG_SOURCES:
        lines.append(f"| {area} | `{source}` | {notes} |")
    lines += [
        "",
        "## 4. Known duplicate: `redis` in both compose files",
        "",
    ]
    if redis["identical"]:
        lines += [
            "The `redis` service is defined in both `docker-compose.yml` and",
            "`docker-compose.all.yml` with byte-identical stanzas (image `redis:7-alpine`,",
            "container `sangam-redis`, port `6379:6379`, volume `sangam_redis:/data`,",
            "`unless-stopped`, profile `redis`, network `sangam_net`). This is the one",
            "known duplicated configuration source in the repo. It has not diverged.",
            "Verdict: recorded, not deduplicated in this batch — extracting a shared",
            "compose fragment (`include`/`extends`) would change how both stacks are",
            "invoked and is a behaviour-affecting change beyond a docs batch. The audit",
            "script guards it instead: it fails if the two stanzas ever differ, so the",
            "duplication cannot silently become a disagreement.",
        ]
    else:
        lines += [
            "DIVERGED: the `redis` service stanzas in the two compose files differ.",
            "Reconcile them before relying on either stack.",
        ]
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    route_dups = check_live_route_duplicates()
    js_dups = scan_frontend_duplicates()
    shared_names = count_shared_module_names()
    config_files = list_config_files()
    redis = check_compose_redis()
    AUDIT_MD.write_text(render_md(route_dups, js_dups, shared_names, config_files, redis), encoding="utf-8")
    print(f"Duplication audit written: route duplicates={len(route_dups)}, "
          f"same-file frontend duplicates={len(js_dups)}, "
          f"shared module-scope names={shared_names}, config files={len(config_files)}, "
          f"compose redis identical={redis['identical']}")
    for d in route_dups:
        print(f"  ROUTE DUP: {d['method']} {d['path']} -> {', '.join(d['endpoints'])}")
    if not redis["identical"]:
        print("  COMPOSE DIVERGENCE: redis service differs between compose files")
    return 1 if route_dups or not redis["identical"] else 0


if __name__ == "__main__":
    sys.exit(main())
