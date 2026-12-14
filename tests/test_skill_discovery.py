"""Skills discovery (SG-0099, decisions D-SK2-1–D-SK2-3).

Discovery scans the repo's skill sources (config skills + pack skills) and
reports every SKILL.md with its load status; it never enables packs. The
external cooking reference workspace is reported explicitly (identified as
D:/projects/cooking, absent from this checkout). API tests reuse the
test_batch5_skills / test_skills_cluster TestClient pattern.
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


def _write_skill(skill_dir: Path, skill_id: str, category: str = "engineering",
                 name: str | None = None) -> None:
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        f"id: {skill_id}\n"
        f"name: {name or skill_id}\n"
        f"category: {category}\n"
        "invocation: both\n"
        f"description: Test skill {skill_id}.\n"
        "---\n"
        f"# {skill_id}\n",
        encoding="utf-8",
    )


def _scratch_tree(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "mainfiles" / "config" / "skills").mkdir(parents=True)
    (root / "mainfiles" / "backend" / "skills" / "packs").mkdir(parents=True)
    return root


def test_config_skill_is_loaded_and_pack_skill_is_discovered(tmp_path):
    root = _scratch_tree(tmp_path)
    _write_skill(root / "mainfiles" / "config" / "skills" / "alpha", "alpha")
    pack_skills = root / "mainfiles" / "backend" / "skills" / "packs" / "mypack" / "skills"
    _write_skill(pack_skills / "beta", "beta")
    (root / "mainfiles" / "backend" / "skills" / "packs" / "mypack" / "pack.yaml").write_text(
        "name: mypack\nversion: 1.0.0\nsource: sangam-native\n", encoding="utf-8")

    result = discover_skills(root, loaded_ids={"alpha"}, enabled_packs=set())
    by_id = {s["id"]: s for s in result["skills"]}
    assert result["totals"] == {"total": 2, "loaded": 1, "discovered": 1, "unparseable": 0}
    assert by_id["alpha"]["status"] == "loaded"
    assert by_id["alpha"]["origin"] == "config"
    assert by_id["beta"]["status"] == "discovered"
    assert by_id["beta"]["origin"] == "pack"
    assert by_id["beta"]["pack"] == "mypack"
    assert by_id["beta"]["pack_enabled"] is False


def test_enabled_pack_skill_reports_pack_enabled(tmp_path):
    root = _scratch_tree(tmp_path)
    pack_skills = root / "mainfiles" / "backend" / "skills" / "packs" / "mypack" / "skills"
    _write_skill(pack_skills / "beta", "beta")
    result = discover_skills(root, loaded_ids={"beta"}, enabled_packs={"mypack"})
    assert result["skills"][0]["status"] == "loaded"
    assert result["skills"][0]["pack_enabled"] is True


def test_unparseable_skill_is_reported_with_reason(tmp_path):
    root = _scratch_tree(tmp_path)
    _write_skill(root / "mainfiles" / "config" / "skills" / "broken", "broken",
                 category="not-a-category")
    result = discover_skills(root, loaded_ids=set(), enabled_packs=set())
    assert result["totals"]["unparseable"] == 1
    skill = result["skills"][0]
    assert skill["status"] == "unparseable"
    assert "not-a-category" in skill["reason"]


def test_duplicate_id_reports_shadowed_copy(tmp_path):
    root = _scratch_tree(tmp_path)
    _write_skill(root / "mainfiles" / "config" / "skills" / "same", "same")
    pack_skills = root / "mainfiles" / "backend" / "skills" / "packs" / "mypack" / "skills"
    _write_skill(pack_skills / "same", "same")
    result = discover_skills(root, loaded_ids={"same"}, enabled_packs=set())
    assert result["totals"]["total"] == 2
    pack_copy = [s for s in result["skills"] if s["origin"] == "pack"][0]
    assert pack_copy["duplicate_of"] is not None
    assert "config/skills/same" in pack_copy["duplicate_of"]


def test_cooking_workspace_absent_is_recorded_explicitly(tmp_path):
    root = _scratch_tree(tmp_path)
    _write_skill(root / "mainfiles" / "config" / "skills" / "alpha", "alpha")
    result = discover_skills(root, loaded_ids={"alpha"}, enabled_packs=set())
    cooking = result["cooking"]
    assert cooking["identified_as"].startswith("D:/projects/cooking")
    assert cooking["present"] is False
    assert cooking["status"] == "absent"
    assert cooking["scanned"] == 0
    assert cooking["reason"]  # a reason is recorded, never an empty claim


def test_cooking_workspace_present_is_scanned_through_the_same_path(tmp_path):
    root = _scratch_tree(tmp_path)
    _write_skill(root / "cooking" / "ext-skill", "ext-skill")
    result = discover_skills(root, loaded_ids=set(), enabled_packs=set())
    cooking = result["cooking"]
    assert cooking["present"] is True
    assert cooking["status"] == "present"
    assert cooking["scanned"] == 1
    found = [s for s in result["skills"] if s["origin"] == "cooking"]
    assert len(found) == 1 and found[0]["id"] == "ext-skill"
    assert found[0]["status"] == "discovered"


def test_real_tree_discovers_all_forty_three_skills():
    # Deterministic: explicit loaded ids / enabled packs, so the result
    # does not depend on live registry state in the test process.
    result = discover_skills(
        _ROOT,
        loaded_ids={"api-design", "coding-standards", "debugging",
                    "docs-writing", "web-search"},
        enabled_packs=set(),
    )
    assert result["totals"] == {"total": 46, "loaded": 5, "discovered": 41,  # P16-REF +3 engineering skills
                                "unparseable": 0}
    assert result["cooking"]["present"] is False
    assert result["cooking"]["status"] == "absent"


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
    creds = {"username": "skd_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_discover_endpoint_returns_real_tree_inventory(client):
    h = _auth_headers(client)
    r = client.get("/api/skills/discover", headers=h)
    assert r.status_code == 200
    data = r.json()
    # Pack tests use tmp pack state, so the live registry holds the 5
    # config skills; the other 38 pack skills are discovered, not loaded.
    assert data["totals"] == {"total": 46, "loaded": 5, "discovered": 41,  # P16-REF +3 engineering skills
                              "unparseable": 0}
    assert data["cooking"]["present"] is False
    assert data["cooking"]["identified_as"].startswith("D:/projects/cooking")
    by_id = {s["id"]: s for s in data["skills"]}
    assert by_id["debugging"]["status"] == "loaded"
    assert by_id["tdd"]["status"] == "discovered"
    assert by_id["tdd"]["pack"] == "engineering"
    assert by_id["tdd"]["license"] == "MIT (Sangam project LICENSE)"
    # Discovery never enables packs: the registry still holds 5 skills.
    r2 = client.get("/api/skills", headers=h)
    assert len(r2.json()) == 5


def test_discover_endpoint_requires_auth(client):
    assert client.get("/api/skills/discover").status_code in (401, 403)
