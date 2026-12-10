"""Stabilisation batch 11 (D-STAB11-4, R6): tests for the skill-spec
conformance audit — the ``spec-identifier`` check in ``skills/verify.py``
and the spec's SHOULD that every description carry a "Use when …" clause.

Non-vacuity: on the stashed batch-10 baseline ``run_skill_checks``
reports no ``spec-identifier`` check at all, so the tests asserting
its presence and its pass/fail behaviour fail there.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.skills.packs import PACKS_ROOT  # noqa: E402
from backend.skills.verify import run_skill_checks  # noqa: E402

PACK_SKILLS = sorted(p for p in PACKS_ROOT.rglob("SKILL.md"))


def _check(skill_dir: Path, name: str) -> dict | None:
    result = run_skill_checks(skill_dir)
    for c in result["checks"]:
        if c["check"] == name:
            return c
    return None


def _write_skill(tmp_path: Path, dirname: str, frontmatter: str) -> Path:
    d = tmp_path / dirname
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\n{frontmatter}\n---\n\n# T\n\nBody.\n")
    return d


def test_spec_identifier_reports_present_on_all_pack_skills():
    assert len(PACK_SKILLS) == 37  # coordinator (2026-12-10, P3-57 merge): 34 -> 37 — diagnosing-bugs + glossary (P3-54) + ponytail (P3-56); stale since P3-54, P3-22 precedent
    for skill_md in PACK_SKILLS:
        check = _check(skill_md.parent, "spec-identifier")
        assert check is not None, skill_md
        assert check["status"] == "passed", (skill_md, check)


def test_spec_identifier_fails_when_id_differs_from_dir(tmp_path):
    d = _write_skill(tmp_path, "my-skill",
                     'id: other-slug\nname: My Skill\n'
                     'description: Does a thing. Use when doing it.')
    check = _check(d, "spec-identifier")
    assert check is not None and check["status"] == "failed"
    assert "other-slug" in check["detail"]


def test_spec_identifier_fails_on_invalid_slug_chars(tmp_path):
    d = _write_skill(tmp_path, "bad_skill",
                     'id: bad_skill\nname: Bad Skill\n'
                     'description: Does a thing. Use when doing it.')
    check = _check(d, "spec-identifier")
    assert check is not None and check["status"] == "failed"


def test_spec_identifier_skipped_when_id_absent(tmp_path):
    d = _write_skill(tmp_path, "no-id-skill",
                     'name: No Id Skill\n'
                     'description: Does a thing. Use when doing it.')
    check = _check(d, "spec-identifier")
    assert check is not None and check["status"] == "skipped"


def test_all_pack_descriptions_carry_use_when_clause():
    for skill_md in PACK_SKILLS:
        fm = skill_md.read_text().split("---", 2)[1]
        assert "Use when" in fm, skill_md


def test_compatibility_and_metadata_checks_exist():
    for skill_md in PACK_SKILLS:
        result = run_skill_checks(skill_md.parent)
        names = {c["check"] for c in result["checks"]}
        assert "compatibility" in names, skill_md
        assert "metadata" in names, skill_md


def test_compatibility_length_enforced(tmp_path):
    d = _write_skill(tmp_path, "compat-skill",
                     'id: compat-skill\nname: Compat\n'
                     'description: Does a thing. Use when doing it.\n'
                     'compatibility: "' + ("x" * 501) + '"')
    check = _check(d, "compatibility")
    assert check is not None and check["status"] == "failed"


def test_metadata_must_be_string_to_string(tmp_path):
    d = _write_skill(tmp_path, "meta-skill",
                     'id: meta-skill\nname: Meta\n'
                     'description: Does a thing. Use when doing it.\n'
                     'metadata: {version: 2}')
    check = _check(d, "metadata")
    assert check is not None and check["status"] == "failed"


def _fake_fetcher(files: dict):
    def fetcher(owner, repo, skill, ref):
        return {"commit": "abc123def456",
                "files": {rel: data.encode() for rel, data in files.items()}}
    return fetcher


def test_curated_preview_checks_skill_as_installed(tmp_path, monkeypatch):
    """Batch-11 fix (D-STAB11-4): the importer staged a preview into a
    random mkdtemp dir, so the new spec-identifier check failed every
    well-formed skill (id != temp dir name). The preview must stage into
    a dir named after the skill — as it will be installed — so a
    conformant skill passes and the scan reports the skill name."""
    import backend.skills.verify as verify_mod
    monkeypatch.setattr(verify_mod, "USER_SKILLS_ROOT", tmp_path / "skills")
    monkeypatch.setattr(verify_mod, "LOCK_FILE", tmp_path / "skills-lock.json")
    from backend.skills.importer import preview_curated_import
    files = {"SKILL.md": ("---\nid: imported-skill\nname: Imported\n"
                          "category: misc\ninvocation: both\n"
                          "description: imported for tests\n---\n\n# Hi\n")}
    preview = preview_curated_import("some-owner", "some-repo",
                                     "imported-skill",
                                     fetcher=_fake_fetcher(files))
    assert preview["checks"]["failed"] == 0
    assert preview["scan"]["skill"] == "imported-skill"


def test_curated_preview_fails_mismatched_id(tmp_path, monkeypatch):
    """A previewed skill whose id differs from its (install) dir name
    fails the spec-identifier check — the check is real, not vacuous."""
    import backend.skills.verify as verify_mod
    monkeypatch.setattr(verify_mod, "USER_SKILLS_ROOT", tmp_path / "skills")
    monkeypatch.setattr(verify_mod, "LOCK_FILE", tmp_path / "skills-lock.json")
    from backend.skills.importer import preview_curated_import
    files = {"SKILL.md": ("---\nid: other-slug\nname: Imported\n"
                          "category: misc\ninvocation: both\n"
                          "description: imported for tests\n---\n\n# Hi\n")}
    preview = preview_curated_import("some-owner", "some-repo",
                                     "imported-skill",
                                     fetcher=_fake_fetcher(files))
    failed = [c for c in preview["checks"]["checks"]
              if c["check"] == "spec-identifier"
              and c["status"] == "failed"]
    assert len(failed) == 1
    assert "other-slug" in failed[0]["detail"]
