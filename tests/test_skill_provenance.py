"""Per-skill provenance review (SG-0109, decisions D-SK2-4–D-SK2-6).

Every tracked skill gets a provenance record (source, author, license,
attribution) published via `GET /skills/provenance` and in
THIRD_PARTY_CREDITS.md. A license or author is never guessed: UNKNOWN with
the reason is the honest record. The credits-table test fails if a
discovered skill has no published row.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.skills.discovery import discover_skills  # noqa: E402
from backend.skills.provenance import skill_provenance  # noqa: E402

CONFIG_IDS = {"api-design", "coding-standards", "debugging", "docs-writing",
              "web-search"}


def _real_provenance():
    return skill_provenance(_ROOT, loaded_ids=CONFIG_IDS, enabled_packs=set())


def test_every_discovered_skill_has_a_provenance_record():
    discovery = discover_skills(_ROOT, loaded_ids=CONFIG_IDS, enabled_packs=set())
    review = _real_provenance()
    assert {r["id"] for r in review["skills"]} == {s["id"] for s in discovery["skills"]}
    assert review["totals"] == {"total": 46, "licensed": 46, "unknown_license": 0}  # P16-REF +3


def test_every_record_has_a_license_or_an_explicit_unknown():
    for record in _real_provenance()["skills"]:
        assert record["license"], record["id"]
        assert record["license_basis"], record["id"]
        assert record["attribution_required"], record["id"]
        assert record["author"] == "UNKNOWN"
        assert record["author_note"], record["id"]
        if record["license"] == "UNKNOWN":
            assert "UNKNOWN" in record["license_basis"] or "unparseable" in record["license_basis"]


def test_all_repo_skills_carry_the_project_license():
    for record in _real_provenance()["skills"]:
        assert record["license"] == "MIT (Sangam project LICENSE)", record["id"]
        assert "ADAPTED_CODE_REGISTER.md" in record["license_basis"]


def test_upstream_inspiration_is_recorded_with_unknown_upstream_license():
    by_id = {r["id"]: r for r in _real_provenance()["skills"]}
    assert by_id["tool-discipline"]["upstream"]["inspiration"] == "earendil-works/pi"
    assert by_id["tool-discipline"]["upstream"]["upstream_license"] == "UNKNOWN"
    assert by_id["sdd-workflow"]["upstream"]["inspiration"] == "github/the spec chain"
    assert by_id["sdd-workflow"]["upstream"]["upstream_license"] == "UNKNOWN"
    assert by_id["tdd"]["upstream"] is None
    assert by_id["debugging"]["upstream"] is None


def test_unparseable_skill_gets_unknown_license_with_reason(tmp_path):
    root = tmp_path / "repo"
    skill_dir = root / "mainfiles" / "config" / "skills" / "broken"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nid: broken\nname: Broken\ncategory: not-a-category\n"
        "invocation: both\ndescription: Broken.\n---\n# Broken\n",
        encoding="utf-8",
    )
    review = skill_provenance(root, loaded_ids=set(), enabled_packs=set())
    assert review["totals"] == {"total": 1, "licensed": 0, "unknown_license": 1}
    record = review["skills"][0]
    assert record["license"] == "UNKNOWN"
    assert "unparseable" in record["license_basis"]


def _credits_table_rows() -> dict[str, str]:
    """{skill id: license cell} from the per-skill table in THIRD_PARTY_CREDITS.md."""
    text = (_ROOT / "THIRD_PARTY_CREDITS.md").read_text(encoding="utf-8")
    section = text.split("## Per-skill provenance review", 1)[1]
    rows: dict[str, str] = {}
    for line in section.splitlines():
        if not line.startswith("| "):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0] in ("Skill", "---"):
            continue
        rows[cells[0]] = cells[2]
    return rows


def test_credits_table_covers_every_discovered_skill():
    discovery = discover_skills(_ROOT, loaded_ids=CONFIG_IDS, enabled_packs=set())
    rows = _credits_table_rows()
    discovered = {s["id"] for s in discovery["skills"]}
    assert set(rows) == discovered, (
        f"missing credits rows: {sorted(discovered - set(rows))}; "
        f"stale rows: {sorted(set(rows) - discovered)}"
    )
    for skill_id, license_cell in rows.items():
        assert license_cell, skill_id


def test_credits_table_licenses_match_the_review():
    rows = _credits_table_rows()
    for record in _real_provenance()["skills"]:
        assert rows[record["id"]] == record["license"], record["id"]


# ------------------------------------------------------------------ API harness
import backend.api_routes.skills_v2_routes  # noqa: E402,F401 — registers routes
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod
    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod
    memory_mod.reset_memory_for_testing()

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sk.db")
    reset_engine_for_testing()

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
    creds = {"username": "skp_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_provenance_endpoint_returns_a_record_per_discovered_skill(client):
    h = _auth_headers(client)
    r = client.get("/api/skills/provenance", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["totals"] == {"total": 46, "licensed": 46, "unknown_license": 0}  # P16-REF +3
    by_id = {x["id"]: x for x in data["skills"]}
    assert by_id["tool-discipline"]["upstream"]["upstream_license"] == "UNKNOWN"
    assert by_id["debugging"]["author"] == "UNKNOWN"


def test_provenance_endpoint_requires_auth(client):
    assert client.get("/api/skills/provenance").status_code in (401, 403)
