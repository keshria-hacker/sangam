"""FIX12 hunt — speed / reliability / security (fix round 12, worker C).

Defects fixed here (base 8efc36a0, FIX11 final):
1. PAT execution authority: /tools was session-only but an
   admin-lite PAT could register+self-approve an MCP stdio command,
   install/run/remove skills, decide human approval gates, and
   rewrite tool permissions.
2. Secret scrub: Supabase/Resend/Linear/Notion/Figma/Sentry/Fly/
   Render/Netlify/Cloudflare/Heroku/Discord-mfa/Twitch/Twilio/
   Mailgun prefixes, password hashes, PHPSESSID, npmrc _authToken
   and GCP private_key_id rode through both scrub lists.
3. Motion: engine probes (studio GET + render selection), ffprobe
   and per-step ffmpeg storyboard extraction ran on the event loop.
4. Run-file snapshots hashed + git-probed + re-read whole files on
   the loop (second read unbounded, hash/content could disagree);
   symlink targets skipped the run-total cap; list loaded content.
5. Notebook/eval-suite/dataset deletes loaded every child row whole
   and ORM-deleted per row; artifact retention prune left manifest
   and render-check entries behind forever.
6. Email sync parsed on the loop, selected/flushed per message and
   ORM-deleted attachments; reconcile loaded full bodies.
7. Job recovery loaded every pending/running row whole and updated
   per row.
8. Pack feed file:// read unbounded, non-UTF-8 crashed past the
   handler, deeply-nested JSON raised RecursionError.
9. Security-review scan/PoC/benchmark and the skills filesystem
   endpoints (install/update/remove/verify/scan/checks/recommend/
   stack/registry-audit/docgen/import) ran sync on the loop;
   registry reload cleared the live map in place.

No frontend change: first-load pin re-asserted (fast answers and
mobile protected). Synthetic secrets only; no network.
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import os
import re
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'fix12.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _api_client(tmp_path, monkeypatch):
    from backend.main import create_app
    from fastapi.testclient import TestClient

    _setup_db(tmp_path, monkeypatch)
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="fix12_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _sql_counter():
    from backend.database import get_engine
    from sqlalchemy import event

    counter = {"n": 0, "stmts": []}

    @event.listens_for(get_engine().sync_engine, "before_cursor_execute")
    def _count(_conn, _cursor, statement, *_args):
        counter["n"] += 1
        counter["stmts"].append(statement)

    return counter


async def _uid():
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return (await db.execute(select(User))).scalars().first().id


# --------------------------------------------------------------- 1. PAT

def test_pat_cannot_grant_itself_execution_authority():
    from backend.account_security import pat_allows

    blocked = [
        ("POST", "/api/mcp-servers"),
        ("POST", "/api/mcp-servers/from-catalogue"),
        ("PUT", "/api/mcp-servers/srv1"),
        ("POST", "/api/mcp-servers/srv1/enable"),
        ("DELETE", "/api/mcp-servers/srv1"),
        ("PUT", "/api/permissions/tools/run_bash"),
        ("POST", "/api/agent/approve/appr1"),
        ("POST", "/api/agent/runtime/approvals/appr1/decide"),
        ("POST", "/api/approvals/appr1/decide"),
        ("POST", "/api/approvals/appr1/always"),
        ("POST", "/api/approvals/appr1/answer"),
        ("POST", "/api/voice/approval-decision"),
        ("POST", "/api/media-jobs/job1/approve"),
        ("POST", "/api/security/runs/run1/approve"),
        ("POST", "/api/eval-suites/suite1/approve"),
        ("POST", "/api/skills/install"),
        ("POST", "/api/skills/stack-install"),
        ("POST", "/api/skills/import/install"),
        ("POST", "/api/skills/creator/publish"),
        ("POST", "/api/skills/packs/eng/pin"),
        ("DELETE", "/api/skills/packs/eng/pin"),
        ("POST", "/api/skills/myskill/run"),
        ("POST", "/api/skills/myskill/bootstrap"),
        ("POST", "/api/skills/myskill/update"),
        ("DELETE", "/api/skills/myskill"),
        # Canonical spelling cannot slip the patterns.
        ("POST", "/api/./mcp-servers"),
        ("POST", "/api/v1/mcp-servers"),
    ]
    for method, path in blocked:
        assert not pat_allows(["admin-lite"], method, path), path
        assert not pat_allows(
            ["read", "chat", "admin-lite"], method, path), path

    # Reads and ordinary admin-lite/chat/notify writes still work.
    assert pat_allows(["read"], "GET", "/api/mcp-servers")
    assert pat_allows(["read"], "GET", "/api/skills")
    assert pat_allows(["admin-lite"], "POST", "/api/skills/recommend")
    # P51B20-E: skills/verify is session-only (lockfile hash
    # scan under a mutation spelling), pinned in test_p51b20_e.
    assert not pat_allows(["admin-lite"], "POST", "/api/skills/verify")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(["chat"], "POST", "/api/chat/stream")
    assert pat_allows(["notify"], "POST", "/api/notify")


# ------------------------------------------------------------ 2. scrub

def test_secret_scrub_new_shapes_both_lists():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    samples = [
        "sbp_" + "a" * 40,
        "re_" + "aB1" * 12,
        "lin_api_" + "a" * 40,
        "ntn_" + "1" * 40,
        "figd_" + "aB1-_" * 8,
        "sntrys_eyJ" + "a" * 30,
        "fo1_" + "aB1" * 12,
        "rnd_" + "aB1" * 12,
        "nfp_" + "aB1" * 12,
        "cfat_" + "aB1" * 12,
        "HRKU-" + "01234567-89ab-cdef-0123-456789abcdef",
        "mfa." + "aB1-_" * 12,
        "oauth:" + "a" * 30,
        "SK" + "0123456789abcdef" * 2,
        "key-" + "0123456789abcdef" * 2,
        "$2b$12$" + "aB1./" * 10 + "abc",
        "$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$aGFzaGFzaA",
        "$6$salt$" + "aB1./" * 14,
        "PHPSESSID=" + "aB1" * 8,
        "_authToken=" + "aB1" * 12,
        '"private_key_id": "' + "0123456789abcdef" * 2 + '"',
    ]
    for secret in samples:
        for fn in (redact_secrets, redact_error_message):
            out = fn(f"boom {secret} end")
            assert secret not in out, (fn.__name__, secret, out)
            assert "REDACTED" in out, (fn.__name__, secret, out)
    # Ordinary prose survives.
    assert redact_secrets("api key rotation is scheduled") == \
        "api key rotation is scheduled"
    assert redact_secrets("the re_entry_count is high") == \
        "the re_entry_count is high"


# ----------------------------------------------------------- 3. motion

def test_motion_detect_cache_and_storyboard_off_loop(monkeypatch, tmp_path):
    import backend.motion_explainer as motion

    calls = {"n": 0}

    def fake_probe(argv, timeout=30):
        calls["n"] += 1
        if "sys.version_info" in " ".join(argv):
            return True, "3.12"
        return False, "not installed"

    monkeypatch.setattr(motion, "_run_probe", fake_probe)
    motion._clear_detect_cache()
    try:
        first = motion.detect_engines("/fake/python")
        probes_after_first = calls["n"]
        assert probes_after_first >= 2
        second = motion.detect_engines("/fake/python")
        assert calls["n"] == probes_after_first, "cache did not hit"
        assert first == second
        second["manim_ce"]["available"] = "mutated"
        assert motion.detect_engines("/fake/python")[
            "manim_ce"]["available"] != "mutated"
    finally:
        motion._clear_detect_cache()

    # Storyboard extraction + probe run off the event-loop thread.
    seen_threads = {}
    main_thread = threading.get_ident()

    class StubEngine:
        python_exe = "/fake/python"

        async def render(self, code, scene_class, quality, workdir, timeout):
            video = workdir / "out.mp4"
            video.write_bytes(b"fake")
            return {"video_path": video, "engine": "stub", "log": ""}

    def fake_probe_rendered(path):
        seen_threads["probe"] = threading.get_ident()
        return {"duration_s": 2.0, "width": 640, "height": 360,
                "codec": "h264"}

    def fake_extract(video, t, png):
        seen_threads["extract"] = threading.get_ident()
        png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
                        + (640).to_bytes(4, "big")
                        + (360).to_bytes(4, "big") + b"\x00" * 5)

    monkeypatch.setattr(motion, "_probe_rendered", fake_probe_rendered)
    monkeypatch.setattr(motion, "_extract_frame_at", fake_extract)
    code = ("from manim import Scene\n"
            "class Demo(Scene):\n"
            "    def construct(self):\n"
            "        pass\n")
    rendered = asyncio.run(motion.render_motion_scene(
        code, [{"title": "Open", "t": 0.5}], engine_obj=StubEngine()))
    assert rendered["storyboard"][0]["width"] == 640
    assert seen_threads["probe"] != main_thread
    assert seen_threads["extract"] != main_thread


# --------------------------------------------------------- 4. snapshot

def test_snapshot_caps_symlink_total_and_list_columns(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    workspace = tmp_path / "ws"
    workspace.mkdir()
    big = workspace / "big.bin"
    big.write_bytes(b"x" * (1_048_576 + 10))
    target = workspace / "real.txt"
    target.write_text("hello snapshot", encoding="utf-8")
    link = workspace / "link.txt"
    link.symlink_to(target)

    async def run():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from backend.run_file_snapshots import (
            MAX_RUN_BYTES,
            RunFileSnapshot,
            list_snapshots,
            snapshot_before_edit,
        )

        async with AsyncSessionLocal() as db:
            db.add(User(id="u1", username="u1", password_salt="s",
                        password_hash="h"))
            await db.commit()
            out = await snapshot_before_edit(
                db, run_id="r1", user_id="u1", path="big.bin",
                workspace_root=workspace)
            assert out["too_large"] is True
            assert out["sha256"] == hashlib.sha256(
                b"x" * (1_048_576 + 10)).hexdigest()
            # Pre-fill the run budget, then snapshot through a
            # symlink: the run-total cap must still apply.
            db.add(RunFileSnapshot(
                run_id="r2", user_id="u1", path="seed.bin",
                sha256="0" * 64, existed=True,
                size_bytes=MAX_RUN_BYTES, content=b"y",
                too_large=False, git_head=None))
            await db.commit()
            out2 = await snapshot_before_edit(
                db, run_id="r2", user_id="u1", path="link.txt",
                workspace_root=workspace)
            assert out2["too_large"] is True, out2
            counter = _sql_counter()
            rows = await list_snapshots(db, run_id="r1", user_id="u1")
            assert rows and rows[0]["path"] == "big.bin"
            selects = [s for s in counter["stmts"]
                       if s.strip().upper().startswith("SELECT")]
            assert selects and all(
                "content" not in s for s in selects), selects

    asyncio.run(run())


# ------------------------------------------------------ 5. bulk deletes

def test_bulk_cascade_deletes_and_artifact_prune(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    uid = asyncio.run(_uid())

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.distribution_models import EvalCase, EvalCaseResult, EvalDataset
        from backend.eval_suite_models import (
            EvalSuite,
            EvalSuiteCase,
            EvalSuiteResult,
            EvalSuiteRun,
        )
        from backend.models import (
            Artifact,
            ArtifactKVEntry,
            ArtifactVersion,
            Notebook,
            NotebookNote,
            NotebookSource,
        )

        old = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=200)
        async with AsyncSessionLocal() as db:
            db.add(Notebook(id="nb1", user_id=uid, name="NB"))
            for i in range(30):
                db.add(NotebookNote(
                    id=f"note{i}", notebook_id="nb1", user_id=uid,
                    title=f"n{i}", content="x" * 500))
                db.add(NotebookSource(
                    id=f"src{i}", notebook_id="nb1", user_id=uid,
                    kind="note", ref=f"r{i}"))
            db.add(EvalSuite(id="suite1", user_id=uid, name="S"))
            for i in range(20):
                db.add(EvalSuiteCase(
                    id=f"case{i}", suite_id="suite1", user_id=uid,
                    prompt="p" * 200))
                db.add(EvalSuiteRun(
                    id=f"run{i}", suite_id="suite1", user_id=uid))
                db.add(EvalSuiteResult(
                    id=f"res{i}", run_id=f"run{i}", suite_id="suite1",
                    case_id=f"case{i}", user_id=uid, reply="r" * 200))
            db.add(EvalDataset(id="ds1", user_id=uid, name="D"))
            for i in range(20):
                db.add(EvalCase(
                    id=f"ec{i}", dataset_id="ds1", user_id=uid,
                    prompt="p" * 200, source_kind="chat", source_id="s"))
                db.add(EvalCaseResult(
                    id=f"er{i}", case_id=f"ec{i}", dataset_id="ds1",
                    user_id=uid, model="m", reply="r" * 200))
            for i in range(10):
                db.add(Artifact(
                    id=f"art{i}", user_id=uid, title=f"A{i}",
                    created_at=old, updated_at=old))
                db.add(ArtifactVersion(
                    id=f"ver{i}", artifact_id=f"art{i}", version=1,
                    content="c" * 500))
                db.add(ArtifactKVEntry(
                    id=f"kv{i}", artifact_id=f"art{i}", user_id=uid,
                    key="k", value_json="1", value_bytes=1))
            await db.commit()

    asyncio.run(seed())
    counter = _sql_counter()
    r = client.delete("/api/notebooks/nb1", headers=headers)
    assert r.status_code == 200, r.text
    deletes = [s for s in counter["stmts"]
               if s.strip().upper().startswith("DELETE")]
    assert len(deletes) <= 8, deletes
    # Undo needs a snapshot. Read each child table once, never per row.
    child_selects = [s for s in counter["stmts"]
                     if s.strip().upper().startswith("SELECT")
                     and ("notebook_notes" in s or "notebook_sources" in s)]
    assert len(child_selects) == 2, child_selects
    for table in ("notebook_notes", "notebook_sources"):
        assert sum(table in sql for sql in child_selects) == 1

    counter["stmts"].clear()
    r = client.delete("/api/eval-suites/suite1", headers=headers)
    assert r.status_code == 200, r.text
    deletes = [s for s in counter["stmts"]
               if s.strip().upper().startswith("DELETE")]
    assert len(deletes) <= 8, deletes
    child_selects = [s for s in counter["stmts"]
                     if s.strip().upper().startswith("SELECT")
                     and "eval_suite_results" in s]
    assert not child_selects, child_selects

    r = client.delete(
        "/api/distribution/eval-loop/datasets/ds1", headers=headers)
    assert r.status_code == 200, r.text

    r = client.post("/api/artifacts/retention/prune",
                    json={"days": 90}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["deleted"] == 10

    async def verify_gone():
        from backend.database import AsyncSessionLocal
        from backend.models import Artifact, ArtifactKVEntry, ArtifactVersion
        from sqlalchemy import func, select

        async with AsyncSessionLocal() as db:
            for model in (Artifact, ArtifactVersion, ArtifactKVEntry):
                count = (await db.execute(
                    select(func.count()).select_from(model))).scalar()
                assert count == 0, model

    asyncio.run(verify_gone())


# ------------------------------------------------------------- 6. email

def _raw_message(subject, body="hello", attachment=None):
    lines = [f"Subject: {subject}", "From: a@example.com",
             "To: b@example.com", "MIME-Version: 1.0"]
    if attachment:
        lines += ['Content-Type: multipart/mixed; boundary="BB"', "",
                  "--BB", "Content-Type: text/plain", "", body,
                  "--BB",
                  'Content-Type: text/plain; name="a.txt"',
                  'Content-Disposition: attachment; filename="a.txt"',
                  "", attachment, "--BB--", ""]
    else:
        lines += ["Content-Type: text/plain", "", body, ""]
    return "\r\n".join(lines).encode()


def test_email_upsert_and_reconcile_batched(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)

    async def run():
        from backend.database import AsyncSessionLocal
        from backend.email_inbox import _reconcile_deletions, _upsert_messages
        from backend.email_models import EmailAccount, EmailAttachment, EmailMessageRow
        from backend.models import User
        from sqlalchemy import func, select

        async with AsyncSessionLocal() as db:
            db.add(User(id="u1", username="u1", password_salt="s",
                        password_hash="h"))
            await db.flush()
            acct = EmailAccount(
                id="acct1", user_id="u1", email_address="b@example.com",
                username="b", password_encrypted=b"x",
                imap_host="imap.example.com")
            db.add(acct)
            await db.commit()

            items = [{"folder": "INBOX", "uid": i, "seen": False,
                      "flagged": False,
                      "raw": _raw_message(f"s{i}", attachment="data")}
                     for i in range(30)]
            counter = _sql_counter()
            created, updated, skipped = await _upsert_messages(
                db, acct, items)
            await db.commit()
            assert (created, updated, skipped) == (30, 0, 0)
            # Was ~2 statements per message; batched now.
            assert counter["n"] <= 12, counter["stmts"]

            # Re-sync updates in place and replaces attachments.
            items2 = [{"folder": "INBOX", "uid": i, "seen": True,
                       "flagged": False,
                       "raw": _raw_message(f"s{i} v2")}
                      for i in range(30)]
            created, updated, skipped = await _upsert_messages(
                db, acct, items2)
            await db.commit()
            assert (created, updated, skipped) == (0, 30, 0)
            att_count = (await db.execute(select(func.count()).select_from(
                EmailAttachment))).scalar()
            assert att_count == 0
            subjects = (await db.execute(select(
                EmailMessageRow.subject))).scalars().all()
            assert all(s.endswith("v2") for s in subjects)

            removed = await _reconcile_deletions(
                db, acct, {"INBOX": list(range(10))})
            await db.commit()
            assert removed == 20
            left = (await db.execute(select(func.count()).select_from(
                EmailMessageRow))).scalar()
            assert left == 10

    asyncio.run(run())


# ------------------------------------------------------- 7. job recovery

def test_job_recovery_batched_light(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)

    async def run():
        from backend.crawl_models import CrawlJob
        from backend.database import AsyncSessionLocal
        from backend.job_recovery import reconcile_stale_jobs
        from backend.models import MediaJob, User
        from sqlalchemy import select

        stale = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=30)
        fresh = datetime.now(UTC).replace(tzinfo=None)
        async with AsyncSessionLocal() as db:
            db.add(User(id="u1", username="u1", password_salt="s",
                        password_hash="h"))
            await db.flush()
            for i in range(20):
                db.add(MediaJob(
                    id=f"mj{i}", user_id="u1", kind="tts",
                    status="running", input_json="x" * 2000,
                    created_at=stale, updated_at=stale))
                db.add(CrawlJob(
                    id=f"cj{i}", user_id="u1",
                    seed_url="https://example.com", status="running",
                    created_at=stale))
            db.add(MediaJob(
                id="mj-fresh", user_id="u1", kind="tts", status="running",
                created_at=fresh, updated_at=fresh))
            db.add(MediaJob(
                id="mj-wait", user_id="u1", kind="tts",
                status="awaiting_approval",
                created_at=stale, updated_at=stale))
            await db.commit()
            counter = _sql_counter()
            settled = await reconcile_stale_jobs(db)
            assert settled == 40, settled
            updates = [s for s in counter["stmts"]
                       if s.strip().upper().startswith("UPDATE")]
            assert len(updates) <= 6, updates
            selects = [s for s in counter["stmts"]
                       if s.strip().upper().startswith("SELECT")]
            assert all("input_json" not in s for s in selects), selects
            rows = {r.id: r.status for r in (await db.execute(
                select(MediaJob))).scalars().all()}
            assert rows["mj-fresh"] == "running"
            assert rows["mj-wait"] == "awaiting_approval"
            assert rows["mj0"] == "failed"

    asyncio.run(run())


# ---------------------------------------------------------- 8. pack feed

def test_pack_feed_file_cap_and_malformed(tmp_path):
    import pytest
    from backend.pack_updates import MAX_FEED_BYTES, fetch_feed

    big = tmp_path / "big.json"
    big.write_bytes(b"{" + b" " * (MAX_FEED_BYTES + 10))
    with pytest.raises(RuntimeError, match="too large"):
        fetch_feed(f"file://{big}")

    bad = tmp_path / "bad.json"
    bad.write_bytes(b"\xff\xfe{}")
    with pytest.raises(RuntimeError, match="cannot read"):
        fetch_feed(f"file://{bad}")

    nested = tmp_path / "nested.json"
    nested.write_text("[" * 100000 + "]" * 100000, encoding="utf-8")
    with pytest.raises(ValueError, match="not valid JSON"):
        fetch_feed(f"file://{nested}")


# ---------------------------------------------- 9. off-loop heavy routes

def test_security_review_and_skills_scan_off_loop(monkeypatch, tmp_path):
    import backend.api_routes.security_review_routes as review
    import backend.api_routes.skills_v2_routes as skills_routes

    main_thread = threading.get_ident()
    seen = {}

    def fake_scan(code, language=None, filename=None):
        seen["scan"] = threading.get_ident()
        return {"findings": []}

    monkeypatch.setattr(review, "scan_code", fake_scan)
    out = asyncio.run(review.scan_code_review(
        review.ScanIn(code="x = 1"),
        request=SimpleNamespace(
            state=SimpleNamespace(auth_kind="session")),
        user=SimpleNamespace(id="u1")))
    assert out == {"findings": []}
    assert seen["scan"] != main_thread

    def fake_verify():
        seen["verify"] = threading.get_ident()
        return []

    monkeypatch.setattr(skills_routes, "verify_lock", fake_verify)
    out = asyncio.run(skills_routes.verify_skills_endpoint())
    assert out == {"skills": []}
    assert seen["verify"] != main_thread


def test_registry_reload_swaps_map(tmp_path):
    from backend.skills.registry import SkillRegistry

    root = tmp_path / "skills"
    one = root / "one"
    one.mkdir(parents=True)
    (one / "SKILL.md").write_text(
        "---\nname: one\ndescription: first skill\n---\nbody\n",
        encoding="utf-8")
    registry = SkillRegistry(skills_root=root)
    old_map = registry.skills
    assert set(old_map) == {"one"}
    two = root / "two"
    two.mkdir()
    (two / "SKILL.md").write_text(
        "---\nname: two\ndescription: second skill\n---\nbody\n",
        encoding="utf-8")
    registry.reload()
    assert set(registry.skills) == {"one", "two"}
    # The old map was never cleared under concurrent readers.
    assert set(old_map) == {"one"}
    assert registry.skills is not old_map


# ------------------------------------------------- first load (protect)

def test_first_load_pin_unchanged():
    """No frontend change in this round: fast answers + mobile
    first load stay at the FIX11 measured pin (budget 455,000)."""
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
    files = list(seen) + [_FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    # 452,866 at P51B94-G, within durable 455,000 budget;
    # pin the budget invariant, as P51B89-A/P51B93-G did.
    assert source_gz <= 455_000, source_gz
