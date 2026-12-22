"""P39-AUTO-AGENT: image vary/upscale/inpaint/outpaint/remove-bg/
edit/generate/rerun/vary-media exactly-once (the P38 leftover).

Image-prompt/describe/caption were claimed in P38; their siblings
still spent an engine call (or saved a duplicate attachment) per
retry: ImageOpIn already carried an idempotency key the vary/
upscale/inpaint/outpaint/remove-background routes ignored, and
generate/edit/rerun/vary-media had no key at all. A replay returns
the ORIGINAL attachment (secret-scrubbed), never a second spend;
budget/corrupt-cap and pre-effect refusals burn no intent; local
fallbacks (Pillow upscale/remove-bg, instruction edit) claim
without a budget reservation so a corrupt cap never blocks free
local work. Compare/analyze stay deterministic and unclaimed.
Email still has NO agent send tool; nothing auto-activates.
"""
from __future__ import annotations

import asyncio
import base64
import os
import struct
import sys
import threading
import zlib
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_LEAK = "access_key=leak-39"


def _run(coro):
    return asyncio.run(coro)


def _db_client(tmp_path, monkeypatch, db_name):
    import backend.calendar_events  # noqa: F401
    import backend.distribution  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.models  # noqa: F401
    import backend.quick_notes  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "ws")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(settings, "FEATURE_IMAGE_GEN", True)
    (tmp_path / "ws").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p39user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _user_id(username="p39user"):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    return _run(_probe())


def _cap(user_id, value):
    """value: None deletes, int sets cap, str corrupts the cap row."""
    from backend.run_guardrails import RunBudget

    async def _apply():
        from backend.database import AsyncSessionLocal
        from sqlalchemy import delete, text

        async with AsyncSessionLocal() as db:
            if value is None:
                await db.execute(delete(RunBudget).where(
                    RunBudget.id == "bud-p39"))
            elif await db.get(RunBudget, "bud-p39") is None:
                db.add(RunBudget(id="bud-p39", user_id=user_id,
                                 scope="global", scope_id="",
                                 token_cap=1, hard_stop=True))
                if isinstance(value, str):
                    await db.flush()
                    await db.execute(text(
                        "UPDATE run_budgets SET token_cap=:v "
                        "WHERE id='bud-p39'"), {"v": value})
            else:
                await db.execute(text(
                    "UPDATE run_budgets SET token_cap=:v "
                    "WHERE id='bud-p39'"), {"v": value})
            await db.commit()

    _run(_apply())


