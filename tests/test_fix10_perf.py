"""FIX10 hunt — speed / reliability / data (fix round 10, worker C).

Measured before (base c4c26455): first load 453,363 B gz source
(budget 455,000) with shared/surface.js eager via tabs.js though
it is only needed when a non-chat tab mounts; .gitattributes left
.webp/.ttf (95 tracked files) to git's binary sniffing and .sh
unpinned (CRLF checkout breaks bash/WSL); json_store's
cross-process lock silently vanished on Windows (no fcntl);
start.py truncated .env in place to add MASTER_KEY (crash/full
disk destroys the only copy), crashed on a cp1252 "ANSI" .env and
on a torn requirements marker, and read a shadowed empty
MASTER_KEY= line as "key present"; media sidecar claims were
read-check-replace with no serialisation (two concurrent claims
both won) and read sidecars unbounded; dataset build cost ~3-4
queries per rated reply/annotation; chat fork tree cost one
query per ancestor + one per depth with full Chat rows; the
automation file check, avatar serve/upload, About changelog/doc,
write_file/edit_file (unbounded read) and workflow file nodes
did their file IO on the event loop.
"""
from __future__ import annotations

import asyncio
import gzip
import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'fix10.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="fix10_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _counter():
    from backend.database import get_engine
    from sqlalchemy import event

    counter = {"n": 0}

    @event.listens_for(get_engine().sync_engine, "before_cursor_execute")
    def _count(*_args):
        counter["n"] += 1

    return counter


async def _user_id():
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return (await db.execute(select(User))).scalars().first().id


# ---------------------------------------------------------- .gitattributes

