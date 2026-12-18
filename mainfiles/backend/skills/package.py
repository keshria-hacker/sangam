"""skills/package.py — the Sangam package format (P3-21, pi package model).

pi ships extensions, skills, prompt templates, and themes as Pi
packages (name + version + contents) shared via npm/git. Sangam
already had the skill half of that — skill packs (``packs.py``:
pack.yaml manifest + ``skills/`` + enable/disable + ``packs-lock.json``,
P3-7) and the generated ``skills/index.json``. What was missing was
the rest of the bundle: prompt templates and themes as members of the
same package, and a manifest a package can be validated, installed,
and shared by.

A Sangam package is a directory:

    package.yaml            manifest: name, version, description, source
    skills/<skill>/SKILL.md one directory per skill (same layout as packs)
    templates/<name>.md     prompt templates (optional; see below)
    themes/<name>.json      theme token overrides (optional; see below)

Existing skill packs ARE packages: ``load_package`` reads a pack
directory (``pack.yaml`` or ``package.yaml``), so the six bundled
packs validate as packages with empty templates/themes today. The
new members are additive — no pack changes shape.

Templates: a package member names an agent task template from
``skills/templates.py::AGENT_TASK_TEMPLATES`` (``templates:`` in the
manifest) and/or ships ``templates/<name>.md`` prompt-template files
(a name + a ``{{param}}`` body). Manifest-named templates must exist
in ``AGENT_TASK_TEMPLATES``; shipped ``.md`` files must be non-empty
and are the package's own templates. Themes: ``themes/<name>.json``
must be a JSON object of token overrides, validated by the existing
``schema_migration.validate_custom_theme_tokens`` (same rule the
Settings theme editor enforces — a package cannot smuggle an unknown
token or a bad colour/length).

``validate_package`` is pure (returns error strings, never raises
for a bad package); ``install_package`` validates first, then copies
the directory into the packs root (a name collision is refused
unless ``overwrite=True``). No code is executed on install — a
package is data (markdown + JSON + YAML) until a skill is invoked
through the existing approval-gated executor.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import yaml

from backend.extensions.manifest import SEMVER_RE
from backend.json_store import atomic_write_text
from backend.skills.packs import PACKS_ROOT

logger = logging.getLogger(__name__)

# Manifest file names: packs use pack.yaml; packages use package.yaml.
# load_package accepts either so the bundled packs validate as-is.
MANIFEST_NAMES = ("package.yaml", "pack.yaml")

# Phase 3 P3-59 (pi package model): a package may ship a SHA-256
# manifest (``manifest.json``: {"version": 1, "files": {relpath:
# sha256}}, same per-file hash as audit.py's ``file_hash``) and an
# install is recorded in the packages lock (``packages-lock.json``,
# next to the P3-57 ``skills-lock.json`` — NOT ``packs-lock.json``,
# whose values are plain version strings for bundled packs).
MANIFEST_FILE_NAME = "manifest.json"
PACKAGES_LOCK_FILE_NAME = "packages-lock.json"

# A package name is a directory name too: lowercase letters, digits,
# dashes, dots — no path separators, no leading dot.
PACKAGE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")

# Prompt-template files shipped inside a package.
_TEMPLATE_SUFFIX = ".md"


@dataclass
class SangamPackage:
    """One validated package manifest (name + version + members)."""

    name: str
    version: str = "1.0.0"
    description: str = ""
    source: str = ""
    skills: list[str] = field(default_factory=list)
    templates: list[str] = field(default_factory=list)
    themes: list[str] = field(default_factory=list)
    # Shipped prompt-template files (templates/<name>.md), if any.
    template_files: list[str] = field(default_factory=list)

    @property
    def root(self) -> Path:
        return PACKS_ROOT / self.name

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "source": self.source,
            "skills": list(self.skills),
            "templates": list(self.templates),
            "themes": list(self.themes),
            "template_files": list(self.template_files),
        }


def _read_manifest(pack_dir: Path) -> tuple[dict, Path | None]:
    """The manifest dict + the file it came from (None when absent)."""
    for name in MANIFEST_NAMES:
        manifest = pack_dir / name
        if manifest.exists():
            try:
                from backend.yaml_safety import (
                    read_text_capped, safe_load_bounded)

                data = safe_load_bounded(read_text_capped(manifest)) or {}
            except (yaml.YAMLError, ValueError) as exc:
                # FIX14-BACKEND: non-UTF-8 / oversized / alias-bomb
                # manifests are a plain bad-manifest refusal, not a
                # UnicodeDecodeError crash.
                raise ValueError(f"bad {name}: {exc}") from exc
            if not isinstance(data, dict):
                raise ValueError(f"{name} must be a YAML mapping")
            return data, manifest
    return {}, None


def _template_names(pack_dir: Path) -> list[str]:
    templates_dir = pack_dir / "templates"
    if not templates_dir.exists():
        return []
    return sorted(
        p.name[: -len(_TEMPLATE_SUFFIX)]
        for p in templates_dir.iterdir()
        if p.is_file() and p.name.endswith(_TEMPLATE_SUFFIX)
    )


def _theme_names(pack_dir: Path) -> list[str]:
    themes_dir = pack_dir / "themes"
    if not themes_dir.exists():
        return []
    return sorted(
        p.stem for p in themes_dir.iterdir()
        if p.is_file() and p.suffix == ".json"
    )


def _validate_theme_file(path: Path) -> str | None:
    """One theme file's error, or None when valid."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return f"theme {path.name}: unreadable ({exc})"
    # Lazy import: schema_migration is imported only when a theme is
    # actually validated, keeping this module light.
    from backend.schema_migration import validate_custom_theme_tokens  # noqa: PLC0415

    if not validate_custom_theme_tokens(text):
        return (f"theme {path.name}: invalid token overrides "
                "(unknown token or bad colour/length value)")
    return None


