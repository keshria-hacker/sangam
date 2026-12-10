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
from pathlib import Path

import yaml

from backend.extensions.manifest import SEMVER_RE
from backend.skills.packs import PACKS_ROOT

logger = logging.getLogger(__name__)

# Manifest file names: packs use pack.yaml; packages use package.yaml.
# load_package accepts either so the bundled packs validate as-is.
MANIFEST_NAMES = ("package.yaml", "pack.yaml")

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
                data = yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError as exc:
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


def export_package_manifest(pkg: SangamPackage) -> dict:
    """The shareable manifest for a package (pi's package layout:
    name + version + skills + templates + themes)."""
    return pkg.to_dict()


def install_package(src: Path | str, packs_root: Path | None = None,
                    *, overwrite: bool = False) -> SangamPackage:
    """Install a package directory into the packs root.

    Validates first (a bad package is never copied), refuses a name
    collision unless ``overwrite=True``, then copies the directory
    (``package.yaml``/``pack.yaml`` + ``skills/`` + ``templates/`` +
    ``themes/``). Returns the installed manifest. Install is data
    only — no code runs.
    """
    source = Path(src)
    pkg = load_package(source)  # raises ValueError when invalid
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
    return pkg


def package_manifest_json(pkg: SangamPackage) -> str:
    """The manifest as canonical JSON (for sharing / the index)."""
    return json.dumps(pkg.to_dict(), indent=2, sort_keys=True) + "\n"
