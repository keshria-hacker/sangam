"""P51B115-F features/projects+workspaces plain states + docs.

Probed first at base fd73398f0: project tasks said
"offset must not be negative" and echoed the typed status
("Unknown task status: SECRETXYZ. Use one of: backlog,
todo, in_progress, ..."), member role said bare "role
must be viewer or editor", pack said "Part 99 does not
exist; the pack has 1 part(s)" and pack-to-chat echoed
the model ("Unknown model: SECRETXYZ"), searches said
"Q is too long", plan/source choices said "Kind/State/
Source priority must be one of the allowed choices"
(plain words refused), import said "snapshot" /
"Idempotency key is too long", the workspace echoed
typed paths ("path escapes the workspace: ../SECRETXYZ",
"not a directory: nopeSECRETXYZ") with bare fragments
("workspace is not a git repository", "secret-like files
are never previewed"), and the project agent tool said
"name is required". Docs re-based to batches 1-114 /
fd73398f0. Tabs/journeys live results are in
P51B115-F.md.
"""
import asyncio
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_JARGON = ("offset", "SECRETXYZ", "Unknown", "in_progress",
           "in_review", "role must", "Q is too", "snapshot",
           "Idempotency", "MiB", "transcript", "?part=",
           "part(s)", "allowed choices", "secret-like",
           "escapes the workspace", "workspace-relative",
           "null byte", "not a directory", "not a file:",
           "git repository", "name is required",
           "must not be negative", "Pack refused")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def test_workspace_engine_plain_no_echo(tmp_path):
    from backend.code_workspace import (
        WorkspaceError,
        commit_paths,
        file_preview,
        git_status,
        pr_create,
        resolve_contained,
        run_workspace_file,
        workspace_tree,
        write_workspace_file,
    )
    from backend.project_pack import PackSecretsError

    (tmp_path / "hello.py").write_text("print('hi')\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("hello\n", encoding="utf-8")
    for call in (
            lambda: resolve_contained(tmp_path, "../SECRETXYZ"),
            lambda: resolve_contained(tmp_path, "/etc/SECRETXYZ"),
            lambda: resolve_contained(tmp_path, "a\x00b"),
            lambda: workspace_tree(tmp_path, "nopeSECRETXYZ"),
            lambda: workspace_tree(tmp_path, "hello.py"),
            lambda: file_preview(tmp_path, "nope123.py"),
            lambda: file_preview(tmp_path, ".env"),
            lambda: git_status(tmp_path),
            lambda: write_workspace_file(tmp_path, "", "x"),
            lambda: write_workspace_file(tmp_path, ".env", "x"),
            lambda: write_workspace_file(
                tmp_path, "big.txt", "x" * 500_001),
            lambda: run_workspace_file(tmp_path, "nope123.py"),
            lambda: run_workspace_file(tmp_path, "notes.txt"),
            lambda: commit_paths(tmp_path, " ", ["hello.py"]),
            lambda: pr_create(tmp_path, " ", "", "SECRETXYZ..x"),
    ):
        try:
            call()
        except WorkspaceError as exc:
            _plain(str(exc))
        else:  # pragma: no cover - a bad shape was accepted
            raise AssertionError(call)
    # Valid shapes unchanged.
    assert workspace_tree(tmp_path)["entries"]
    assert file_preview(tmp_path, "hello.py")["content"]
    saved = write_workspace_file(tmp_path, "new.txt", "hi")
    assert saved["path"] == "new.txt" and saved["size"] == 2
    # Pack-secrets message plain, no file-name echo; the
    # structured list still names the files for the page.
    err = PackSecretsError(
        [{"path": "files/SECRETXYZ.txt", "reason": "x"}])
    _plain(str(err))
    assert err.files[0]["path"] == "files/SECRETXYZ.txt"


def test_projects_workspaces_api_plain_states(tmp_path,
                                              monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "hello.py").write_text("print('hi')\n", encoding="utf-8")
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b115f.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "up"))
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)
    reset_engine_for_testing()
    app = create_app()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(app, raise_server_exceptions=False)
    creds = {"username": "p51b115f_user",
             "password": "StrongPass123!"}
    data = client.post("/api/auth/register", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    def refused(response, status=422):
        assert response.status_code == status, response.text
        _plain(response.json()["detail"])

    # Projects: valid save unchanged, refusals plain.
    made = client.post("/api/projects", headers=headers,
                       json={"name": "Alpha"})
    assert made.status_code == 201, made.text
    pid = made.json()["id"]
    refused(client.post("/api/projects", headers=headers,
                        json={"name": " "}))
    refused(client.get("/api/projects?q=" + "x" * 201,
                       headers=headers))
    refused(client.get("/api/projects/nopeSECRETXYZ",
                       headers=headers), 404)
    refused(client.get(f"/api/projects/{pid}/tasks?offset=-1",
                       headers=headers))
    refused(client.post(f"/api/projects/{pid}/tasks",
                        headers=headers,
                        json={"title": "T", "status": "SECRETXYZ"}))
    refused(client.post(f"/api/projects/{pid}/tasks",
                        headers=headers,
                        json={"title": "T",
                              "priority": "SECRETXYZ"}))
    task = client.post(f"/api/projects/{pid}/tasks",
                       headers=headers,
                       json={"title": "T", "status": "in progress",
                             "priority": "urgent"})
    assert task.status_code == 201, task.text
    refused(client.get(f"/api/projects/{pid}/search?q=%20",
                       headers=headers))
    refused(client.get(f"/api/projects/{pid}/search?q=" + "x" * 201,
                       headers=headers))
    refused(client.post(f"/api/projects/{pid}/members",
                        headers=headers,
                        json={"username": "someone",
                              "role": "SECRETXYZ"}))
    # Plain role words pass the role check (user missing next).
    refused(client.post(f"/api/projects/{pid}/members",
                        headers=headers,
                        json={"username": "someone",
                              "role": "can view"}), 404)
    refused(client.post(f"/api/projects/{pid}/members",
                        headers=headers,
                        json={"username": "p51b115f_user",
                              "role": "viewer"}), 409)
    refused(client.delete(
        f"/api/projects/{pid}/members/SECRETXYZ",
        headers=headers), 404)
    refused(client.put("/api/projects/nopeSECRETXYZ/archive",
                       headers=headers, json={"archived": True}),
            404)
    refused(client.post("/api/projects/import", headers=headers,
                        content=b'{"version":9}'))
    refused(client.post(
        "/api/projects/import",
        headers={**headers,
                 "X-Idempotency-Key": "SECRETXYZ " * 20},
        content=b'{"version":1,"project":{"name":"X"},'
                b'"conversations":[]}'))
    refused(client.get(f"/api/projects/{pid}/pack?part=99",
                       headers=headers))
    refused(client.get(f"/api/projects/{pid}/pack?format=SECRETXYZ",
                       headers=headers))
    pack = client.get(f"/api/projects/{pid}/pack?format=plain%20text",
                      headers=headers)
    assert pack.status_code == 200, pack.text
    refused(client.post(f"/api/projects/{pid}/pack-to-chat",
                        headers=headers,
                        json={"model": "SECRETXYZ"}), 400)
    refused(client.put(
        f"/api/projects/{pid}/source-settings/SECRETXYZ/abc",
        headers=headers, json={"source_priority": "normal"}))
    refused(client.put(
        f"/api/projects/{pid}/source-settings/files/abc",
        headers=headers, json={"source_priority": "SECRETXYZ"}))
    # Plain source words pass to the missing-source answer.
    refused(client.put(
        f"/api/projects/{pid}/source-settings/web%20page/abc",
        headers=headers, json={"source_priority": "important"}),
        404)
    for kind in ("chats", "webpages", "notes", "documents",
                 "files"):
        refused(client.put(
            f"/api/projects/{pid}/{kind}/nopeSECRETXYZ",
            headers=headers, json={"include": True}), 404)
    refused(client.get(
        f"/api/projects/{pid}/webpage-options?q=" + "x" * 151,
        headers=headers))
    refused(client.get(
        f"/api/projects/{pid}/note-options?q=" + "x" * 151,
        headers=headers))

    # Plan: valid + plain words unchanged, refusals plain.
    plan = client.post(f"/api/projects/{pid}/plan",
                       headers=headers,
                       json={"kind": "milestone", "title": "M1"})
    assert plan.status_code == 201, plan.text
    plain = client.post(f"/api/projects/{pid}/plan",
                        headers=headers,
                        json={"kind": "to-do", "title": "Step",
                              "state": "in progress"})
    assert plain.status_code == 201, plain.text
    assert plain.json()["kind"] == "task"
    assert plain.json()["state"] == "in_progress"
    refused(client.post(f"/api/projects/{pid}/plan",
                        headers=headers,
                        json={"kind": "SECRETXYZ", "title": "x"}))
    refused(client.post(f"/api/projects/{pid}/plan",
                        headers=headers,
                        json={"kind": "task", "title": "x",
                              "state": "SECRETXYZ"}))
    refused(client.post(f"/api/projects/{pid}/plan",
                        headers=headers,
                        json={"kind": "task", "title": "x",
                              "milestone_id": "abcdef123456"}))
    refused(client.put(f"/api/projects/{pid}/plan/abcdef123456",
                       headers=headers,
                       json={"kind": "task", "title": "x",
                             "revision": 1}), 404)

    # Workspace routes.
    refused(client.get(
        "/api/code-agent/workspace/tree?scope=../SECRETXYZ",
        headers=headers))
    refused(client.get(
        "/api/code-agent/workspace/tree?scope=nopeSECRETXYZ",
        headers=headers))
    refused(client.get(
        "/api/code-agent/workspace/preview?path=nope123.py",
        headers=headers))
    refused(client.get(
        "/api/code-agent/workspace/preview?path=.env",
        headers=headers))
    refused(client.post("/api/code-agent/workspace/file",
                        headers=headers,
                        json={"path": ".env", "content": "x"}))
    saved = client.post("/api/code-agent/workspace/file",
                        headers=headers,
                        json={"path": "new.txt", "content": "hi"})
    assert saved.status_code == 200, saved.text
    refused(client.post("/api/code-agent/workspace/run",
                        headers=headers,
                        json={"path": "new.txt"}))
    refused(client.get("/api/code-agent/git/status",
                       headers=headers))
    refused(client.post("/api/code-agent/git/commit",
                        headers=headers,
                        json={"message": "x",
                              "paths": ["hello.py"]}))
    refused(client.post("/api/code-agent/git/pr",
                        headers=headers, json={"title": "x"}))

    # Project agent tool: blank name plain.
    from backend.auth import tool_owner_id
    from backend.tools.feature_tools import create_project_handler

    token = tool_owner_id.set(data["user"]["id"]
                              if "user" in data else "x")
    try:
        out = asyncio.run(create_project_handler(name=" "))
        _plain(out["error"])
    finally:
        tool_owner_id.reset(token)


def test_docs_current_to_batch114():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "fd73398f0" in text, rel
        assert "31bcd7742" in text, rel  # batch-113 seam, history
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–115 merged" in read("README.md")
    assert "1,549" in read("README.md")
    assert "3,958 commits" in read("ARCHITECTURE.md")
    assert "450,245" in read("ARCHITECTURE.md")
    assert "1,081 B headroom" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,067 tracked" in index and "1,063 tracked" in index
    assert "| `docs/planning/` | 1,016 |" in index
    assert "952 → 956" in index
    assert "940 → 946" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "fd73398f0" in links
    assert "batches 19–126" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