def _validate_manifest(data: dict, directory: Path) -> list[str]:
    """Manifest identity errors: name shape + directory match, version."""
    errors: list[str] = []
    name = str(data.get("name", directory.name))
    if not PACKAGE_NAME_RE.match(name):
        errors.append(f"invalid package name: {name!r}")
    if name != directory.name:
        errors.append(
            f"manifest name {name!r} does not match directory "
            f"{directory.name!r}")
    version = str(data.get("version", "1.0.0"))
    if not SEMVER_RE.match(version):
        errors.append(
            f"invalid version {version!r} (must be MAJOR.MINOR.PATCH)")
    return errors


def _validate_skills(data: dict, directory: Path) -> list[str]:
    """Every listed skill must exist under ``skills/`` with a SKILL.md."""
    errors: list[str] = []
    skills_dir = directory / "skills"
    for skill in (data.get("skills") or []):
        skill_name = str(skill)
        if not (skills_dir / skill_name / "SKILL.md").exists():
            errors.append(
                f"skill {skill_name!r} listed but "
                f"skills/{skill_name}/SKILL.md is missing")
    return errors


def _validate_templates(data: dict, directory: Path) -> list[str]:
    """Manifest templates must be known agent task templates; shipped
    template files must be non-empty."""
    errors: list[str] = []
    # Lazy import: the template table is imported only for validation,
    # keeping this module importable without the registry.
    from backend.skills.templates import AGENT_TASK_TEMPLATES  # noqa: PLC0415

    for template in (data.get("templates") or []):
        if str(template) not in AGENT_TASK_TEMPLATES:
            errors.append(
                f"template {str(template)!r} is not a known agent task "
                f"template (known: "
                f"{', '.join(sorted(AGENT_TASK_TEMPLATES))})")
    for template_file in _template_names(directory):
        text = (directory / "templates" / f"{template_file}.md").read_text(
            encoding="utf-8")
        if not text.strip():
            errors.append(f"template file templates/{template_file}.md is empty")
    return errors


def _validate_themes(data: dict, directory: Path) -> list[str]:
    """Every theme file must pass the token validator; every listed
    theme must exist on disk."""
    errors: list[str] = []
    for theme in _theme_names(directory):
        error = _validate_theme_file(directory / "themes" / f"{theme}.json")
        if error is not None:
            errors.append(error)
    for theme in (data.get("themes") or []):
        if str(theme) not in _theme_names(directory):
            errors.append(
                f"theme {str(theme)!r} listed but themes/{theme}.json "
                "is missing")
    return errors


