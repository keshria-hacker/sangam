"""Phase 3 P3-52 (anthropics/skills, ADOPT P0 + TOOLKIT) tests.

Agent Skills spec as Sangam's skill format + the four document-skill
ports, tested for real (the upstream README says test before relying
on them):

* scaffold renders a spec-conforming SKILL.md (frontmatter exactly
  name + description; Examples + Guidelines sections) and the
  conformance check passes it;
* conformance fails an invalid skill (missing name, missing
  description, malformed frontmatter, name != directory, bad slug);
* each document skill generates a real file of its type that parses
  back with the real library (python-docx / openpyxl / python-pptx /
  pypdf) — via docgen AND via the skill's own scripts/generate.py;
* edit_document find-and-replaces in docx/pptx/xlsx (including a
  phrase split across runs) and refuses PDF with a regenerate message;
* the new endpoints (GET /skills/template, POST /skills/scaffold,
  GET /skills/{name}/conformance, POST /skills/documents/edit) work
  over HTTP (TestClient, fresh SQLite DB per test, following the
  Batch 5 precedent).
"""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
import sys
import zipfile
from io import BytesIO
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.skills_v2_routes  # noqa: E402,F401 — registers routes
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.skills import conformance as conf  # noqa: E402
from backend.skills.docgen import edit_document, generate_document  # noqa: E402
from backend.skills.verify import run_skill_checks  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

DOC_PACK = _ROOT / "mainfiles" / "backend" / "skills" / "packs" / "document-creation" / "skills"


