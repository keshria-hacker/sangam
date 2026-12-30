"""FIX48-D hunt — speed/performance/memory.

Groups fixed (bench before -> after, throttled VM; payloads exact):

1. First load 454,889 B gz -> 454,512 (budget 455,000 unchanged,
   488 B headroom): dead CSS only — studio-preview card/muted/
   bubble (preview renders user/reply/composer/code/badge),
   has-line-highlights/.hljs-ln block (nothing adds the class,
   no line-numbers plugin; live gutter is .code-line-number),
   #tokenDropdown (no such element), --surface-page and
   --hljs-meta/--hljs-doctag definitions (no var() consumer).
   Dynamic families (cat-/doc-/hljs-/wf-node-/hunk-/lib-risk-/
   email-badge-) and vendor-DOM .task-list-item kept.
2. Trigger list hauled/parsed/shipped every config_json whole
   plus the webhook token hash (100 triggers x 25 KB config:
   2,535,794 B payload, ~5.2 MB peak) for cards showing the
   first 50 with task[:60]. Light columns + SQL task_preview
   (60 chars, text-typed only, corrupt config previews empty);
   config omitted, not truncated — toggle/edit load the chosen
   trigger whole from detail first, so a preview can never be
   PUT back over the stored task. After: 38,694 B, ~291 KB peak.
3. Integration list hauled every secret ciphertext into memory
   to answer secret_set (100 x 20 KB: ~2.2 MB peak for a
   24,298 B payload). Boolean computed in SQL; payload
   byte-identical, peak ~176 KB.
4. Studio generation poll was the lone unconditional media-job
   poller (media/motion already conditional): every 3 s it
   re-downloaded and re-rendered the whole job. ETag/304 now:
   unchanged tick is 0 B with no DOM rewrite.
5. Devices pairing poll (3 s live / 15 s idle) rebuilt both
   lists + listeners on every identical answer, dropping focus
   from Approve/Revoke. Render fingerprints over the shown
   fields skip identical rebuilds.
6. Voice announced-approvals set bounded at 512 (telling-spoken
   precedent); the approval card remains the backstop.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

from tests.route_request import empty_request

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles/frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
if str(_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tests"))

from test_fix36_perf import _db, _user  # noqa: E402
from test_fix43_speed import _first_load  # noqa: E402


def test_first_load_dead_css_trimmed():
    total, _names = _first_load()
    assert total <= 455_000, total  # budget unchanged, never raised
    # P51B89-A: exact pin is canonical in fix17 (seam re-pins);
    # this duplicate keeps the durable budget invariant only.
    css = (_FE / "css/style.css").read_text(encoding="utf-8")
    # RAM-F: studio preview deferred to surfaces; live families
    # are checked across both sheets, dead in neither.
    both = css + (_FE / "css/surfaces.css").read_text(encoding="utf-8")
    for dead in (".studio-preview-card", ".studio-preview-muted",
                 ".studio-preview-bubble", "has-line-highlights",
                 ".hljs-ln", "#tokenDropdown", "--surface-page:",
                 "--hljs-meta:", "--hljs-doctag:"):
        assert dead not in both, dead
    # Live preview/gutter/dynamic families stay.
    for live in (".studio-preview-reply", ".studio-preview-user",
                 ".studio-preview-code", ".code-line-number",
                 ".task-list-item", ".hljs-keyword", ".wf-node"):
        assert live in both, live
    assert css.count("{") == css.count("}")


def test_trigger_and_integration_lists_light():
    Session = _db()

    async def run():
        async with Session() as db:
            u = _user(db)
            from backend.automation_integration_models import (
                AutomationIntegration,
            )
            from backend.run_guardrails import RunTrigger

            for i in range(20):
                db.add(RunTrigger(
                    id=f"t{i}", user_id="u1", name=f"Trig {i}",
                    kind="api", target_kind="agent_task",
                    config_json=json.dumps(
                        {"task": "x" * 20_000, "model": "m"}),
                    webhook_token_hash="h" * 64 if i == 0 else None))
            db.add(RunTrigger(
                id="corrupt", user_id="u1", name="Corrupt", kind="api",
                target_kind="agent_task", config_json="{not json"))
            db.add(RunTrigger(
                id="numtask", user_id="u1", name="Num", kind="api",
                target_kind="agent_task",
                config_json=json.dumps({"task": 42})))
            db.add(RunTrigger(
                id="foreign", user_id="u2", name="Foreign", kind="api",
                target_kind="agent_task",
                config_json=json.dumps({"task": "z" * 20_000})))
            db.add(AutomationIntegration(
                id="i-set", user_id="u1", type="webhook_out",
                name="Set", target="https://example.invalid/hook",
                secret_encrypted=b"s" * 20_000, enabled=True))
            db.add(AutomationIntegration(
                id="i-empty", user_id="u1", type="webhook_out",
                name="Empty", target="", secret_encrypted=b"",
                enabled=True))
            db.add(AutomationIntegration(
                id="i-none", user_id="u1", type="slack", name="None",
                target="#x", secret_encrypted=None, enabled=False))
            db.add(AutomationIntegration(
                id="i-foreign", user_id="u2", type="slack",
                name="Foreign", target="#y",
                secret_encrypted=b"s" * 20_000, enabled=True))
            await db.commit()

            from backend.api_routes.automation_integrations_routes import (
                list_integrations,
            )
            from backend.api_routes.run_guardrails_routes import (
                get_trigger,
                list_triggers,
            )

            out = await list_triggers(db=db, user=u)
            rows = {r["id"]: r for r in out["triggers"]}
            assert "foreign" not in rows
            assert len(rows) == 22
            # Whole configs no longer ride the list.
            assert len(json.dumps(out).encode()) < 20_000
            assert "config" not in rows["t0"]
            assert rows["t0"]["task_preview"] == "x" * 60
            assert rows["t0"]["webhook_token_set"] is True
            assert rows["t1"]["webhook_token_set"] is False
            # Corrupt / non-text task previews empty, never crash.
            assert rows["corrupt"]["task_preview"] == ""
            assert rows["numtask"]["task_preview"] == ""
            # Detail still whole (toggle/edit load it first).
            detail = await get_trigger("t0", db=db, user=u)
            assert detail["config"]["task"] == "x" * 20_000
            assert detail["config"]["model"] == "m"

            ints = await list_integrations(request=empty_request(), db=db, user=u)
            by_id = {r["id"]: r for r in ints["integrations"]}
            assert set(by_id) == {"i-set", "i-empty", "i-none"}
            assert by_id["i-set"]["secret_set"] is True
            assert by_id["i-empty"]["secret_set"] is False
            assert by_id["i-none"]["secret_set"] is False
            assert by_id["i-set"]["target"] == \
                "https://example.invalid/hook"

    asyncio.run(run())
    # Frontend: cards read the preview; toggle/edit fetch detail.
    ui = (_FE / "js/features/automations/ui.js").read_text(
        encoding="utf-8")
    assert "t.task_preview" in ui
    assert "agent task: ${(t.config?.task" not in ui  # card reads preview;
    # the edit form still reads whole config from detail
    assert ui.count("`/run-triggers/${encodeURIComponent(id)}`") >= 3


def test_studio_poll_conditional_devices_fingerprint_voice_bound():
    studio = (_FE / "js/features/media/studio.js").read_text(
        encoding="utf-8")
    # The generation poll sends its validator and honours 304.
    assert "genEtag" in studio
    assert "res.status === 304" in studio
    devices = (_FE / "js/features/settings/devices.js").read_text(
        encoding="utf-8")
    assert "lastPairingsRender" in devices
    assert "lastPairedRender" in devices
    assert "signature === lastPairingsRender" in devices
    assert "signature === lastPairedRender" in devices
    voice = (_FE / "js/features/voice/session.js").read_text(
        encoding="utf-8")
    assert "announcedApprovals.size > 512" in voice

    # Backend half of the studio poll: unchanged job -> 304/0 B
    # even with a large result; changed validator -> whole body.
    Session = _db()

    async def run():
        async with Session() as db:
            u = _user(db)
            from backend.models import MediaJob

            db.add(MediaJob(
                id="mj0000000001", user_id="u1", kind="music",
                status="running", input_json='{"prompt": "p"}',
                result_json=json.dumps(
                    {"provider_status": "working",
                     "blob": "w" * 200_000})))
            await db.commit()
            from backend.api_routes.media_jobs_routes import get_media_job

            def req(etag=None):
                headers = ({"x-sangam-if-none-match": etag}
                           if etag else {})
                return SimpleNamespace(headers=headers)

            first = await get_media_job(
                "mj0000000001", request=req(), db=db, user=u)
            assert first.status_code == 200
            assert len(first.body) > 200_000
            again = await get_media_job(
                "mj0000000001", request=req(first.headers["etag"]),
                db=db, user=u)
            assert again.status_code == 304
            assert again.body == b""

    asyncio.run(run())