def validate_package(pack_dir: Path | str) -> list[str]:
    """Validate a package directory. Returns error strings (empty =
    valid). Never raises for a bad package — a bad directory is data,
    not an exception.

    Checks: a manifest exists; name is a safe directory name and
    matches the directory; version is strict MAJOR.MINOR.PATCH;
    every listed skill exists under ``skills/`` with a SKILL.md;
    every listed template exists in ``AGENT_TASK_TEMPLATES``;
    every shipped template file is non-empty; every theme file
    exists as JSON and passes the token validator.
    """
    directory = Path(pack_dir)
    if not directory.is_dir():
        return [f"not a directory: {directory}"]
    try:
        data, manifest_path = _read_manifest(directory)
    except ValueError as exc:
        return [str(exc)]
    if manifest_path is None:
        return [f"no package.yaml or pack.yaml in {directory}"]
    return (_validate_manifest(data, directory)
            + _validate_skills(data, directory)
            + _validate_templates(data, directory)
            + _validate_themes(data, directory))


def load_package(pack_dir: Path | str) -> SangamPackage:
    """Load a package directory (raises ValueError with the validation
    errors when it is not a valid package)."""
    directory = Path(pack_dir)
    errors = validate_package(directory)
    if errors:
        raise ValueError(
            f"invalid package {directory.name}: " + "; ".join(errors))
    data, _ = _read_manifest(directory)
    # Manifest lists win; when a list is absent, the on-disk scan is
    # the member list (the packs.py rule for skills, applied to
    # themes too). Manifest ``templates:`` are references to the
    # built-in agent task templates, while shipped ``templates/*.md``
    # files are the package's own — two namespaces, no fallback
    # between them.
    skills = [str(s) for s in (data.get("skills") or [])]
    if not skills:
        skills_dir = directory / "skills"
        if skills_dir.exists():
            skills = sorted(
                p.name for p in skills_dir.iterdir()
                if p.is_dir() and (p / "SKILL.md").exists())
    themes = [str(t) for t in (data.get("themes") or [])]
    if not themes:
        themes = _theme_names(directory)
    return SangamPackage(
        name=str(data.get("name", directory.name)),
        version=str(data.get("version", "1.0.0")),
        description=str(data.get("description", "")),
        source=str(data.get("source", "")),
        skills=skills,
        templates=[str(t) for t in (data.get("templates") or [])],
        themes=themes,
        template_files=_template_names(directory),
    )


def list_packages(packs_root: Path | None = None) -> list[SangamPackage]:
    """All valid packages under the packs root (invalid directories
    are skipped with a log line, never fatal — a broken package must
    not hide the good ones)."""
    root = Path(packs_root) if packs_root is not None else PACKS_ROOT
    packages: list[SangamPackage] = []
    if not root.exists():
        return packages
    for pack_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        try:
            packages.append(load_package(pack_dir))
        except ValueError as exc:
            logger.warning("skipping invalid package %s: %s", pack_dir.name, exc)
    return packages


def install_package(src: Path | str, packs_root: Path | None = None,
                    *, overwrite: bool = False,
                    config_root: Path | None = None) -> SangamPackage:
    """Install a package directory into the packs root.

    Validates first (a bad package is never copied), then verifies
    the shipped ``manifest.json`` when one is present (P3-59: a
    hash mismatch is REFUSED, never silently installed — the P3-57
    rule, applied to install instead of only to enable), refuses a
    name collision unless ``overwrite=True``, then copies the
    directory (``package.yaml``/``pack.yaml`` + ``skills/`` +
    ``templates/`` + ``themes/``) and records the install in the
    packages lock (name → version + bundle hash + per-file hashes +
    source + timestamp). Returns the installed manifest. Install is
    data only — no code runs.
    """
    source = Path(src)
    pkg = load_package(source)  # raises ValueError when invalid
    errors = verify_package_manifest(source)
    if errors:
        raise ValueError(
            f"package {pkg.name!r} failed hash verification: "
            + "; ".join(errors))
    root = Path(packs_root) if packs_root is not None else PACKS_ROOT
    dest = root / pkg.name
    if dest.exists() and not overwrite:
        raise ValueError(
            f"package {pkg.name!r} is already installed "
            "(pass overwrite=True to replace it)")
    if dest.exists():
        shutil.rmtree(dest)
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, dest)
    _record_package_lock(
        pkg, package_bundle_hash(dest), compute_package_hashes(dest),
        source=str(source), config_root=config_root)
    return pkg