def _tiny_png_b64():
    def chunk(kind, data):
        raw = kind + data
        return (struct.pack(">I", len(data)) + raw
                + struct.pack(">I", zlib.crc32(raw) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\x00\x00\x00\xff\x00"
                         b"\x00\x00\x00\xff\xff\xff\xff")
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", idat) + chunk(b"IEND", b""))
    return base64.b64encode(png).decode()


class _Engine:
    """Fake image engine recording every spend leg."""
    name = "fake"

    def __init__(self, calls, delay=0.0, fail=False):
        self.calls = calls
        self.delay = delay
        self.fail = fail

    def _spend(self, leg, _image_bytes):
        import time

        from backend.image_gen.engines import GeneratedImage

        self.calls.append(leg)
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise RuntimeError(f"engine blew up {_LEAK}")
        return [GeneratedImage(data=base64.b64decode(_tiny_png_b64()),
                               mime_type="image/png")]

    def variations(self, image_bytes):
        return self._spend("vary", image_bytes)

    def edits(self, image_bytes, prompt, _mask_bytes=None):
        return self._spend(f"edits:{prompt}", image_bytes)

    def upscale(self, image_bytes, _factor):
        return self._spend("upscale", image_bytes)

    def remove_background(self, image_bytes):
        return self._spend("remove-bg", image_bytes)


def _install_engine(monkeypatch, calls, **kwargs):
    from backend import image_ops

    engine = _Engine(calls, **kwargs)
    monkeypatch.setattr(image_ops, "get_engine", lambda: engine)
    return engine


# ------------------------------------------------------------ engine ops

def test_vary_inpaint_outpaint_run_once_scrubbed(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p39ops.db")
    headers, _ = _auth(client)
    calls = []
    _install_engine(monkeypatch, calls)
    png = _tiny_png_b64()

    body = {"image_b64": png, "strength": "strong",
            "idempotency_key": "vary-1"}
    first = client.post("/api/image/vary", headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    again = client.post("/api/image/vary", headers=headers, json=body)
    assert again.json()["deduplicated"] is True
    assert "not run again" in again.text
    assert again.json()["images"][0]["id"] == \
        first.json()["images"][0]["id"]  # no duplicate attachment
    assert calls == ["vary"]  # engine spent once

    for action in ("inpaint", "outpaint"):
        body = {"image_b64": png, "mask_b64": png,
                "prompt": f"paint a door {_LEAK}",
                "idempotency_key": f"{action}-1"}
        first = client.post(f"/api/image/{action}",
                            headers=headers, json=body)
        assert first.status_code == 200, first.text
        assert first.json()["deduplicated"] is False
        # Recipe prompt scrubbed before storage/return.
        assert "leak-39" not in first.text
        again = client.post(f"/api/image/{action}",
                            headers=headers, json=body)
        assert again.json()["deduplicated"] is True
        assert again.json()["images"][0]["id"] == \
            first.json()["images"][0]["id"]
        assert "leak-39" not in again.text
    # Each op spent exactly once (the user's prompt goes to their
    # engine as typed; only durable records are scrubbed).
    assert [c for c in calls if c.startswith("edits:")] == \
        [f"edits:paint a door {_LEAK}"] * 2


def test_upscale_remove_bg_engine_once_local_claim_only(
        tmp_path, monkeypatch, real_pil):
    client = _db_client(tmp_path, monkeypatch, "p39up.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    calls = []
    _install_engine(monkeypatch, calls)
    png = _tiny_png_b64()
    for action, key in (("upscale", "up-1"),
                        ("remove-background", "bg-1")):
        body = {"image_b64": png, "idempotency_key": key}
        first = client.post(f"/api/image/{action}",
                            headers=headers, json=body)
        assert first.status_code == 200, first.text
        assert first.json()["deduplicated"] is False
        again = client.post(f"/api/image/{action}",
                            headers=headers, json=body)
        assert again.json()["deduplicated"] is True
        assert again.json()["images"][0]["id"] == \
            first.json()["images"][0]["id"]
    assert calls == ["upscale", "remove-bg"]

    # Local fallbacks: bare engine -> Pillow upscale; no engine ->
    # local remove-bg. A corrupt global cap must not block free
    # local work, but the claim still dedupes the attachment.
    from backend import image_ops

    class _Bare:
        name = "bare"

    monkeypatch.setattr(image_ops, "get_engine", _Bare)
    _cap(user_id, "many")
    body = {"image_b64": png, "factor": 2.0, "idempotency_key": "up-2"}
    first = client.post("/api/image/upscale", headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert "local resize" in first.json()["method"]
    again = client.post("/api/image/upscale", headers=headers, json=body)
    assert again.json()["deduplicated"] is True
    assert again.json()["images"][0]["id"] == \
        first.json()["images"][0]["id"]

    monkeypatch.setattr(image_ops, "get_engine", lambda: None)
    body = {"image_b64": png, "idempotency_key": "bg-2"}
    first = client.post("/api/image/remove-background",
                        headers=headers, json=body)
    assert first.status_code == 200, first.text
    again = client.post("/api/image/remove-background",
                        headers=headers, json=body)
    assert again.json()["deduplicated"] is True
    _cap(user_id, None)


def test_budget_corrupt_and_preeffect_burn_no_intent(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p39cap.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    calls = []
    _install_engine(monkeypatch, calls)
    png = _tiny_png_b64()
    body = {"image_b64": png, "idempotency_key": "vary-cap"}
    _cap(user_id, 1)
    refused = client.post("/api/image/vary", headers=headers, json=body)
    assert refused.status_code == 429, refused.text
    _cap(user_id, "many")  # corrupt cap fails closed
    corrupt = client.post("/api/image/vary", headers=headers, json=body)
    assert corrupt.status_code == 429, corrupt.text
    assert calls == []
    _cap(user_id, None)
    first = client.post("/api/image/vary", headers=headers, json=body)
    assert first.status_code == 200, first.text  # intent not burned
    assert calls == ["vary"]

    # Pre-effect refusals burn no intent: unsupported op, no mask,
    # bad mask, missing prompt.
    from backend import image_ops

    class _Bare:
        name = "bare"

    monkeypatch.setattr(image_ops, "get_engine", _Bare)
    body = {"image_b64": png, "idempotency_key": "vary-bare"}
    refused = client.post("/api/image/vary", headers=headers, json=body)
    assert refused.status_code == 422, refused.text
    _install_engine(monkeypatch, calls)
    first = client.post("/api/image/vary", headers=headers, json=body)
    assert first.status_code == 200, first.text

    body = {"image_b64": png, "prompt": "door",
            "idempotency_key": "inp-1"}
    refused = client.post("/api/image/inpaint", headers=headers,
                          json=body)
    assert refused.status_code == 422, refused.text  # mask required
    body["mask_b64"] = "!!!not-base64!!!"
    refused = client.post("/api/image/inpaint", headers=headers,
                          json=body)
    assert refused.status_code == 422, refused.text
    body["mask_b64"] = png
    first = client.post("/api/image/inpaint", headers=headers, json=body)
    assert first.status_code == 200, first.text


def test_concurrent_vary_spends_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p39conc.db")
    headers, _ = _auth(client)
    calls = []
    _install_engine(monkeypatch, calls, delay=0.05)
    body = {"image_b64": _tiny_png_b64(), "idempotency_key": "race-1"}
    results = []

    def _post_thread():
        results.append(client.post("/api/image/vary",
                                   headers=headers, json=body))

    threads = [threading.Thread(target=_post_thread) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert calls == ["vary"], calls
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:200] for r in results]
    for r in results:
        assert r.status_code in (200, 409), r.text


def test_engine_failure_redacted_and_recorded(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p39fail.db")
    headers, _ = _auth(client)
    calls = []
    _install_engine(monkeypatch, calls, fail=True)
    body = {"image_b64": _tiny_png_b64(), "idempotency_key": "fail-1"}
    first = client.post("/api/image/vary", headers=headers, json=body)
    assert first.status_code == 503, first.text
    assert "leak-39" not in first.text  # engine error redacted
    again = client.post("/api/image/vary", headers=headers, json=body)
    assert again.status_code == 502, again.text  # recorded failure
    assert "not run again" in again.text
    assert "leak-39" not in again.text
    assert calls == ["vary"]  # never re-spent


# ------------------------------------------------------------------ edit

def test_edit_runs_once_instruction_scrubbed(tmp_path, monkeypatch,
                                              real_pil):
    client = _db_client(tmp_path, monkeypatch, "p39edit.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    png = _tiny_png_b64()
    # Unmapped instruction is pre-effect: burns no intent.
    body = {"image_b64": png,
            "instruction": "change the background to a beach",
            "idempotency_key": "edit-1"}
    refused = client.post("/api/image/edit", headers=headers, json=body)
    assert refused.status_code == 422, refused.text
    # Local edit claims without reservation: corrupt cap no block.
    _cap(user_id, "many")
    body["instruction"] = f'add text "hi {_LEAK}"'
    first = client.post("/api/image/edit", headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert "leak-39" not in first.text  # recipe instruction scrubbed
    again = client.post("/api/image/edit", headers=headers, json=body)
    assert again.json()["deduplicated"] is True
    assert again.json()["images"][0]["id"] == \
        first.json()["images"][0]["id"]
    _cap(user_id, None)


# ------------------------------------------------------- generate/rerun

def _install_generate_engine(monkeypatch, calls):
    import backend.image_gen.service as svc
    from backend.image_gen import reset_image_gen_for_testing
    from backend.image_gen.engines import GeneratedImage

    class _Gen:
        name = "fake-img"

        def is_available(self):
            return True

        def generate(self, prompt, _negative="", _size="1024x1024",
                     n=1, **_kwargs):
            calls.append(prompt)
            return [GeneratedImage(base64.b64decode(_tiny_png_b64()),
                                   "image/png") for _ in range(n)]

    monkeypatch.setattr(svc, "resolve_image_engine",
                        lambda _cfg: _Gen())
    reset_image_gen_for_testing()
    return reset_image_gen_for_testing


def test_generate_runs_once_recipe_scrubbed(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p39gen.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    calls = []
    reset = _install_generate_engine(monkeypatch, calls)
    try:
        body = {"prompt": f"a barn {_LEAK}", "n": 2,
                "idempotency_key": "gen-1"}
        _cap(user_id, "many")  # corrupt cap fails closed, no spend
        refused = client.post("/api/image/generate",
                              headers=headers, json=body)
        assert refused.status_code == 429, refused.text
        assert calls == []
        _cap(user_id, None)
        first = client.post("/api/image/generate",
                            headers=headers, json=body)
        assert first.status_code == 200, first.text
        assert first.json()["deduplicated"] is False
        assert len(first.json()["images"]) == 2
        assert "leak-39" not in first.text  # recipe prompt scrubbed
        again = client.post("/api/image/generate",
                            headers=headers, json=body)
        assert again.json()["deduplicated"] is True
        assert [i["id"] for i in again.json()["images"]] == \
            [i["id"] for i in first.json()["images"]]
        assert len(calls) == 1  # engine spent once for both images
    finally:
        reset()


def test_rerun_and_vary_media_run_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p39rerun.db")
    headers, _ = _auth(client)
    calls = []
    reset = _install_generate_engine(monkeypatch, calls)
    try:
        made = client.post("/api/image/generate", headers=headers,
                           json={"prompt": "a barn", "seed": 42})
        assert made.status_code == 200, made.text
        media_id = made.json()["images"][0]["id"]
        assert len(calls) == 1

        body = {"idempotency_key": "rerun-1"}
        first = client.post(f"/api/media/{media_id}/rerun",
                            headers=headers, json=body)
        assert first.status_code == 200, first.text
        assert first.json()["deduplicated"] is False
        assert first.json()["source_media_id"] == media_id
        again = client.post(f"/api/media/{media_id}/rerun",
                            headers=headers, json=body)
        assert again.json()["deduplicated"] is True
        assert again.json()["images"][0]["id"] == \
            first.json()["images"][0]["id"]
        assert len(calls) == 2  # one re-run spend, not two

        # Blank vary prompt is pre-effect: burns no intent.
        body = {"prompt": "   ", "idempotency_key": "varym-1"}
        refused = client.post(f"/api/media/{media_id}/vary",
                              headers=headers, json=body)
        assert refused.status_code == 422, refused.text
        body["prompt"] = f"a blue barn {_LEAK}"
        first = client.post(f"/api/media/{media_id}/vary",
                            headers=headers, json=body)
        assert first.status_code == 200, first.text
        assert first.json()["deduplicated"] is False
        assert "leak-39" not in first.text
        again = client.post(f"/api/media/{media_id}/vary",
                            headers=headers, json=body)
        assert again.json()["deduplicated"] is True
        assert again.json()["images"][0]["id"] == \
            first.json()["images"][0]["id"]
        assert len(calls) == 3
    finally:
        reset()


def test_reserved_keys_and_bounds_refused(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p39bounds.db")
    headers, _ = _auth(client)
    png = _tiny_png_b64()
    for path, body in (
            ("/api/image/generate",
             {"prompt": "x", "idempotency_key": "sched:x"}),
            ("/api/image/edit",
             {"image_b64": png, "instruction": "rotate 90 degrees",
              "idempotency_key": "sched:x"}),
            ("/api/media/0123456789ab/rerun",
             {"idempotency_key": "sched:x"}),
            ("/api/image/vary",
             {"image_b64": png, "strength": "s" * 100})):
        resp = client.post(path, headers=headers, json=body)
        assert resp.status_code == 422, (path, resp.text)


def test_compare_stays_unclaimed_deterministic(tmp_path, monkeypatch,
                                               real_pil):
    client = _db_client(tmp_path, monkeypatch, "p39cmp.db")
    headers, _ = _auth(client)
    png = _tiny_png_b64()
    body = {"image_b64": png, "other_b64": png,
            "idempotency_key": "cmp-1"}
    first = client.post("/api/image/compare", headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["identical_pixels"] is True
    assert "deduplicated" not in first.json()


def test_frontend_sends_intent_keys():
    image = (_ROOT / "mainfiles/frontend/js/features/image"
             / "image.js").read_text(encoding="utf-8")
    assert "idempotency_key" in image
    # Ops, generate and detail rerun/vary all key their intent.
    assert image.count("intentKey(") >= 4
    assert "compare" in image  # deterministic op stays unkeyed


def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
