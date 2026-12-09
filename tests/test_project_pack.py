"""P3-1 Pack for AI (repomix #67, ADOPT).

Proves, at the unit level and at the API level:
- packing renders Markdown + XML with a tree, per-file token counts and a total
- token counts are REAL cl100k_base counts (not the chars/4 estimate), and the
  estimate fallback is honestly labelled when the tokenizer is unavailable
- gitignore-style ignore rules are respected (dirs, globs, negation, **)
- secret scrubbing actually works: planted fake secrets are redacted, their
  values never appear in either output, credential filenames are excluded
  AND named (never silently dropped)

SAFETY: per-test tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1
before backend imports. No public internet. No live provider. The planted
secrets below are FAKE values (correct shape, invented content).
"""

from __future__ import annotations

import asyncio
import importlib
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.project_pack import (  # noqa: E402
    IgnoreMatcher,
    count_pack_tokens,
    pack_sources,
    reset_token_counter_for_testing,
    slugify,
    virtual_path,
)
from fastapi.testclient import TestClient  # noqa: E402

PROD_DB_MARKER = "history/sangam.db"

# Fake secrets — correct shape, invented content, never a real credential.
FAKE_OPENAI_KEY = "sk-abcdefghij1234567890KLMNOP"
FAKE_GITHUB_TOKEN = "ghp_abcdefghij1234567890KLMNOPQRSTUV"
FAKE_AWS_KEY = "AKIAIOSFODNN7EXAMPLE"
FAKE_PRIVATE_KEY = (
    "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA7fake\n-----END RSA PRIVATE KEY-----"
)
FAKE_BEARER = "Bearer abcdefghij1234567890KLMNOPQRSTUV"