def install_package_archive(archive: Path | str,
                            packs_root: Path | None = None,
                            *, overwrite: bool = False,
                            config_root: Path | None = None) -> SangamPackage:
    """Install a package from a .zip archive (P3-59: pi packages
    travel via npm/git; a zip is Sangam's shareable form).

    The archive must contain exactly one top-level directory, which
    is the package; members with absolute paths or ``..`` segments
    are refused (zip-slip guard) and the temp extraction is always
    removed. Validation + hash verification + lock recording are
    the same as :func:`install_package` (which does the work once
    extracted).
    """
    import tempfile  # noqa: PLC0415 — local: only the archive path needs it
    import zipfile  # noqa: PLC0415 — local: same reason

    path = Path(archive)
    if path.suffix.lower() != ".zip":
        raise ValueError(
            f"package archive must be a .zip file: {path.name}")
    if not path.is_file():
        raise ValueError(f"no such archive: {path}")
    with tempfile.TemporaryDirectory(prefix="sangam-package-") as tmp:
        tmp_path = Path(tmp)
        with zipfile.ZipFile(path) as zf:
            members = zf.infolist()
            # P13-STRESS: refuse import bombs from the central
            # directory, before any extraction fills the disk.
            if len(members) > 5000:
                raise ValueError(
                    f"package archive has too many files "
                    f"({len(members)}; at most 5000)")
            total_uncompressed = sum(m.file_size for m in members)
            if total_uncompressed > 128 * 1024 * 1024:
                raise ValueError(
                    "package archive expands to more than 128 MB; "
                    "refusing to extract it")
            for member in members:
                name = member.filename
                if not name or name.startswith("/") \
                        or "\\" in name \
                        or ".." in Path(name).parts:
                    raise ValueError(
                        f"unsafe archive member: {name!r}")
            # FIX13-SEC: extract by streaming with an actual-byte
            # cap. extractall trusted the declared sizes above — a
            # lying header could fill the disk before any CRC check.
            # Symlink members are written as plain files (never
            # created as links), and every target is re-checked
            # inside the temp dir after resolution.
            extracted = 0
            for member in members:
                target = (tmp_path / member.filename).resolve()
                if target != tmp_path.resolve() \
                        and tmp_path.resolve() not in target.parents:
                    raise ValueError(
                        f"unsafe archive member: {member.filename!r}")
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with zf.open(member) as source, \
                            target.open("wb") as sink:
                        while True:
                            chunk = source.read(256 * 1024)
                            if not chunk:
                                break
                            extracted += len(chunk)
                            if extracted > 128 * 1024 * 1024:
                                raise ValueError(
                                    "package archive expands to more "
                                    "than 128 MB; refusing to extract it")
                            sink.write(chunk)
                except (zipfile.BadZipFile, RuntimeError) as exc:
                    raise ValueError(
                        f"package archive member {member.filename!r} "
                        f"is unreadable: {exc}") from exc
        entries = list(tmp_path.iterdir())
        if len(entries) != 1 or not entries[0].is_dir():
            raise ValueError(
                "archive must contain exactly one top-level directory "
                f"(the package), found {len(entries)} entries")
        return install_package(
            entries[0], packs_root=packs_root, overwrite=overwrite,
            config_root=config_root)


def uninstall_package(name: str, packs_root: Path | None = None,
                      *, config_root: Path | None = None) -> bool:
    """Uninstall a package installed via :func:`install_package`.

    Only names present in the packages lock can be uninstalled —
    the shipped packs are repo content and are never uninstallable
    (they are not in the lock, so they are refused here). Removes
    the directory + lock entry + enabled state and reloads the
    skill registry. A lock entry whose directory is already gone
    is cleaned up (lock entry dropped, True) instead of erroring.
    Raises ValueError when the name was never installed. Returns
    True on success.
    """
    lock = read_packages_lock(config_root)
    if name not in lock:
        raise ValueError(
            f"package {name!r} is not installed "
            "(not in the packages lock; shipped packs cannot be "
            "uninstalled)")
    root = Path(packs_root) if packs_root is not None else PACKS_ROOT
    dest = root / name
    if dest.exists():
        # Drop the enabled state first (same-package private
        # helpers as packs.enable/disable use).
        try:
            from . import packs as _packs  # noqa: PLC0415 — lazy: packs imports are deferred at call sites in this module

            enabled = _packs._read_enabled()
            if name in enabled:
                enabled.discard(name)
                _packs._write_enabled(enabled)
        except Exception as exc:  # noqa: BLE001 — state cleanup never blocks uninstall
            logger.warning("pack state cleanup failed for %s: %s", name, exc)
        shutil.rmtree(dest)
    del lock[name]
    _write_packages_lock(lock, config_root)
    try:
        from .registry import reload_registry  # noqa: PLC0415 — lazy: same reason as above

        reload_registry()
    except Exception as exc:  # noqa: BLE001 — reload never blocks uninstall
        logger.warning("skill registry reload failed: %s", exc)
    return True


