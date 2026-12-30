"""
skills/verify.py — Batch 5: hash-verified skill installs, skills-lock.json,
per-skill checks, and pack pinning.

Install model (v1, local only — no network fetch):
  * Installing a skill copies a local source directory (a single skill dir
    or a pack dir's skill subdir) into the user skills root
    (``mainfiles/config/skills/<name>``) and records a SHA-256 hash over
    every file in the skill directory in ``skills-lock.json``
    (``{name: {version, hash, source, files}}``).
  * ``verify_lock()`` recomputes each locked hash and reports OK /
    MISMATCH / MISSING. A MISMATCH blocks script execution (403) until
    the skill is re-installed.
  * ``dry_run_install()`` lists the files + hashes that WOULD be
    installed without writing anything.

Checks (``run_skill_checks``) are static only except the optional eval:
  * frontmatter: name <= 64 chars, description <= 1024 chars, both present
  * SKILL.md markdown links must resolve to files inside the skill dir
  * scripts parse: ``python -m py_compile`` for .py, ``bash -n`` for .sh
    (no execution)
  * deterministic eval: if ``evals/*.json`` exists, each case runs its
    declared script (same interpreter allowlist as script execution)
    and its stdout must contain ``expected``; no evals/ dir -> "skipped".

Dialect note (batch 11, D-STAB11-4 — agentskills.io spec audit):
  the spec's ``name`` (slug matching the parent dir) lives in Sangam's
  ``id``; ``name`` holds the human display title. The ``spec-identifier``
  check enforces it: a present ``id`` must match the spec name rule
  (``^[a-z0-9]+(-[a-z0-9]+)*$``, 1-64 chars) and the parent dir name;
  an absent ``id`` is tolerated (the registry falls back to a slugified
  name, registry.py:415).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

from backend.json_store import atomic_write_text
from backend.python_child import module_argv, script_argv, no_window_kwargs

from .checklist import MIN_CHECKLIST_ITEMS, parse_validation_checklist
from .packs import PACKS_LOCK_FILE, PACKS_ROOT, SKILLS_CONFIG_ROOT

LOCK_FILE = Path(os.environ.get("SANGAM_SKILLS_LOCK_PATH") or SKILLS_CONFIG_ROOT / "skills-lock.json")  # frozen desktop: SangamData
USER_SKILLS_ROOT = SKILLS_CONFIG_ROOT

MAX_NAME_LEN = 64
MAX_DESC_LEN = 1024
_SPEC_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")  # agentskills.io spec name rule
_EVAL_TIMEOUT_S = 15

# ---------------------------------------------------------------------------
# Deep-read Wave 2: skill authoring contract (anthropics format +
# mattpocock invocation contract, enforced in code, not prose).
# ---------------------------------------------------------------------------
# Closed frontmatter: only these keys may appear in SKILL.md frontmatter.
# Unknown keys fail the "frontmatter-keys" check (registry tolerance for
# unknown keys stays — tolerance at load, strictness at authoring).
ALLOWED_FRONTMATTER_KEYS = {
    "id", "name", "description", "category", "invocation",
    "model_invocation", "disable_model_invocation",
    "parameters", "tags", "triggers", "dependencies",
    "source_repo", "version", "license", "compatibility", "argument-hint",
    # Batch 10: science pack frontmatter contract + the bootstrap command
    # bootstrap. ``allowed_tools`` must be a list of tool names;
    # ``bootstrap_command`` must be a single shell-free command.
    "allowed_tools", "bootstrap_command", "last_reviewed",
    # P3-71: executable preconditions (skills/assertions.py).
    "assertions",
}
# Anthropic guidance: SKILL.md under 500 lines; deeper material goes to
# references/ and is lazy-loaded, never pasted into the body.
MAX_SKILL_MD_LINES = 500
# AST-banned calls in skill scripts: code execution / unsafe
# deserialization primitives that must never ship in a skill script.
_BANNED_BUILTINS = {"eval", "exec"}
_BANNED_ATTRS = {("os", "system"), ("os", "popen"),
                 ("pickle", "load"), ("pickle", "loads"),
                 ("marshal", "loads")}


# ------------------------------------------------------------------ lookup
def _frontmatter_id_name(skill_md: Path) -> tuple[str | None, str | None]:
    try:
        text = skill_md.read_text(encoding="utf-8")
    except OSError:
        return None, None
    if not text.startswith("---"):
        return None, None
    try:
        _, fm, _ = text.split("---", 2)
        from ..yaml_safety import safe_load_bounded

        data = safe_load_bounded(fm) or {}
    except (ValueError, yaml.YAMLError):
        return None, None
    if not isinstance(data, dict):
        return None, None
    return data.get("id"), data.get("name")


def find_skill_dir(name: str) -> Path | None:
    """Resolve a skill name/id to its directory.

    Search order: user skills root, then every pack's skills/ dir.
    Matches directory name first, then SKILL.md frontmatter id/name.
    """
    wanted = (name or "").strip()
    if not wanted:
        return None
    candidates: list[Path] = []
    if USER_SKILLS_ROOT.exists():
        candidates.extend(p for p in USER_SKILLS_ROOT.iterdir() if p.is_dir())
    if PACKS_ROOT.exists():
        for pack_dir in PACKS_ROOT.iterdir():
            skills_root = pack_dir / "skills"
            if skills_root.exists():
                candidates.extend(p for p in skills_root.iterdir() if p.is_dir())
    for cand in candidates:
        if cand.name == wanted:
            return cand
    for cand in candidates:
        md = cand / "SKILL.md"
        if md.exists():
            sid, sname = _frontmatter_id_name(md)
            if wanted in (sid, sname):
                return cand
    return None


# ------------------------------------------------------------------ hashing
def skill_files(skill_dir: Path) -> list[Path]:
    out = []
    for p in sorted(skill_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(skill_dir)
        # .skill-history is Sangam-managed save history (P3-71), not
        # bundle content: recording a save must not change the hash.
        if ("__pycache__" in rel.parts or ".git" in rel.parts
                or ".skill-history" in rel.parts):
            continue
        out.append(p)
    return out


def compute_skill_hash(skill_dir: Path) -> str:
    h = hashlib.sha256()
    for p in skill_files(skill_dir):
        rel = p.relative_to(skill_dir).as_posix()
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        # FIX35-D: streamed in chunks — a large bundled asset was
        # held whole in memory to hash it. Digest identical.
        with p.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                h.update(chunk)
        h.update(b"\0")
    return h.hexdigest()


def file_hash(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


# ------------------------------------------------------------------ lockfile
def read_lock() -> dict:
    try:
        data = json.loads(LOCK_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_lock(data: dict) -> None:
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(LOCK_FILE, json.dumps(data, indent=2, sort_keys=True))


def read_packs_lock() -> dict:
    try:
        data = json.loads(PACKS_LOCK_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_packs_lock(data: dict) -> None:
    PACKS_LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(PACKS_LOCK_FILE, json.dumps(data, indent=2, sort_keys=True))


def pin_pack(pack: str, version: str | None) -> dict:
    """Record (or clear, with version=None) a pack pin in packs-lock.json."""
    data = read_packs_lock()
    if version is None:
        data.pop(pack, None)
    else:
        data[pack] = version
    _write_packs_lock(data)
    return data


def lock_status(skill_dir: Path, name: str) -> str:
    """verified | mismatch | unlocked — for one installed skill dir."""
    lock = read_lock()
    entry = lock.get(name)
    if not entry:
        return "unlocked"
    if not skill_dir.exists():
        return "missing"
    return "verified" if compute_skill_hash(skill_dir) == entry.get("hash") else "mismatch"


def verify_lock() -> list[dict]:
    """Recompute every locked hash; one row per locked skill."""
    lock = read_lock()
    rows = []
    for name in sorted(lock):
        entry = lock[name] or {}
        skill_dir = find_skill_dir(name)
        if skill_dir is None:
            rows.append({"name": name, "status": "missing",
                         "stored_hash": entry.get("hash")})
            continue
        current = compute_skill_hash(skill_dir)
        rows.append({
            "name": name,
            "status": "ok" if current == entry.get("hash") else "mismatch",
            "stored_hash": entry.get("hash"),
            "current_hash": current,
            "source": entry.get("source"),
        })
    return rows


def assert_hash_ok(name: str) -> tuple[bool, str]:
    """True unless the skill is locked AND its hash mismatches (blocks runs)."""
    skill_dir = find_skill_dir(name)
    if skill_dir is None:
        return False, "Skill not found"
    status = lock_status(skill_dir, name)
    if status == "mismatch":
        return False, ("Skill files changed since install (hash mismatch). "
                       "Re-install the skill before running its scripts.")
    return True, ""


# ------------------------------------------------------------------ install
def validate_skill_id(name: Any) -> str:
    """SB-07 id/destination validation.

    The install destination is ``USER_SKILLS_ROOT / name`` and an
    existing destination is replaced — so ``name`` (which comes
    from untrusted SKILL.md frontmatter) must be a plain spec slug.
    Anything with a separator, dot-segment or other shape is
    refused before any path is built from it.
    """
    if not isinstance(name, str) or len(name) > MAX_NAME_LEN \
            or not _SPEC_NAME_RE.match(name):
        raise ValueError(
            f"Skill id {name!r} is not a valid skill name "
            "(lowercase letters, numbers and single hyphens, "
            f"max {MAX_NAME_LEN} chars); refusing to install.")
    return name


def _reject_symlinks(source: Path) -> None:
    """SB-07 no traversal by symlink: a skill bundle containing a
    symlink could copy files from outside the bundle into the
    installed skill (or point a script outside it). Refuse any
    symlink in the source tree."""
    for p in source.rglob("*"):
        if p.is_symlink():
            raise ValueError(
                f"Skill bundle contains a symlink "
                f"({p.relative_to(source).as_posix()}); refusing to "
                "install — bundles must contain real files only.")


def dry_run_install(source: Path) -> dict:
    """Files + hashes that WOULD be installed, without writing anything."""
    source = Path(source)
    if not source.is_dir() or source.is_symlink():
        raise ValueError(f"Install source not found: {source}")
    md = source / "SKILL.md"
    if not md.exists() or md.is_symlink():
        raise ValueError(f"Install source has no SKILL.md: {source}")
    _reject_symlinks(source)
    sid, sname = _frontmatter_id_name(md)
    name = validate_skill_id(sid or _slug(sname) or source.name)
    files = [
        {"path": p.relative_to(source).as_posix(),
         "sha256": file_hash(p), "size": p.stat().st_size}
        for p in skill_files(source)
    ]
    # P3-73: the plan shows replacement + backup before applying.
    will_replace = (USER_SKILLS_ROOT / name).is_dir()
    return {"name": name, "destination": f"config/skills/{name}",
            "files": files, "file_count": len(files),
            "will_replace": will_replace,
            "backup_destination": (
                f"config/skill-backups/{name}-<timestamp>"
                if will_replace else None)}


def _slug(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _installed_skill_dirs() -> list[Path]:
    """User-installed skill dirs + bundled pack skill dirs, by name."""
    dirs: list[Path] = []
    if USER_SKILLS_ROOT.exists():
        dirs.extend(p for p in USER_SKILLS_ROOT.iterdir() if p.is_dir())
    if PACKS_ROOT.exists():
        for pack_dir in PACKS_ROOT.iterdir():
            skills_root = pack_dir / "skills"
            if skills_root.exists():
                dirs.extend(p for p in skills_root.iterdir() if p.is_dir())
    return dirs


def is_user_skill_dir(skill_dir: Path) -> bool:
    """True when the dir is a user-installed skill (not a bundled pack skill)."""
    try:
        root = USER_SKILLS_ROOT.resolve()
        return root in Path(skill_dir).resolve().parents
    except (OSError, RuntimeError):
        return False


def _frontmatter_dependencies(skill_dir: Path) -> list[str]:
    """Declared ``dependencies`` of one installed skill dir (frontmatter)."""
    parsed, err = _parse_frontmatter(skill_dir)
    if err or parsed is None:
        return []
    deps = parsed["data"].get("dependencies") or []
    return [str(d) for d in deps if isinstance(d, (str, int))]


def skill_dependents(name: str) -> list[str]:
    """Installed skills (dir names) declaring ``name`` as a dependency."""
    wanted = (name or "").strip()
    out: list[str] = []
    for d in _installed_skill_dirs():
        if d.name == wanted:
            continue
        if wanted in _frontmatter_dependencies(d):
            out.append(d.name)
    return sorted(out)


def remove_skill(name: str) -> dict:
    """Remove a user-installed skill: dir + lock entry. (SG-0101, D-SK-2.)

    Raises ValueError when the skill is not installed, and when it is
    a bundled pack skill (disable its pack instead — bundled files
    are never deleted). Dependency refusal lives in the route (it
    needs the 409 response); this helper removes unconditionally.
    """
    skill_dir = find_skill_dir(name)
    if skill_dir is None:
        raise ValueError(f"Skill not found: {name}")
    if not is_user_skill_dir(skill_dir):
        raise ValueError(
            f"Skill {name!r} is a bundled pack skill; disable its pack instead of removing it")
    lock = read_lock()
    previous_version = (lock.get(name) or {}).get("version")
    shutil.rmtree(skill_dir, ignore_errors=True)
    lock.pop(name, None)
    _write_lock(lock)
    return {"name": name, "removed": True, "previous_version": previous_version}


def install_skill(source: Path, version: str = "1.0.0",
                  expected_files: list[dict] | None = None) -> dict:
    """Copy a local skill dir into the user skills root + lock its hash.

    P3-57: the install is an ingest — the copied skill gets a
    deterministic prompt-injection review recorded in the audit store,
    and the lock entry records the bundle hash + audit verdict
    (source + bundle hash, the autoskills skills-lock model).
    """
    preview = dry_run_install(source)
    # SB-07 exact-set verification: when the owner previewed a
    # manifest, the source must still be exactly that set — no
    # added, removed or changed file rides along unpreviewed.
    if expected_files is not None:
        expected = {f["path"]: f["sha256"] for f in expected_files}
        actual = {f["path"]: f["sha256"] for f in preview["files"]}
        if actual != expected:
            raise ValueError(
                "Skill files changed since preview; preview again "
                "before installing.")
    name = preview["name"]
    dest = USER_SKILLS_ROOT / name
    if dest.resolve().parent != USER_SKILLS_ROOT.resolve():
        raise ValueError("Skill destination escapes the skills root; "
                         "refusing to install.")
    USER_SKILLS_ROOT.mkdir(parents=True, exist_ok=True)
    # P3-71 versioned save: an install over an existing skill is an
    # edit, not a silent overwrite — carry the save history across the
    # replace and record the change (identical reinstall records
    # nothing; see skills/versioning.py).
    from .versioning import HISTORY_DIR_NAME, record_save  # noqa: PLC0415 — lazy: avoids import cycle / keeps module light

    prior_md = dest / "SKILL.md"
    prior_text = (prior_md.read_text(encoding="utf-8")
                  if prior_md.is_file() else None)
    prior_history = dest / HISTORY_DIR_NAME
    saved_history = None
    if prior_history.is_dir():
        saved_history = Path(tempfile.mkdtemp(prefix="sangam-skill-history-"))
        shutil.copytree(prior_history, saved_history / HISTORY_DIR_NAME)
    # P3-73 backup-before-install: the full existing skill dir is
    # copied aside BEFORE it is replaced (sibling of the skills root
    # so backups are never listed as installed skills).
    backup_path = None
    if dest.is_dir():
        from datetime import UTC, datetime  # noqa: PLC0415
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
        backup_root = USER_SKILLS_ROOT.parent / "skill-backups"
        backup_root.mkdir(parents=True, exist_ok=True)
        backup_path = backup_root / f"{name}-{stamp}"
        shutil.copytree(dest, backup_path)
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest, ignore=shutil.ignore_patterns(
        "__pycache__", ".git", HISTORY_DIR_NAME))
    if saved_history is not None:
        shutil.copytree(saved_history / HISTORY_DIR_NAME,
                        dest / HISTORY_DIR_NAME)
        shutil.rmtree(saved_history, ignore_errors=True)
    elif (Path(source) / HISTORY_DIR_NAME).is_dir():
        # First install of a drafted skill: carry the draft's save
        # history across publish instead of dropping it.
        shutil.copytree(Path(source) / HISTORY_DIR_NAME,
                        dest / HISTORY_DIR_NAME)
    new_md = dest / "SKILL.md"
    changelog_entry = None
    if prior_text is not None and new_md.is_file():
        changelog_entry = record_save(
            dest, prior_text, new_md.read_text(encoding="utf-8"),
            note=f"install version {version}")
    bundle_hash = compute_skill_hash(dest)
    # The review must never break an install that already copied: a
    # scan failure records an "unrecorded" verdict, not an exception.
    try:
        from .audit import record_audit  # noqa: PLC0415 — lazy: audit imports verify (circular at top level)

        audit = record_audit(dest)
        audit_summary = {"verdict": audit["verdict"],
                         "reviewed_at": audit["reviewed_at"],
                         "reviewer": audit["reviewer"]}
    except Exception:  # noqa: BLE001 — audit is recorded, not fatal
        audit_summary = {"verdict": "unrecorded", "reviewed_at": None,
                         "reviewer": None}
    lock = read_lock()
    lock[name] = {
        "version": version,
        "hash": bundle_hash,
        "bundle_hash": bundle_hash,
        "source": str(source),
        "files": [f["path"] for f in preview["files"]],
        "audit": audit_summary,
    }
    _write_lock(lock)
    return {"name": name, "version": version, "hash": bundle_hash,
            "bundle_hash": bundle_hash, "audit": audit_summary,
            "files": preview["files"], "file_count": preview["file_count"],
            "changelog_entry": changelog_entry,
            "backup": str(backup_path) if backup_path else None}


# ------------------------------------------------------------------ checks
def _parse_frontmatter(skill_dir: Path) -> tuple[dict | None, str | None]:
    md = skill_dir / "SKILL.md"
    if not md.exists():
        return None, "SKILL.md missing"
    try:
        text = md.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"SKILL.md is unreadable: {exc}"
    if not text.startswith("---"):
        return None, "SKILL.md has no YAML frontmatter"
    try:
        _, fm, body = text.split("---", 2)
        from ..yaml_safety import safe_load_bounded

        data = safe_load_bounded(fm) or {}
    except (ValueError, yaml.YAMLError) as exc:
        return None, f"Frontmatter YAML error: {exc}"
    if not isinstance(data, dict):
        return None, "frontmatter is not a mapping"
    return {"data": data, "body": body, "text": text}, None


def run_skill_checks(skill_dir: Path) -> dict:
    """Static checks + optional deterministic eval for one skill dir."""
    checks: list[dict] = []

    def add(name: str, status: str, detail: str = "") -> None:
        checks.append({"check": name, "status": status, "detail": detail})

    parsed, err = _parse_frontmatter(skill_dir)
    if err:
        add("frontmatter", "failed", err)
        return {"skill": skill_dir.name, "checks": checks,
                "passed": 0, "failed": 1, "skipped": 0}
    data = parsed["data"]
    name = str(data.get("name") or "")
    desc = str(data.get("description") or "")
    if not name:
        add("frontmatter", "failed", "name missing")
    elif len(name) > MAX_NAME_LEN:
        add("frontmatter", "failed", f"name is {len(name)} chars (max {MAX_NAME_LEN})")
    elif not desc:
        add("frontmatter", "failed", "description missing")
    elif len(desc) > MAX_DESC_LEN:
        add("frontmatter", "failed", f"description is {len(desc)} chars (max {MAX_DESC_LEN})")
    else:
        add("frontmatter", "passed")

    # Link resolution: markdown links must resolve inside the skill dir.
    body = parsed["body"]
    broken = []
    for target in re.findall(r"\]\(([^)#\s]+)\)", body):
        if re.match(r"https?://|mailto:|#", target):
            continue
        resolved = (skill_dir / target).resolve()
        root = skill_dir.resolve()
        if root not in resolved.parents and resolved != root:
            broken.append(f"{target} (escapes skill dir)")
        elif not resolved.exists():
            broken.append(target)
    if broken:
        add("links", "failed", "broken links: " + ", ".join(broken))
    else:
        add("links", "passed")

    # Script parse checks (no execution).
    scripts_dir = skill_dir / "scripts"
    script_files = sorted(scripts_dir.rglob("*")) if scripts_dir.exists() else []
    # Compiled bytecode is a build artifact, not a script: py_compile
    # creates scripts/__pycache__/ on the parse check itself, so it must
    # be excluded or every second check run fails spuriously.
    script_files = [p for p in script_files
                    if p.is_file() and "__pycache__" not in p.parts
                    and p.suffix != ".pyc"]
    if not script_files:
        add("scripts-parse", "skipped", "no scripts/ dir")
    else:
        bad = []
        for p in script_files:
            if p.suffix == ".py":
                r = subprocess.run(module_argv("py_compile", [str(p)]),
                                   capture_output=True, timeout=30, **no_window_kwargs())
                if r.returncode != 0:
                    bad.append(p.name)
            elif p.suffix == ".sh":
                r = subprocess.run(["bash", "-n", str(p)], capture_output=True, timeout=30, **no_window_kwargs())
                if r.returncode != 0:
                    bad.append(p.name)
            else:
                bad.append(f"{p.name} (unsupported script type)")
        add("scripts-parse", "failed" if bad else "passed",
            ("unparsable: " + ", ".join(bad)) if bad else "")

    # Deterministic evals: evals/*.json {script, args, expected}.
    evals_dir = skill_dir / "evals"
    if not evals_dir.exists() or not list(evals_dir.glob("*.json")):
        add("eval", "skipped", "no evals/ dir")
    else:
        for case_file in sorted(evals_dir.glob("*.json")):
            try:
                case = json.loads(case_file.read_text(encoding="utf-8"))
                script = (skill_dir / case["script"]).resolve()
                root = skill_dir.resolve()
                if root not in script.parents or not script.is_file():
                    add(f"eval:{case_file.stem}", "failed", "script outside skill dir or missing")
                    continue
                cmd = (script_argv(script, [str(a) for a in case.get("args", [])])
                       if script.suffix == ".py" else
                       ["bash", str(script)] if script.suffix == ".sh" else None)
                if cmd is None:
                    add(f"eval:{case_file.stem}", "failed", "unsupported interpreter")
                    continue
                r = subprocess.run(cmd + ([] if script.suffix == ".py"
                                        else [str(a) for a in case.get("args", [])]),
                                   capture_output=True, text=True, timeout=_EVAL_TIMEOUT_S, **no_window_kwargs())
                expected = str(case.get("expected", ""))
                if expected and expected in (r.stdout or ""):
                    add(f"eval:{case_file.stem}", "passed")
                else:
                    add(f"eval:{case_file.stem}", "failed",
                        f"expected {expected!r} in stdout, got {(r.stdout or '')[:200]!r}")
            except (ValueError, KeyError, subprocess.TimeoutExpired) as exc:
                add(f"eval:{case_file.stem}", "failed", str(exc))

    # -- Deep-read Wave 2 authoring contract checks -------------------
    # Closed frontmatter.
    unknown = sorted(set(data) - ALLOWED_FRONTMATTER_KEYS)
    if unknown:
        add("frontmatter-keys", "failed",
            "unknown frontmatter keys: " + ", ".join(unknown))
    else:
        add("frontmatter-keys", "passed")
    # P3-71: declared assertions must parse in the closed DSL — an
    # unparseable guard fails authoring, and fails closed at run time.
    declared_assertions = data.get("assertions")
    if declared_assertions is None:
        add("assertions", "skipped", "none declared")
    else:
        from .assertions import parse_assertions  # noqa: PLC0415 — lazy: avoids import cycle / keeps module light

        try:
            parsed_assertions = parse_assertions(declared_assertions)
            add("assertions", "passed",
                f"{len(parsed_assertions)} declared")
        except ValueError as exc:
            add("assertions", "failed", str(exc))
    # -- Batch 11: agentskills.io spec identifier (D-STAB11-4) --------
    # Sangam dialect: the spec's `name` (slug matching the parent dir)
    # lives in Sangam's `id`; `name` holds the human display title.
    # A present `id` must satisfy the spec name rule and equal the
    # parent dir name; an absent `id` is tolerated (registry falls back
    # to a slugified name, registry.py:415).
    spec_id = data.get("id")
    if spec_id is None:
        add("spec-identifier", "skipped",
            "no id; registry falls back to slugified name")
    elif not isinstance(spec_id, str):
        add("spec-identifier", "failed", "id must be a string")
    elif spec_id != skill_dir.name:
        add("spec-identifier", "failed",
            f"id {spec_id!r} != directory {skill_dir.name!r}")
    elif not _SPEC_NAME_RE.match(spec_id) or len(spec_id) > MAX_NAME_LEN:
        add("spec-identifier", "failed",
            f"id {spec_id!r} violates the spec name rule "
            "^[a-z0-9]+(-[a-z0-9]+)*$ (1-64 chars)")
    else:
        add("spec-identifier", "passed")
    # compatibility: spec says a 1-500 char string when declared.
    compat = data.get("compatibility")
    if compat is None:
        add("compatibility", "skipped", "not declared")
    elif not isinstance(compat, str) or not 1 <= len(compat) <= 500:
        add("compatibility", "failed",
            "compatibility must be a 1-500 char string")
    else:
        add("compatibility", "passed")
    # metadata: spec says a map of string -> string when declared.
    meta = data.get("metadata")
    if meta is None:
        add("metadata", "skipped", "not declared")
    elif (not isinstance(meta, dict)
            or not all(isinstance(k, str) and isinstance(v, str)
                       for k, v in meta.items())):
        add("metadata", "failed", "metadata must be a map of string to string")
    else:
        add("metadata", "passed")
    # 500-line SKILL.md cap (total file lines, frontmatter included).
    try:
        total_lines = len(parsed["text"].splitlines())
    except (OSError, AttributeError):
        total_lines = 0
    if total_lines > MAX_SKILL_MD_LINES:
        add("skill-md-lines", "failed",
            f"SKILL.md is {total_lines} lines (max {MAX_SKILL_MD_LINES}); "
            "move depth to references/ and lazy-load it")
    else:
        add("skill-md-lines", "passed")
    # Path-existence: bare references/scripts/assets mentions in the
    # body (outside markdown links, which the links check covers) must
    # resolve inside the skill dir.
    missing_paths = []
    for target in re.findall(r"(?:references|scripts|assets)/[^\s)'\"`]+", body):
        target = target.rstrip(".,;:")
        resolved = (skill_dir / target).resolve()
        root = skill_dir.resolve()
        if root not in resolved.parents and resolved != root:
            missing_paths.append(f"{target} (escapes skill dir)")
        elif not resolved.exists():
            missing_paths.append(target)
    if missing_paths:
        add("referenced-paths", "failed",
            "missing paths: " + ", ".join(sorted(set(missing_paths))))
    else:
        add("referenced-paths", "passed")
    # Banned-call AST scan over .py scripts.
    banned = scan_banned_calls(skill_dir)
    if banned:
        add("banned-calls", "failed",
            "; ".join(f"{b['file']}:{b['line']} {b['call']}" for b in banned))
    else:
        add("banned-calls", "passed")
    # Scripts-must-have-tests: every script must be covered by at least
    # one evals/*.json case (script field) or a tests/ file naming it.
    scripts_dir = skill_dir / "scripts"
    script_files = sorted(scripts_dir.rglob("*")) if scripts_dir.exists() else []
    # Compiled bytecode is a build artifact, not a script: py_compile
    # creates scripts/__pycache__/ on the parse check itself, so it must
    # be excluded or every second check run fails spuriously.
    script_files = [p for p in script_files
                    if p.is_file() and "__pycache__" not in p.parts
                    and p.suffix != ".pyc"]
    if not script_files:
        add("scripts-tests", "skipped", "no scripts/ dir")
    else:
        covered: set[str] = set()
        evals_dir = skill_dir / "evals"
        if evals_dir.exists():
            for case_file in evals_dir.glob("*.json"):
                try:
                    case = json.loads(case_file.read_text(encoding="utf-8"))
                    covered.add(Path(str(case.get("script", ""))).name)
                except (OSError, ValueError):
                    continue
        tests_dir = skill_dir / "tests"
        if tests_dir.exists():
            test_text = ""
            for t in tests_dir.rglob("*"):
                if t.is_file():
                    try:
                        test_text += t.read_text(encoding="utf-8", errors="ignore")
                    except OSError:
                        continue
            for p in script_files:
                if p.name in test_text:
                    covered.add(p.name)
        uncovered = [p.name for p in script_files if p.name not in covered]
        if uncovered:
            add("scripts-tests", "failed",
                "scripts without eval/test coverage: " + ", ".join(uncovered))
        else:
            add("scripts-tests", "passed")

    # -- Batch 10 authoring checks -------------------------------------
    # allowed-tools: when declared it must be a list of tool-name strings
    # (a skill declaring tools the runtime cannot offer fails here, not
    # silently at run time — science pack contract).
    allowed = data.get("allowed_tools")
    if allowed is None:
        add("allowed-tools", "skipped", "not declared")
    elif isinstance(allowed, list) and all(isinstance(t, str) and t.strip() for t in allowed):
        add("allowed-tools", "passed")
    else:
        add("allowed-tools", "failed",
            "allowed_tools must be a list of tool-name strings")
    # SG-0102 (D-SK-3): a declared tool the runtime cannot offer fails
    # here, not silently at run time — the executor enforces the same
    # rule per call (see skills/registry.check_runtime_tools).
    if isinstance(allowed, list) and allowed and all(
            isinstance(t, str) and t.strip() for t in allowed):
        from .registry import default_runtime_tools

        missing = [t for t in allowed if t not in default_runtime_tools()]
        if missing:
            add("runtime-tools", "failed",
                "tools not offered by this runtime: " + ", ".join(missing))
        else:
            add("runtime-tools", "passed")
    else:
        add("runtime-tools", "skipped",
            "not declared" if allowed is None else "allowed_tools malformed")
    # bootstrap-command: single shell-free command (bootstrap.py rules).
    bootstrap = data.get("bootstrap_command")
    if bootstrap is None:
        add("bootstrap-command", "skipped", "not declared")
    else:
        from .bootstrap import validate_bootstrap_command
        ok, reason = validate_bootstrap_command(str(bootstrap))
        add("bootstrap-command", "passed" if ok else "failed", "" if ok else reason)
    # Description word budget (anthropics "concise is key"): over ~100
    # words is a warning, not a failure — existing long descriptions
    # keep passing while new authors get the nudge.
    desc_words = len(str(data.get("description") or "").split())
    if desc_words <= 100:
        add("description-words", "passed")
    else:
        add("description-words", "warning",
            f"description is {desc_words} words (aim for <= 100); "
            "move detail into the body or references/")
    # scripts manifest: a scripts.json must list resolvable entries.
    manifest = skill_dir / "scripts.json"
    if manifest.is_file():
        try:
            from .bootstrap import declared_scripts
            entries = declared_scripts(skill_dir)
            missing = [e["name"] for e in entries if not e["exists"]]
            add("scripts-manifest", "failed" if missing else "passed",
                ("missing scripts: " + ", ".join(missing)) if missing else "")
        except ValueError as exc:
            add("scripts-manifest", "failed", str(exc))
    else:
        add("scripts-manifest", "skipped", "no scripts.json")

    # -- Phase 3 P3-22: validation checklist (reference #7) ----------
    # A skill that carries a `## Validation checklist` section must
    # carry a real one: at least MIN_CHECKLIST_ITEMS non-empty unique
    # items, so the agent-loop gate in skills/checklist.py has
    # something to run. Absent is "skipped", not "failed" — most
    # skills have no checklist and the generic validator must not
    # newly fail them; presence on the science-essentials pack is
    # enforced by the P3-22 pack test instead.
    items = parse_validation_checklist(parsed["text"])
    if not items:
        add("validation-checklist", "skipped", "no Validation checklist section")
    else:
        texts = [item["item"] for item in items]
        # P23-PERF: count once — list.count per item was quadratic
        # (20,000 checklist items = 5.2 s CPU). Same duplicate set.
        dupes = sorted(t for t, n in Counter(texts).items() if n > 1)
        if len(items) < MIN_CHECKLIST_ITEMS:
            add("validation-checklist", "failed",
                f"only {len(items)} checklist item(s) "
                f"(min {MIN_CHECKLIST_ITEMS})")
        elif dupes:
            add("validation-checklist", "failed",
                "duplicate checklist items: " + "; ".join(dupes))
        else:
            add("validation-checklist", "passed",
                f"{len(items)} checklist item(s)")

    passed = sum(1 for c in checks if c["status"] == "passed")
    failed = sum(1 for c in checks if c["status"] == "failed")
    skipped = sum(1 for c in checks if c["status"] == "skipped")
    return {"skill": skill_dir.name, "checks": checks,
            "passed": passed, "failed": failed, "skipped": skipped}


def scan_banned_calls(skill_dir: Path) -> list[dict]:
    """AST scan of .py scripts for banned calls.

    Flags eval/exec, os.system/os.popen, pickle/marshal loads, and any
    subprocess call with shell=True. Returns [{file, line, call}].
    Unparsable files are left to the scripts-parse check.
    """
    import ast

    findings: list[dict] = []
    scripts_dir = Path(skill_dir) / "scripts"
    if not scripts_dir.exists():
        return findings
    for path in sorted(scripts_dir.rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                call_name = ""
                if isinstance(func, ast.Name):
                    call_name = func.id
                    if call_name in _BANNED_BUILTINS:
                        findings.append({"file": path.name, "line": node.lineno,
                                         "call": call_name})
                elif isinstance(func, ast.Attribute):
                    base = func.value
                    base_name = base.id if isinstance(base, ast.Name) else ""
                    call_name = f"{base_name}.{func.attr}"
                    if (base_name, func.attr) in _BANNED_ATTRS:
                        findings.append({"file": path.name, "line": node.lineno,
                                         "call": call_name})
                    elif base_name == "subprocess" and any(
                            kw.arg == "shell" and getattr(kw.value, "value", None) is True
                            for kw in node.keywords):
                        findings.append({"file": path.name, "line": node.lineno,
                                         "call": "subprocess shell=True"})
    return findings