def _make_instance(base: Path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(base / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    db_path = base / "test.db"
    uploads_dir = base / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", uploads_dir)
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app()), db_path, uploads_dir


def _auth_headers(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _user_id(username):
    from backend.models import User
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return (await db.scalar(select(User).where(User.username == username))).id

    return asyncio.run(_run())


def _seed_project_sources(owner_id, project_id):
    """Seed one of each source kind; returns the planted file contents."""
    from backend.api_routes.notebooks_routes import (
        Notebook,
        NotebookNote,
        NotebookSource,
        ProjectNote,
        ProjectWebpage,
    )
    from backend.models import (
        Artifact,
        ArtifactVersion,
        ProjectDocument,
        ProjectFile,
        UploadedFile,
    )

    file_text = "def main():\n    print('hello pack')\n"
    secret_text = f"OPENAI_API_KEY={FAKE_OPENAI_KEY}\nGITHUB_TOKEN={FAKE_GITHUB_TOKEN}\n"
    doc_text = "Pack design notes."
    note_text = "Remember to pack the notes too."
    page_text = "Webpage content worth packing."

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(
                UploadedFile(
                    id="packfile0001",
                    owner_id=owner_id,
                    filename="app.py",
                    stored_path="",
                    extension=".py",
                    size_bytes=len(file_text),
                    extracted_text=file_text,
                )
            )
            db.add(
                UploadedFile(
                    id="packfile0002",
                    owner_id=owner_id,
                    filename=".env",
                    stored_path="",
                    extension="",
                    size_bytes=len(secret_text),
                    extracted_text=secret_text,
                )
            )
            db.add(
                UploadedFile(
                    id="packfile0003",
                    owner_id=owner_id,
                    filename="config.py",
                    stored_path="",
                    extension=".py",
                    size_bytes=len(secret_text),
                    extracted_text=secret_text,
                )
            )
            db.add(
                UploadedFile(
                    id="packfile0004",
                    owner_id=owner_id,
                    filename="page.html",
                    stored_path="",
                    extension=".html",
                    size_bytes=len(page_text),
                    extracted_text=page_text,
                )
            )
            # Flush between groups: the link tables carry no ORM
            # relationships, so a single end-of-session flush can emit a
            # link before the row it points at (FK failure).
            await db.flush()
            db.add(ProjectFile(project_id=project_id, file_id="packfile0001"))
            db.add(ProjectFile(project_id=project_id, file_id="packfile0002"))
            db.add(ProjectFile(project_id=project_id, file_id="packfile0003"))
            db.add(Artifact(id="packart00001", user_id=owner_id, title="Design", type="doc"))
            db.add(
                ArtifactVersion(
                    id="packver00001", artifact_id="packart00001", version=1, content=doc_text
                )
            )
            await db.flush()
            db.add(ProjectDocument(project_id=project_id, artifact_id="packart00001"))
            db.add(Notebook(id="packnb000001", user_id=owner_id, name="Work"))
            db.add(
                NotebookNote(
                    id="packnote00001",
                    notebook_id="packnb000001",
                    user_id=owner_id,
                    title="Todo",
                    content=note_text,
                )
            )
            await db.flush()
            db.add(ProjectNote(project_id=project_id, note_id="packnote00001"))
            db.add(
                NotebookSource(
                    id="packsrc00001",
                    notebook_id="packnb000001",
                    user_id=owner_id,
                    kind="url",
                    ref="https://example.com/guide",
                    file_id="packfile0004",
                )
            )
            await db.flush()
            db.add(ProjectWebpage(project_id=project_id, source_id="packsrc00001"))
            await db.commit()

    asyncio.run(_run())
    return {
        "file": file_text,
        "secret": secret_text,
        "doc": doc_text,
        "note": note_text,
        "page": page_text,
    }


# ------------------------------------------------------------------ unit: shape


def test_pack_markdown_shape_tree_counts_and_total():
    """Per-file token counts, a total that is their sum, and a tree."""
    bundle = pack_sources(
        [
            {"kind": "files", "filename": "a.py", "content": "print('one')\n"},
            {"kind": "documents", "title": "Plan", "content": "Ship it.\n"},
        ],
        project_name="Demo",
        generated_at="2026-12-09T00:00:00+00:00",
    )
    assert bundle["token_method"] == "cl100k_base"
    assert bundle["file_count"] == 2
    assert bundle["total_tokens"] == sum(f["tokens"] for f in bundle["files"])
    assert bundle["files"][0]["path"] == "files/a.py"
    assert bundle["files"][1]["path"] == "documents/plan.md"
    assert all(f["tokens"] > 0 for f in bundle["files"])
    assert "files/\n  a.py" in bundle["tree"]
    assert "documents/\n  plan.md" in bundle["tree"]
    text = bundle["text_markdown"]
    assert text.startswith("# Pack for AI — Demo")
    assert "Total tokens:" in text
    assert "print('one')" in text and "Ship it." in text
    assert "--- FILE: files/a.py (" in text


def test_token_counts_are_real_tiktoken_counts():
    """The pack count for a known string equals tiktoken's own count."""
    import tiktoken

    encoding = tiktoken.get_encoding("cl100k_base")
    sample = "Pack this project for the model, please."
    tokens, method = count_pack_tokens(sample)
    assert method == "cl100k_base"
    assert tokens == len(encoding.encode(sample))


def test_token_estimate_fallback_is_labelled(monkeypatch):
    """When the tokenizer is unavailable the count is a labelled estimate."""
    import backend.project_pack as pack_mod

    monkeypatch.setattr(pack_mod, "_count_tokens_exact", lambda _text: None)
    tokens, method = count_pack_tokens("x" * 400)
    assert method == "estimate"
    assert tokens == 100  # chars/4
    bundle = pack_sources(
        [{"kind": "files", "filename": "a.txt", "content": "x" * 400}], project_name="Demo"
    )
    assert bundle["token_method"] == "estimate"
    assert "ESTIMATES, not tokenizer counts" in bundle["text_markdown"]
    reset_token_counter_for_testing()


# ------------------------------------------------------- unit: ignore matching


def test_gitignore_matcher_dirs_globs_negation_and_doublestar():
    # Git semantics: a slash in the middle anchors the pattern to the root,
    # so `build/**` only matches a root-level build dir; `**/build/**`
    # matches one at any depth.
    matcher = IgnoreMatcher(
        [
            "node_modules/",
            "*.pyc",
            "build/**",
            "**/build/**",
            "!keep.pyc",
            "/root-only.txt",
            "docs/*.tmp",
        ]
    )
    assert matcher.is_ignored("files/node_modules/pkg/index.js")
    assert matcher.is_ignored("files/a.pyc")
    assert not matcher.is_ignored("files/keep.pyc")
    assert matcher.is_ignored("build/out/bundle.js")
    assert matcher.is_ignored("files/build/out/bundle.js")  # via **/build/**
    # With ONLY `build/**`, a nested build dir is NOT ignored (anchored).
    assert not IgnoreMatcher(["build/**"]).is_ignored("files/build/out/bundle.js")
    assert IgnoreMatcher(["build/**"]).is_ignored("build/out/bundle.js")
    assert matcher.is_ignored("root-only.txt")
    assert not matcher.is_ignored("files/root-only.txt")
    assert matcher.is_ignored("docs/draft.tmp")
    assert not matcher.is_ignored("files/draft.tmp")
    assert not matcher.is_ignored("files/app.py")


def test_default_ignore_list_drops_generated_and_binary_paths():
    bundle = pack_sources(
        [
            {"kind": "files", "filename": "node_modules/x.js", "content": "code"},
            {"kind": "files", "filename": "logo.png", "content": "pixels"},
            {"kind": "files", "filename": "app.py", "content": "code"},
        ],
        project_name="Demo",
    )
    assert bundle["file_count"] == 1
    assert bundle["files"][0]["path"] == "files/app.py"
    reasons = {e["path"]: e["reason"] for e in bundle["excluded"]}
    assert reasons["files/node_modules/x.js"] == "ignored by ignore rules"
    assert reasons["files/logo.png"] == "ignored by ignore rules"


def test_caller_ignore_patterns_apply_on_top_of_defaults():
    bundle = pack_sources(
        [
            {"kind": "files", "filename": "draft.md", "content": "draft"},
            {"kind": "files", "filename": "final.md", "content": "final"},
        ],
        project_name="Demo",
        ignore_patterns=["draft.md"],
    )
    assert [f["path"] for f in bundle["files"]] == ["files/final.md"]
    assert bundle["excluded"][0]["path"] == "files/draft.md"


# ------------------------------------------------------- unit: secret scrubbing


@pytest.mark.parametrize(
    "secret",
    [
        FAKE_OPENAI_KEY,
        FAKE_GITHUB_TOKEN,
        FAKE_AWS_KEY,
        FAKE_BEARER,
    ],
)
def test_planted_secrets_are_redacted_and_never_emitted(secret):
    """A planted fake secret is replaced by [REDACTED] in BOTH outputs and
    its value appears nowhere — not in the content, not in the report."""
    bundle = pack_sources(
        [
            {
                "kind": "files",
                "filename": "config.py",
                "content": f'key = "{secret}"\n# keep this line\n',
            },
        ],
        project_name="Demo",
    )
    assert bundle["file_count"] == 1
    assert bundle["files"][0]["redacted"] is True
    assert bundle["files"][0]["redacted_patterns"]
    assert "# keep this line" in bundle["text_markdown"]
    for rendered in (bundle["text_markdown"], bundle["text_xml"]):
        assert secret not in rendered
        assert "[REDACTED]" in rendered
    assert secret not in str(bundle["files"])
    assert secret not in str(bundle["excluded"])


def test_private_key_content_is_redacted_not_dropped():
    """The WHOLE PEM block goes — marker lines and key body alike. The
    defense scan alone only masks the BEGIN line, which would leave the
    key body in the pack."""
    bundle = pack_sources(
        [
            {
                "kind": "files",
                "filename": "key.txt",
                "content": f"notes\n{FAKE_PRIVATE_KEY}\nmore\n",
            },
        ],
        project_name="Demo",
    )
    assert bundle["file_count"] == 1
    assert bundle["files"][0]["redacted"] is True
    assert "private_key" in bundle["files"][0]["redacted_patterns"]
    assert "PRIVATE KEY" not in bundle["text_markdown"]
    assert "MIIEowIBAAKCAQEA7fake" not in bundle["text_markdown"]
    assert "[REDACTED" in bundle["text_markdown"]
    assert "more" in bundle["text_markdown"]


def test_credential_filenames_are_excluded_and_named():
    """Repomix leaves credential files out; Sangam names them, never silent."""
    bundle = pack_sources(
        [
            {"kind": "files", "filename": ".env", "content": "A=1\n"},
            {"kind": "files", "filename": "id_rsa", "content": "key\n"},
            {"kind": "files", "filename": "creds.pem", "content": "cert\n"},
            {"kind": "files", "filename": "ok.py", "content": "print(1)\n"},
        ],
        project_name="Demo",
    )
    assert bundle["file_count"] == 1
    excluded = {e["path"]: e["reason"] for e in bundle["excluded"]}
    assert excluded == {
        "files/.env": "credential filename",
        "files/id_rsa": "credential filename",
        "files/creds.pem": "credential filename",
    }
    for path in excluded:
        assert path in bundle["text_markdown"]
    assert "## Excluded files" in bundle["text_markdown"]


def test_binary_suffix_empty_and_missing_content_excluded_with_reason():
    bundle = pack_sources(
        [
            {"kind": "files", "filename": "a.zip", "content": "x"},
            {"kind": "files", "filename": "b.txt", "content": "   \n"},
            {"kind": "files", "filename": "c.txt", "content": None},
            {"kind": "files", "filename": "d.txt", "content": "kept"},
        ],
        project_name="Demo",
    )
    assert [f["path"] for f in bundle["files"]] == ["files/d.txt"]
    reasons = {e["path"]: e["reason"] for e in bundle["excluded"]}
    assert reasons["files/a.zip"] == "ignored by ignore rules"
    assert reasons["files/b.txt"] == "empty content"
    assert reasons["files/c.txt"] == "no extractable text"


# ------------------------------------------------------- unit: paths + formats


def test_virtual_paths_and_duplicate_titles_get_suffixes():
    assert virtual_path("files", filename="app.py") == "files/app.py"
    assert virtual_path("documents", title="My Plan!") == "documents/my-plan.md"
    assert virtual_path("notes", title="Todo", notebook="Work") == "notes/work/todo.md"
    assert (
        virtual_path("webpages", url="https://example.com/guide") == "webpages/example-com/guide.md"
    )
    assert slugify("") == "untitled"
    bundle = pack_sources(
        [
            {"kind": "notes", "title": "Todo", "notebook": "Work", "content": "one"},
            {"kind": "notes", "title": "Todo", "notebook": "Work", "content": "two"},
        ],
        project_name="Demo",
    )
    assert [f["path"] for f in bundle["files"]] == ["notes/work/todo.md", "notes/work/todo-2.md"]


def test_xml_output_is_well_formed_and_escapes_content():
    bundle = pack_sources(
        [
            {
                "kind": "files",
                "filename": "a.txt",
                "content": "if a < b && c > d: print('x & y')\n",
            },
        ],
        project_name="Demo & Friends",
    )
    root = ET.fromstring(bundle["text_xml"])
    assert root.tag == "sangam-pack"
    assert root.attrib["project"] == "Demo & Friends"
    assert root.attrib["files"] == "1"
    file_el = root.find("file")
    assert file_el is not None
    assert file_el.attrib["path"] == "files/a.txt"
    assert "a < b" in file_el.text
    assert "x & y" in file_el.text


def test_oversize_file_is_truncated_and_flagged():
    from backend.project_pack import MAX_FILE_CHARS

    bundle = pack_sources(
        [
            {"kind": "files", "filename": "big.txt", "content": "y" * (MAX_FILE_CHARS + 100)},
        ],
        project_name="Demo",
    )
    assert bundle["files"][0]["truncated"] is True
    assert "truncated to" in bundle["text_markdown"]


# ------------------------------------------------------------------ API


def test_pack_preview_and_download_end_to_end(tmp_path, monkeypatch):
    """Pack a real project: preview totals, Markdown download with all four
    kinds, XML download, .env excluded-and-named, planted secrets redacted."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "pack-alice")
    project = client.post("/api/projects", json={"name": "Packed"}, headers=h)
    assert project.status_code == 201, project.text
    pid = project.json()["id"]
    owner_id = _user_id("pack-alice")
    planted = _seed_project_sources(owner_id, pid)

    preview = client.get(f"/api/projects/{pid}/pack-preview", headers=h)
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert data["token_method"] == "cl100k_base"
    assert data["file_count"] == 5  # app.py, config.py, doc, note, page (.env excluded)
    assert data["total_tokens"] == sum(f["tokens"] for f in data["files"])
    assert data["redacted_count"] == 1
    assert data["excluded_count"] == 1
    assert data["excluded"] == [{"path": "files/.env", "reason": "credential filename"}]
    paths = [f["path"] for f in data["files"]]
    assert "files/app.py" in paths
    assert "files/config.py" in paths
    assert "documents/design.md" in paths
    assert "notes/work/todo.md" in paths
    assert "webpages/example-com/guide.md" in paths
    assert "text_markdown" not in data and "text_xml" not in data

    packed = client.get(f"/api/projects/{pid}/pack", headers=h)
    assert packed.status_code == 200, packed.text
    assert "attachment" in packed.headers["content-disposition"]
    assert f"sangam-project-{pid}-pack.md" in packed.headers["content-disposition"]
    assert packed.headers["x-pack-total-tokens"] == str(data["total_tokens"])
    assert packed.headers["x-pack-token-method"] == "cl100k_base"
    text = packed.text
    assert planted["file"] in text
    assert planted["doc"] in text
    assert planted["note"] in text
    assert planted["page"] in text
    assert "files/.env" in text  # excluded, but named
    assert FAKE_OPENAI_KEY not in text
    assert FAKE_GITHUB_TOKEN not in text
    assert "[REDACTED]" in text

    as_xml = client.get(f"/api/projects/{pid}/pack?format=xml", headers=h)
    assert as_xml.status_code == 200, as_xml.text
    assert f"sangam-project-{pid}-pack.xml" in as_xml.headers["content-disposition"]
    root = ET.fromstring(as_xml.text)
    assert root.tag == "sangam-pack"
    assert FAKE_OPENAI_KEY not in as_xml.text


def test_pack_empty_project_still_downloads(tmp_path, monkeypatch):
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "pack-bob")
    pid = client.post("/api/projects", json={"name": "Empty"}, headers=h).json()["id"]
    preview = client.get(f"/api/projects/{pid}/pack-preview", headers=h)
    assert preview.status_code == 200
    assert preview.json()["file_count"] == 0
    assert preview.json()["total_tokens"] == 0
    packed = client.get(f"/api/projects/{pid}/pack", headers=h)
    assert packed.status_code == 200
    assert "Pack for AI — Empty" in packed.text


def test_pack_auth_and_format_validation(tmp_path, monkeypatch):
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "pack-carol")
    pid = client.post("/api/projects", json={"name": "Private"}, headers=h).json()["id"]
    # The TestClient keeps the register session cookie: clear it so this
    # request is genuinely unauthenticated.
    client.cookies.clear()
    assert client.get(f"/api/projects/{pid}/pack-preview").status_code == 401
    assert client.get("/api/projects/doesnotexist/pack-preview", headers=h).status_code == 404
    assert client.get(f"/api/projects/{pid}/pack?format=json", headers=h).status_code == 422
    # Cross-account readability is the shared _readable_project gate, the
    # same one the project export uses; a second account cannot be
    # registered in one instance (single-account install), so it is not
    # re-proven here.