# ------------------------------------------------------- hash verification
def compute_package_hashes(pack_dir: Path | str) -> dict[str, str]:
    """Per-file SHA-256 over a package directory (``manifest.json``
    excluded — a manifest cannot hash itself). Same per-file hash
    as audit.py's ``file_hash``."""
    # Lazy import: verify imports the packs module; keep it out of
    # the module top level (same pattern as the other lazy imports).
    from .verify import file_hash, skill_files  # noqa: PLC0415

    directory = Path(pack_dir)
    out: dict[str, str] = {}
    for path in skill_files(directory):
        rel = path.relative_to(directory).as_posix()
        if rel == MANIFEST_FILE_NAME:
            continue
        out[rel] = file_hash(path)
    return out


def package_bundle_hash(pack_dir: Path | str) -> str:
    """The bundle hash for a package directory (same definition as
    audit.py's per-skill bundle hash: SHA-256 over sorted
    relpath + content pairs)."""
    from .verify import compute_skill_hash  # noqa: PLC0415 — lazy: same reason as above

    return compute_skill_hash(Path(pack_dir))


def verify_package_manifest(pack_dir: Path | str) -> list[str]:
    """Verify a package directory against its shipped ``manifest.json``.

    The manifest is ``{"version": 1, "files": {relpath: sha256}}``.
    Returns error strings (empty = valid, or no manifest shipped —
    with no manifest there is nothing to verify against, and the
    install records the computed hashes in the packages lock
    instead; the P3-57 no-manifest pass-through rule). A missing
    file, a mismatched hash, or a file on disk that the manifest
    does not list is an error — the manifest must describe the
    whole package.
    """
    directory = Path(pack_dir)
    manifest_path = directory / MANIFEST_FILE_NAME
    if not manifest_path.exists():
        return []
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"manifest.json unreadable: {exc}"]
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        return ["manifest.json must be a mapping with a 'files' mapping"]
    recorded = {str(k): str(v) for k, v in data["files"].items()}
    actual = compute_package_hashes(directory)
    errors: list[str] = []
    for rel, digest in sorted(recorded.items()):
        if rel not in actual:
            errors.append(f"manifest file missing: {rel}")
        elif actual[rel] != digest:
            errors.append(f"manifest hash mismatch: {rel}")
    for rel in sorted(actual):
        if rel not in recorded:
            errors.append(f"file not in manifest: {rel}")
    return errors


# ------------------------------------------------------------ packages lock
def _packages_lock_file(config_root: Path | None = None) -> Path:
    """The packages-lock path (``config_root`` overrides the global
    skills config dir — tests redirect it; production uses the
    global dir, read at call time so tests can redirect it, the
    audit.py pattern)."""
    if config_root is not None:
        return Path(config_root) / PACKAGES_LOCK_FILE_NAME
    from .packs import SKILLS_CONFIG_ROOT  # noqa: PLC0415 — read at call time, see above

    return SKILLS_CONFIG_ROOT / PACKAGES_LOCK_FILE_NAME


def read_packages_lock(config_root: Path | None = None) -> dict:
    """Installed-package lock: name -> {version, bundle_hash, files,
    source, installed_at} ({} when none recorded)."""
    try:
        data = json.loads(
            _packages_lock_file(config_root).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_packages_lock(data: dict,
                         config_root: Path | None = None) -> None:
    path = _packages_lock_file(config_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(data, indent=2, sort_keys=True))


def _record_package_lock(pkg: SangamPackage, bundle_hash: str,
                         files: dict[str, str], *,
                         source: str,
                         config_root: Path | None = None) -> None:
    """Record an install in the packages lock (name → version +
    bundle hash + per-file hashes + source + timestamp)."""
    data = read_packages_lock(config_root)
    data[pkg.name] = {
        "version": pkg.version,
        "bundle_hash": bundle_hash,
        "files": files,
        "source": source,
        "installed_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    _write_packages_lock(data, config_root)