def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import importlib

    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p352.db")
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client):
    creds = {"username": "p52_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


# ------------------------------------------------------------- scaffold
def test_template_is_spec_minimal(tmp_path):
    text = conf.template_skill_text()
    assert text.startswith("---\nname: my-skill\n")
    fm = text.split("---", 2)[1]
    import yaml

    assert sorted(yaml.safe_load(fm)) == ["description", "name"]
    assert "## Examples" in text and "## Guidelines" in text


def test_scaffold_renders_conforming_skill(tmp_path):
    result = conf.scaffold_skill(
        "release-notes",
        "Writes release notes from a git range. Use when the user asks for a changelog.",
        tmp_path / "release-notes",
    )
    md = Path(result["path"])
    assert md.exists()
    assert result["conformance"]["conformant"] is True
    assert result["conformance"]["failed"] == 0
    text = md.read_text(encoding="utf-8")
    assert "name: release-notes" in text
    assert "description: Writes release notes" in text
    assert "# Release Notes" in text
    assert "## Examples" in text and "## Guidelines" in text


def test_scaffold_refuses_existing_skill(tmp_path):
    d = tmp_path / "taken"
    d.mkdir()
    (d / "SKILL.md").write_text("---\nname: taken\ndescription: x\n---\n\n# T\n", encoding="utf-8")
    with pytest.raises(ValueError, match="already exists"):
        conf.scaffold_skill("taken", "Another skill.", d)


def test_render_template_rejects_bad_slug_and_description():
    with pytest.raises(ValueError, match="must be lowercase"):
        conf.render_template_skill("Bad_Slug", "Does a thing.")
    with pytest.raises(ValueError, match="description is required"):
        conf.render_template_skill("ok-slug", "   ")
    with pytest.raises(ValueError, match="max 1024"):
        conf.render_template_skill("ok-slug", "x" * 1025)


# ----------------------------------------------------------- conformance
def _write_skill(tmp_path, dirname, text):
    d = tmp_path / dirname
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(text, encoding="utf-8")
    return d


def _spec_skill(name="my-skill", desc="Does a thing. Use when doing it."):
    return (
        f"---\nname: {name}\ndescription: {desc}\n---\n\n"
        "# My Skill\n\nInstructions here.\n\n## Examples\n\n- one\n\n"
        "## Guidelines\n\n- one\n"
    )


def test_conformance_passes_valid_skill(tmp_path):
    d = _write_skill(tmp_path, "my-skill", _spec_skill())
    out = conf.check_agent_skills_conformance(d)
    assert out["conformant"] is True
    assert out["failed"] == 0
    names = {c["check"] for c in out["checks"]}
    assert {"spec-name", "spec-description", "spec-body", "spec-sections", "spec-lines"} <= names


def test_conformance_fails_missing_name(tmp_path):
    d = _write_skill(
        tmp_path,
        "no-name",
        "---\ndescription: Does a thing.\n---\n\n# T\n\nBody.\n\n"
        "## Examples\n\n- one\n\n## Guidelines\n\n- one\n",
    )
    out = conf.check_agent_skills_conformance(d)
    assert out["conformant"] is False
    row = next(c for c in out["checks"] if c["check"] == "spec-name")
    assert row["status"] == "failed" and "missing" in row["detail"]


def test_conformance_fails_missing_description(tmp_path):
    d = _write_skill(
        tmp_path,
        "no-desc",
        "---\nname: no-desc\n---\n\n# T\n\nBody.\n\n"
        "## Examples\n\n- one\n\n## Guidelines\n\n- one\n",
    )
    out = conf.check_agent_skills_conformance(d)
    assert out["conformant"] is False
    row = next(c for c in out["checks"] if c["check"] == "spec-description")
    assert row["status"] == "failed" and "missing" in row["detail"]


def test_conformance_fails_malformed_frontmatter(tmp_path):
    d = _write_skill(tmp_path, "broken", "---\nname: [unclosed\n---\n\n# T\n\nBody.\n")
    out = conf.check_agent_skills_conformance(d)
    assert out["conformant"] is False
    row = next(c for c in out["checks"] if c["check"] == "spec-frontmatter")
    assert row["status"] == "failed"


def test_conformance_fails_name_not_directory(tmp_path):
    d = _write_skill(tmp_path, "other-dir", _spec_skill(name="my-skill"))
    out = conf.check_agent_skills_conformance(d)
    assert out["conformant"] is False
    row = next(c for c in out["checks"] if c["check"] == "spec-name")
    assert row["status"] == "failed" and "other-dir" in row["detail"]


def test_conformance_fails_bad_slug_and_missing_sections(tmp_path):
    d = _write_skill(tmp_path, "bad_slug", _spec_skill(name="bad_slug"))
    out = conf.check_agent_skills_conformance(d)
    row = next(c for c in out["checks"] if c["check"] == "spec-name")
    assert row["status"] == "failed"
    d2 = _write_skill(
        tmp_path,
        "no-sections",
        "---\nname: no-sections\ndescription: Does a thing.\n---\n\n# T\n\nBody only.\n",
    )
    out2 = conf.check_agent_skills_conformance(d2)
    assert out2["conformant"] is False
    row2 = next(c for c in out2["checks"] if c["check"] == "spec-sections")
    assert row2["status"] == "failed" and "Examples" in row2["detail"]


def test_conformance_warns_but_passes_sangam_extra_keys(tmp_path):
    # Sangam-operational keys are informational, never a failure (D-P52-4).
    d = _write_skill(
        tmp_path,
        "my-skill",
        "---\nname: my-skill\ndescription: Does a thing.\n"
        "id: my-skill\ncategory: misc\ntags: [x]\n---\n\n"
        "# T\n\nBody.\n\n## Examples\n\n- one\n\n## Guidelines\n\n- one\n",
    )
    out = conf.check_agent_skills_conformance(d)
    assert out["conformant"] is True
    row = next(c for c in out["checks"] if c["check"] == "spec-extra-keys")
    assert row["status"] == "warning" and "id" in row["detail"]


def test_conformance_fails_dialect_display_name(tmp_path):
    # The pre-P3-52 Sangam dialect (name = display title) is honestly
    # non-conformant under the spec rule; only the converted doc skills
    # are expected to pass until the rest are converted (D-P52-6).
    d = _write_skill(
        tmp_path,
        "docx",
        "---\nname: Docx\ndescription: Does a thing.\n---\n\n"
        "# T\n\nBody.\n\n## Examples\n\n- one\n\n## Guidelines\n\n- one\n",
    )
    out = conf.check_agent_skills_conformance(d)
    assert out["conformant"] is False


def test_four_document_skills_pass_conformance_and_checks():
    for skill in ("docx", "pdf", "pptx", "xlsx"):
        d = DOC_PACK / skill
        out = conf.check_agent_skills_conformance(d)
        assert out["conformant"] is True, (skill, out)
        assert out["failed"] == 0, (skill, out)
        checks = run_skill_checks(d)
        assert checks["failed"] == 0, (skill, checks)


# ------------------------------------------------- docgen round-trips
def test_docx_round_trips_with_python_docx():
    from docx import Document

    data = generate_document(
        "docx", "Quarterly Report", sections=[{"heading": "Intro", "body": "Hello world"}]
    )
    doc = Document(BytesIO(data))
    texts = [p.text for p in doc.paragraphs]
    assert "Quarterly Report" in texts
    assert "Intro" in texts and "Hello world" in texts


def test_xlsx_round_trips_with_openpyxl():
    from openpyxl import load_workbook

    data = generate_document("xlsx", "Scores", rows=[["Name", "Score"], ["Ada", "10"]])
    wb = load_workbook(BytesIO(data))
    ws = wb.active
    # openpyxl pads short rows to the sheet's max width with None.
    values = []
    for row in ws.iter_rows():
        vals = [c.value for c in row]
        while vals and vals[-1] is None:
            vals.pop()
        values.append(vals)
    assert values[0] == ["Scores"]
    assert values[1] == ["Name", "Score"]
    assert values[2] == ["Ada", "10"]


def test_pptx_round_trips_with_python_pptx():
    from pptx import Presentation

    data = generate_document(
        "pptx", "Launch Plan", sections=[{"heading": "Point", "body": "Detail here"}]
    )
    prs = Presentation(BytesIO(data))
    assert len(prs.slides) == 1
    text = "\n".join(s.text for s in prs.slides[0].shapes if s.has_text_frame)
    assert "Launch Plan" in text and "Point: Detail here" in text


def test_pdf_round_trips_with_pypdf():
    from pypdf import PdfReader

    data = generate_document(
        "pdf", "Meeting Notes", sections=[{"heading": "Summary", "body": "We agreed today"}]
    )
    assert data.startswith(b"%PDF")
    reader = PdfReader(BytesIO(data))
    assert len(reader.pages) == 1
    text = reader.pages[0].extract_text()
    assert "Meeting Notes" in text
    assert "Summary" in text and "We agreed today" in text


def test_each_skill_script_generates_parseable_file(tmp_path):
    from docx import Document
    from openpyxl import load_workbook
    from pptx import Presentation
    from pypdf import PdfReader

    cases = [
        (
            "docx",
            ["--title", "Script Doc", "--sections", '[{"heading": "H", "body": "B"}]'],
            lambda p: "Script Doc" in [x.text for x in Document(p).paragraphs],
        ),
        (
            "xlsx",
            ["--title", "Script Sheet", "--rows", '[["A", "B"]]'],
            lambda p: load_workbook(p).active["A1"].value == "Script Sheet",
        ),
        (
            "pptx",
            ["--title", "Script Deck", "--sections", '[{"heading": "P", "body": "D"}]'],
            lambda p: (
                "Script Deck"
                in "\n".join(s.text for s in Presentation(p).slides[0].shapes if s.has_text_frame)
            ),
        ),
        (
            "pdf",
            ["--title", "Script PDF", "--sections", '[{"heading": "H", "body": "B"}]'],
            lambda p: "Script PDF" in PdfReader(p).pages[0].extract_text(),
        ),
    ]
    for fmt, args, check in cases:
        script = DOC_PACK / fmt / "scripts" / "generate.py"
        out = tmp_path / f"script.{fmt}"
        r = subprocess.run(
            [sys.executable, str(script), "--out", str(out), *args],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert r.returncode == 0, (fmt, r.stderr)
        assert check(out), fmt


# ------------------------------------------------------------------- edit
def test_edit_docx_replaces_split_run_phrase():
    from docx import Document

    doc = Document()
    para = doc.add_paragraph()
    para.add_run("Hel").bold = True
    para.add_run("lo World, see you")
    buf = BytesIO()
    doc.save(buf)
    edited, count = edit_document("docx", buf.getvalue(), "Hello", "Goodbye")
    assert count == 1
    texts = [p.text for p in Document(BytesIO(edited)).paragraphs]
    assert any("Goodbye World, see you" in t for t in texts)
    assert not any("Hello" in t for t in texts)


def test_edit_pptx_and_xlsx_replace():
    from openpyxl import load_workbook
    from pptx import Presentation

    edited, count = edit_document(
        "pptx",
        generate_document(
            "pptx", "Beta Deck", sections=[{"heading": "Status", "body": "Beta now"}]
        ),
        "Beta",
        "GA",
    )
    assert count == 2  # title + body line
    prs = Presentation(BytesIO(edited))
    text = "\n".join(s.text for s in prs.slides[0].shapes if s.has_text_frame)
    assert "GA Deck" in text and "Beta" not in text
    edited, count = edit_document(
        "xlsx", generate_document("xlsx", "Report", rows=[["Name"], ["Ada"]]), "Ada", "Grace"
    )
    assert count == 1
    values = [[c.value for c in row] for row in load_workbook(BytesIO(edited)).active.iter_rows()]
    assert values[2] == ["Grace"]


def test_edit_no_match_returns_input_unchanged():
    data = generate_document("docx", "T", sections=[{"heading": "H", "body": "B"}])
    edited, count = edit_document("docx", data, "absent-phrase", "X")
    assert count == 0 and edited == data


def test_edit_pdf_refuses_with_regenerate_message():
    data = generate_document("pdf", "T", sections=[{"heading": "H", "body": "B"}])
    with pytest.raises(ValueError, match="cannot be changed in place"):
        edit_document("pdf", data, "T", "U")


def test_edit_rejects_empty_find_and_bad_bytes():
    data = generate_document("docx", "T", sections=[])
    with pytest.raises(ValueError, match="Type the words to find"):
        edit_document("docx", data, "", "X")
    with pytest.raises(ValueError, match="could not be read as this kind"):
        edit_document("docx", b"not a zip at all", "T", "U")
    with pytest.raises(ValueError, match="cannot be edited here"):
        edit_document("odt", data, "T", "U")


# -------------------------------------------------------------- endpoints
def test_template_endpoint_returns_template(client):
    h = _auth_headers(client)
    r = client.get("/api/skills/template", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["skill_md"].startswith("---\nname: my-skill\n")
    assert "agentskills.io" in r.json()["spec"]


def test_scaffold_endpoint_draft_only_and_conformant(client):
    h = _auth_headers(client)
    drafts_root = _ROOT / "mainfiles" / "config" / "skill-drafts"
    target = drafts_root / "p352-probe-skill"
    try:
        r = client.post(
            "/api/skills/scaffold",
            headers=h,
            json={
                "name": "p352-probe-skill",
                "description": "Probe skill for P3-52. Use when probing.",
            },
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["draft"] == "p352-probe-skill"
        assert body["conformance"]["conformant"] is True
        assert "name: p352-probe-skill" in body["skill_md"]
        assert target.joinpath("SKILL.md").exists()
        assert "Draft only" in body["note"]
    finally:
        shutil.rmtree(target, ignore_errors=True)


def test_scaffold_endpoint_rejects_bad_slug(client):
    h = _auth_headers(client)
    r = client.post(
        "/api/skills/scaffold", headers=h, json={"name": "Bad_Slug", "description": "Does a thing."}
    )
    assert r.status_code == 422, r.text


def test_conformance_endpoint_for_docx(client):
    h = _auth_headers(client)
    r = client.get("/api/skills/docx/conformance", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["conformant"] is True
    r = client.get("/api/skills/no-such-skill/conformance", headers=h)
    assert r.status_code == 404, r.text


def test_edit_endpoint_round_trips_docx(client):
    from docx import Document

    h = _auth_headers(client)
    original = generate_document("docx", "Draft", sections=[{"heading": "H", "body": "Hello"}])
    r = client.post(
        "/api/skills/documents/edit",
        headers=h,
        json={
            "format": "docx",
            "document_b64": base64.b64encode(original).decode(),
            "find": "Hello",
            "replace": "Goodbye",
        },
    )
    assert r.status_code == 200, r.text
    assert r.headers.get("x-sangam-replacements") == "1"
    texts = [p.text for p in Document(BytesIO(r.content)).paragraphs]
    assert any("Goodbye" in t for t in texts)
    # PDF edit is refused, not silently broken.
    pdf = generate_document("pdf", "T", sections=[{"heading": "H", "body": "B"}])
    r = client.post(
        "/api/skills/documents/edit",
        headers=h,
        json={
            "format": "pdf",
            "document_b64": base64.b64encode(pdf).decode(),
            "find": "T",
            "replace": "U",
        },
    )
    assert r.status_code == 400, r.text
    assert "cannot be changed in place" in r.text
    # Bad base64 is a 422, not a 500.
    r = client.post(
        "/api/skills/documents/edit",
        headers=h,
        json={"format": "docx", "document_b64": "!!!not-base64!!!", "find": "a", "replace": "b"},
    )
    assert r.status_code == 422, r.text


def test_generate_endpoint_still_serves_all_formats(client):
    h = _auth_headers(client)
    for fmt, magic in (("docx", b"PK"), ("xlsx", b"PK"), ("pptx", b"PK"), ("pdf", b"%PDF")):
        r = client.post(
            "/api/skills/documents/generate",
            headers=h,
            json={
                "format": fmt,
                "title": "P52 Doc",
                "sections": [{"heading": "Intro", "body": "Hello"}],
                "rows": [["A", "B"]],
            },
        )
        assert r.status_code == 200, (fmt, r.text)
        assert r.content.startswith(magic), fmt
        if fmt != "pdf":
            assert "[Content_Types].xml" in zipfile.ZipFile(BytesIO(r.content)).namelist()


def test_scaffold_install_then_registry_loads_it(client, tmp_path, monkeypatch):
    """Scaffold -> dry-run preview -> install -> registry-loadable
    and spec-conformant (P3-52 probe flow).

    The install is redirected to a tmp skills root (Batch 5 pattern),
    so the registry check builds a fresh SkillRegistry over that root
    instead of the process singleton (whose root is the real
    config/skills). The live-server probe covers the singleton reload
    itself: after POST /install, GET /api/skills/{name} returns 200
    with no restart.
    """
    import backend.skills.packs as packs_mod
    import backend.skills.verify as verify_mod
    from backend.skills.registry import SkillRegistry

    root = tmp_path / "skills-root"
    root.mkdir(exist_ok=True)
    monkeypatch.setattr(verify_mod, "USER_SKILLS_ROOT", root)
    monkeypatch.setattr(verify_mod, "LOCK_FILE", tmp_path / "skills-lock.json")
    monkeypatch.setattr(verify_mod, "PACKS_LOCK_FILE", tmp_path / "packs-lock.json")
    monkeypatch.setattr(packs_mod, "PACKS_LOCK_FILE", tmp_path / "packs-lock.json")
    h = _auth_headers(client)
    drafts_root = _ROOT / "mainfiles" / "config" / "skill-drafts"
    target = drafts_root / "p52-install-probe"
    try:
        r = client.post(
            "/api/skills/scaffold",
            headers=h,
            json={
                "name": "p52-install-probe",
                "description": "Install probe skill. Use when probing P3-52.",
            },
        )
        assert r.status_code == 200, r.text
        # SB-07: install requires the signed preview token from a
        # dry-run of exactly this source (untrusted skill definitions
        # are previewed before they land).
        preview = client.post(
            "/api/skills/install/dry-run",
            headers=h,
            json={"source": str(target)},
        )
        assert preview.status_code == 200, preview.text
        assert preview.json()["name"] == "p52-install-probe"
        r = client.post(
            "/api/skills/install",
            headers=h,
            json={"source": str(target),
                  "preview_token": preview.json()["preview_token"]},
        )
        assert r.status_code == 200, r.text
        assert r.json()["name"] == "p52-install-probe"
        reg = SkillRegistry(skills_root=root)
        skill = reg.get("p52-install-probe")
        assert skill is not None
        assert skill.description.startswith("Install probe skill")
        out = conf.check_agent_skills_conformance(root / "p52-install-probe")
        assert out["conformant"] is True
    finally:
        shutil.rmtree(target, ignore_errors=True)
        shutil.rmtree(root / "p52-install-probe", ignore_errors=True)