def test_gitattributes_pins_eol_and_binary():
    """The CRLF phantom that blocked the owner's pull: every type
    whose bytes/line-endings matter is pinned, not sniffed."""
    out = subprocess.run(
        ["git", "check-attr", "text", "eol", "binary", "--",
         "start.bat", "start.sh", "scripts/quality.ps1",
         "mainfiles/frontend/assets/welcome/god-durga-320.webp",
         "mainfiles/frontend/assets/fonts/Inter-latin.ttf",
         "x.svg", "x.pdf", "x.mp4"],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    if out.returncode != 0:
        # Isolated test copies have no .git; pin the file content then.
        ga = (_ROOT / ".gitattributes").read_text(encoding="utf-8")
        for needle in ("*.bat", "*.sh", "*.ps1", "*.webp", "*.ttf"):
            assert needle in ga, needle
        return
    attrs = {}
    for line in out.stdout.splitlines():
        path, attr, value = line.split(": ", 2)
        attrs.setdefault(path, {})[attr] = value
    assert attrs["start.bat"]["eol"] == "crlf"
    assert attrs["scripts/quality.ps1"]["eol"] == "crlf"
    assert attrs["start.sh"]["eol"] == "lf"
    assert attrs["x.svg"]["eol"] == "lf"
    for binary in (
            "mainfiles/frontend/assets/welcome/god-durga-320.webp",
            "mainfiles/frontend/assets/fonts/Inter-latin.ttf",
            "x.pdf", "x.mp4"):
        assert attrs[binary]["binary"] == "set", binary
        assert attrs[binary]["text"] == "unset", binary


# ------------------------------------------------------------- first load

def _first_load_files() -> list[Path]:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen: set[Path] = set()
    stack = [_FRONTEND / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    return list(seen) + [_FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]


def test_first_load_excludes_surface_layer():
    """surface.js (7,737 B gz) was eager via tabs.js although it
    only runs when a non-chat tab mounts. It now dynamic-imports
    in parallel with the tab renderer and is awaited before the
    render, so composition still precedes paint."""
    files = _first_load_files()
    assert "surface.js" not in {p.name for p in files}
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    # 453,363 before; budget 455,000 unchanged. The round-10
    # measured pin (447,214) is superseded by later features
    # landed within budget (452,866 at P51B93-G); pin the
    # durable budget invariant, as P51B89-A did for its 17.
    assert source_gz <= 455_000, source_gz
    tabs = (_FRONTEND / "js/features/tabs/tabs.js").read_text(
        encoding="utf-8")
    assert "import('../../shared/surface.js')" in tabs
    # Observer installed before the render mutations.
    assert tabs.index("await surfaceReady") < tabs.index(
        "const dispose = await render(container, options)")


# ------------------------------------------------- json_store Windows lock

def test_json_store_windows_lock_path(tmp_path, monkeypatch):
    """Windows has no fcntl: the cross-process lock must use
    msvcrt.locking there instead of silently disappearing."""
    from backend import json_store

    calls = []
    fake_msvcrt = SimpleNamespace(
        LK_LOCK=1, LK_UNLCK=2,
        locking=lambda fd, mode, n: calls.append((mode, n)))
    monkeypatch.setattr(json_store, "fcntl", None)
    monkeypatch.setattr(json_store, "msvcrt", fake_msvcrt)
    store = tmp_path / "store.json"
    data, result = json_store.atomic_update(
        store, lambda cur: ({"n": (cur or {}).get("n", 0) + 1}, "ok"),
        default={})
    assert (data, result) == ({"n": 1}, "ok")
    assert json.loads(store.read_text(encoding="utf-8")) == {"n": 1}
    assert calls == [(1, 1), (2, 1)]  # LK_LOCK then LK_UNLCK


# ---------------------------------------------------------------- start.py

def _load_start():
    spec = importlib.util.spec_from_file_location(
        "sangam_start_fix10", _ROOT / "start.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_start_env_cp1252_rescue_and_shadowed_key(tmp_path, monkeypatch):
    start = _load_start()
    env = tmp_path / ".env"
    monkeypatch.setattr(start, "ENV_FILE", env)
    monkeypatch.setattr(start, "ENV_EXAMPLE", tmp_path / ".env.example")
    monkeypatch.delenv("MASTER_KEY", raising=False)

    # Notepad "ANSI" save: cp1252 bytes, real key. Used to crash
    # the launcher (and would crash the backend dotenv read).
    env.write_bytes(
        "# café keys\r\nMASTER_KEY=realkey123\r\n".encode("cp1252"))
    start.ensure_env_file()
    text = env.read_text(encoding="utf-8")  # transcoded, no crash
    assert "MASTER_KEY=realkey123" in text
    assert "café" in text

    # A real key shadowed by a later empty line reads as empty in
    # dotenv; the empty line is dropped, the real key kept.
    env.write_text("MASTER_KEY=realkey123\nMASTER_KEY=\n",
                   encoding="utf-8")
    start.ensure_env_file()
    assert env.read_text(encoding="utf-8") == "MASTER_KEY=realkey123\n"

    # export / spaced shapes dotenv accepts are recognised; the
    # file is left untouched.
    env.write_text("export MASTER_KEY = spacedkey\n", encoding="utf-8")
    start.ensure_env_file()
    assert env.read_text(encoding="utf-8") == \
        "export MASTER_KEY = spacedkey\n"

    # No key anywhere: one is generated into the empty line.
    env.write_text("OTHER=1\nMASTER_KEY=\n", encoding="utf-8")
    start.ensure_env_file()
    lines = env.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "OTHER=1"
    assert lines[1].startswith("MASTER_KEY=") and len(lines[1]) > 30


def test_start_atomic_write_failure_keeps_original(tmp_path, monkeypatch):
    start = _load_start()
    env = tmp_path / ".env"
    env.write_text("MASTER_KEY=keepme\n", encoding="utf-8")

    def boom(*_args):
        raise OSError("disk full")

    monkeypatch.setattr(start.os, "replace", boom)
    try:
        start._atomic_write_text(env, "MASTER_KEY=new\n")
        raise AssertionError("expected OSError")
    except OSError:
        pass
    # The only copy of the key survives a failed write, and no
    # tmp litter is left behind.
    assert env.read_text(encoding="utf-8") == "MASTER_KEY=keepme\n"
    assert [p.name for p in tmp_path.iterdir()] == [".env"]


def test_start_torn_marker_reinstalls_not_crashes(tmp_path, monkeypatch):
    start = _load_start()
    req = tmp_path / "requirements.txt"
    req.write_text("fastapi\n", encoding="utf-8")
    marker = tmp_path / "venv" / ".requirements.sha256"
    marker.parent.mkdir()
    marker.write_bytes(b"\xff\xfe torn")
    monkeypatch.setattr(start, "REQ_FILE", req)
    monkeypatch.setattr(start, "REQUIREMENTS_MARKER", marker)
    runs = []
    monkeypatch.setattr(
        start.subprocess, "run",
        lambda *a, **k: runs.append(a[0]) or SimpleNamespace())
    start.install_requirements("python")
    assert len(runs) == 2  # pip upgrade + install, no crash
    import hashlib
    assert marker.read_text(encoding="utf-8") == \
        hashlib.sha256(b"fastapi\n").hexdigest()


# ------------------------------------------------------ media claim race

class _FakeDb:
    def __init__(self):
        self.added = []

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        pass

    async def commit(self):
        pass

    async def rollback(self):
        pass


def test_media_claim_race_single_winner(tmp_path, monkeypatch):
    from backend import media_ownership
    from backend.config import settings

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    media_dir = tmp_path / "media"
    media_dir.mkdir()
    sidecar = media_dir / "abcdef012345.json"
    sidecar.write_text(json.dumps(
        {"id": "abcdef012345", "filename": "x.png"}), encoding="utf-8")

    async def race():
        db_a, db_b = _FakeDb(), _FakeDb()
        results = await asyncio.gather(
            media_ownership.claim_media_sidecar(
                db_a, "abcdef012345", "user-a"),
            media_ownership.claim_media_sidecar(
                db_b, "abcdef012345", "user-b"))
        return results, db_a, db_b

    results, db_a, db_b = asyncio.run(race())
    winners = [r for r in results if r is not None]
    assert len(winners) == 1, results
    owner = json.loads(sidecar.read_text(encoding="utf-8"))["owner_id"]
    assert owner == winners[0]["owner_id"]
    # Exactly one audit row across both attempts.
    assert len(db_a.added) + len(db_b.added) == 1
    # The loser re-claiming still loses; the winner re-claims as
    # a no-op (legacy False).
    again = asyncio.run(media_ownership.claim_media_sidecar(
        _FakeDb(), "abcdef012345",
        "user-b" if owner == "user-a" else "user-a"))
    assert again is None
    noop = asyncio.run(media_ownership.claim_media_sidecar(
        _FakeDb(), "abcdef012345", owner))
    assert noop == {"media_id": "abcdef012345", "owner_id": owner,
                    "legacy": False}


def test_sidecar_read_bounded_and_recursion_safe(tmp_path, monkeypatch):
    from backend import media_ownership
    from backend.config import settings

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    media_dir = tmp_path / "media"
    media_dir.mkdir()
    big = media_dir / "abcdef012346.json"
    big.write_bytes(b'{"x": "' + b"a" * (2 * 1024 * 1024) + b'"}')
    assert media_ownership.get_sidecar_record("abcdef012346") is None
    nested = media_dir / "abcdef012347.json"
    nested.write_text("[" * 5000 + "]" * 5000, encoding="utf-8")
    assert media_ownership.get_sidecar_record("abcdef012347") is None


# --------------------------------------------------- event-loop file IO

def test_automation_file_check(tmp_path, monkeypatch):
    from backend.automations import _check_value
    from backend.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    (tmp_path / "watch.txt").write_text("hello", encoding="utf-8")
    value = asyncio.run(_check_value(
        SimpleNamespace(user_id="u1"), None,
        {"kind": "file", "path": "watch.txt"}))
    assert value == "hello"
    (tmp_path / "big.txt").write_bytes(b"x" * (2 * 1024 * 1024 + 1))
    try:
        asyncio.run(_check_value(
            SimpleNamespace(user_id="u1"), None,
            {"kind": "file", "path": "big.txt"}))
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        assert "2 MB" in str(exc)


def test_edit_file_size_cap_and_roundtrip(tmp_path, monkeypatch):
    from backend.tools import builtin

    monkeypatch.setattr(builtin, "_get_workspace_root", lambda: tmp_path)
    small = tmp_path / "a.txt"
    small.write_text("one two", encoding="utf-8")
    result = asyncio.run(
        builtin.edit_file_handler("a.txt", "two", "three"))
    assert result["ok"] and small.read_text(encoding="utf-8") == "one three"

    big = tmp_path / "big.log"
    with big.open("wb") as fh:
        fh.truncate(17 * 1024 * 1024)
    result = asyncio.run(
        builtin.edit_file_handler("big.log", "x", "y"))
    assert "too large" in result["error"]

    result = asyncio.run(
        builtin.write_file_handler("b.txt", "written"))
    assert result["ok"]
    assert (tmp_path / "b.txt").read_text(encoding="utf-8") == "written"


def test_workflow_file_nodes(tmp_path, monkeypatch):
    from backend import workflows
    from backend.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    node = {"id": "w", "type": "file_write",
            "config": {"path": "out.txt", "content": "data"}}
    first = asyncio.run(workflows._run_node(node, {}, {}))
    assert first == {"path": "out.txt", "bytes": 4}
    second = asyncio.run(workflows._run_node(node, {}, {}))
    assert second["deduplicated"] is True
    read = asyncio.run(workflows._run_node(
        {"id": "r", "type": "file_read",
         "config": {"path": "out.txt"}}, {}, {}))
    assert read["content"] == "data" and read["truncated"] is False


def test_about_changelog_cache(tmp_path, monkeypatch):
    from backend.api_routes import providers_routes

    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## v2\nnew stuff\n\n## v1\nold\n",
        encoding="utf-8")
    monkeypatch.setattr(providers_routes, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(providers_routes, "_changelog_cache", None)
    first = providers_routes._read_changelog_entries()
    assert [e["title"] for e in first] == ["v2", "v1"]
    # Unchanged file: same cached object, no re-read/re-parse.
    assert providers_routes._read_changelog_entries() is first
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## v3\neven newer things here\n",
        encoding="utf-8")
    refreshed = providers_routes._read_changelog_entries()
    assert [e["title"] for e in refreshed] == ["v3"]


def test_avatar_roundtrip(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    up = client.post(
        "/api/user/profile/avatar", headers=headers,
        files={"file": ("a.png", png, "image/png")})
    assert up.status_code == 200, up.text
    got = client.get("/api/user/profile/avatar", headers=headers)
    assert got.status_code == 200
    assert got.content == png
    assert got.headers["content-type"].startswith("image/png")
    assert "no-store" in got.headers["cache-control"]


# ------------------------------------------------------------ dataset N+1

def test_dataset_build_batched(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.models import (
            Chat,
            Message,
            RunAnnotation,
            WorkbenchRun,
        )

        uid = await _user_id()
        base = datetime(2026, 1, 1)
        async with AsyncSessionLocal() as db:
            from backend.models import User
            db.add(User(id="otheruser001", username="other_fix10",
                        password_salt="x", password_hash="x"))
            await db.flush()
            db.add(Chat(id="chatfix10001", title="t", owner_id=uid))
            db.add(Chat(id="chatfix10002", title="foreign",
                        owner_id="otheruser001"))
            for i in range(30):
                db.add(Message(
                    id=f"user{i:08d}", chat_id="chatfix10001",
                    role="user", content=f"prompt {i}",
                    created_at=base + timedelta(minutes=2 * i)))
                db.add(Message(
                    id=f"asst{i:08d}", chat_id="chatfix10001",
                    role="assistant", content=f"reply {i}",
                    feedback="up",
                    created_at=base + timedelta(minutes=2 * i + 1)))
                db.add(RunAnnotation(
                    id=f"ann{i:09d}", user_id=uid,
                    target_type="workbench_run",
                    target_id=f"run{i:09d}", model="m1", rating=1,
                    note=""))
                db.add(WorkbenchRun(
                    id=f"run{i:09d}", user_id=uid,
                    prompt_text=f"wb prompt {i}",
                    results_json=json.dumps(
                        [{"model": "m1", "output": f"wb out {i}"}])))
            # Foreign chat turn annotation: must be excluded.
            db.add(Message(
                id="asstforeign1", chat_id="chatfix10002",
                role="assistant", content="foreign reply",
                created_at=base))
            db.add(RunAnnotation(
                id="annforeign01", user_id=uid,
                target_type="chat_turn", target_id="asstforeign1",
                model="", rating=1, note=""))
            # Rated reply whose five newest user messages are empty:
            # no prompt (the five-row window rule is preserved).
            db.add(Chat(id="chatfix10003", title="empty", owner_id=uid))
            db.add(Message(
                id="userempty001", chat_id="chatfix10003", role="user",
                content="real prompt", created_at=base))
            for i in range(5):
                db.add(Message(
                    id=f"userblank{i:03d}", chat_id="chatfix10003",
                    role="user", content="   ",
                    created_at=base + timedelta(minutes=i + 1)))
            db.add(Message(
                id="asstempty001", chat_id="chatfix10003",
                role="assistant", content="reply", feedback="up",
                created_at=base + timedelta(minutes=10)))
            await db.commit()
        return uid

    asyncio.run(seed())
    counter = _counter()
    counter["n"] = 0
    r = client.post(
        "/api/distribution/eval-loop/datasets",
        json={"name": "fix10", "limit": 100,
              "idempotency_key": "fix10-dataset-1"},
        headers=headers)
    assert r.status_code == 201, r.text
    dataset = r.json()["dataset"]
    # 30 feedback + 30 workbench; foreign + empty-window excluded.
    assert dataset["case_count"] == 60, dataset
    assert dataset["source"]["skipped_no_prompt"] == 1
    # Was ~30 prompt queries + 30 run gets + annotation lookups.
    assert counter["n"] <= 20, counter["n"]


# ------------------------------------------------------------- chat tree

def test_chat_tree_cte_batched_and_semantics(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.models import Chat

        uid = await _user_id()
        base = datetime(2026, 1, 1)
        async with AsyncSessionLocal() as db:
            from backend.models import User
            db.add(User(id="otheruser001", username="other_fix10",
                        password_salt="x", password_hash="x"))
            await db.flush()
            parent = None
            for i in range(30):
                cid = f"tree{i:08d}"
                db.add(Chat(
                    id=cid, title=f"n{i}", owner_id=uid,
                    parent_chat_id=parent,
                    created_at=base + timedelta(minutes=i),
                    updated_at=base + timedelta(minutes=i)))
                parent = cid
            # A branch off the middle, and a foreign child that
            # must not appear.
            db.add(Chat(id="treebranch01", title="branch",
                        owner_id=uid, parent_chat_id="tree00000010",
                        created_at=base, updated_at=base))
            db.add(Chat(id="treeforeign1", title="foreign",
                        owner_id="otheruser001",
                        parent_chat_id="tree00000010",
                        created_at=base, updated_at=base))
            # Invisible parent ends the ancestor walk.
            db.add(Chat(id="treehidden01", title="hidden",
                        owner_id="otheruser001",
                        created_at=base, updated_at=base))
            db.add(Chat(id="treeorphan01", title="orphan",
                        owner_id=uid, parent_chat_id="treehidden01",
                        created_at=base, updated_at=base))
            await db.commit()
        return uid

    asyncio.run(seed())
    counter = _counter()
    counter["n"] = 0
    r = client.get("/api/chats/tree00000029/tree", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["root_id"] == "tree00000000"
    assert len(body["ancestors"]) == 29
    assert body["ancestors"][0]["id"] == "tree00000000"
    assert body["ancestors"][-1]["id"] == "tree00000028"
    ids = [n["id"] for n in body["nodes"]]
    assert len(ids) == 31  # chain + branch, foreign excluded
    assert "treeforeign1" not in ids
    depths = {n["id"]: n["depth"] for n in body["nodes"]}
    assert depths["tree00000029"] == 29
    assert depths["treebranch01"] == 11
    # Auth + visible chat + 2 CTEs, not ~60 walk queries.
    assert counter["n"] <= 8, counter["n"]

    r = client.get("/api/chats/treeorphan01/tree", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["root_id"] == "treeorphan01"
    assert body["ancestors"] == []
    assert [n["id"] for n in body["nodes"]] == ["treeorphan01"]


def test_chat_tree_cycle_safe(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.models import Chat
        from sqlalchemy import update

        uid = await _user_id()
        async with AsyncSessionLocal() as db:
            db.add(Chat(id="treecycle001", title="a", owner_id=uid))
            db.add(Chat(id="treecycle002", title="b", owner_id=uid,
                        parent_chat_id="treecycle001"))
            await db.commit()
            await db.execute(
                update(Chat).where(Chat.id == "treecycle001")
                .values(parent_chat_id="treecycle002"))
            await db.commit()

    asyncio.run(seed())
    r = client.get("/api/chats/treecycle001/tree", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert {n["id"] for n in body["nodes"]} == {
        "treecycle001", "treecycle002"}
