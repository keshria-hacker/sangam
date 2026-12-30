"""Q1-CALM: quality/access/usability refinement pins.

Verification defects (Chromium, fresh no-provider + mock):
1. The no-provider state repeated the same refusal five times
   (setup panel, hero card, model chip, placeholder, toast — plus
   the provider notice/offline line inside the composer) and grew
   the composer 131px -> 167px; the composer was fully disabled,
   so a beginner could not type or save a draft before connecting.
2. The agent transcript showed developer depth in the main flow
   ("Tools selected … relevance: create_note=0.51", raw JSON tool
   arguments/results, chat tool cards rendered <details open>).
3. Strip-approve once, then "Agent run failed: network error":
   the strip claimed the durable approval row, the waking loop's
   repeat transition rolled back its session, expiring the user
   row; the next sync `user.id` read raised MissingGreenlet and
   tore down the SSE stream. Inline buttons also stayed live.

Behaviour is proven by the Chromium probe in the batch record;
these pins stop regression.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


# ---------------------------------------------------------- defect 1
def test_composer_never_disabled_for_no_model():
    chat = _read("js/features/chat/chat.js")
    assert "NO_MODEL_MESSAGE" not in chat
    assert "updateComposerNoModelState" not in chat
    # Send stays clickable; handleSend explains and keeps the draft.
    assert "elements.sendBtn.disabled = getChatHistoryLoad().status !== 'ready' || needsLatestHistory();" in chat
    assert "Connect a model first" in chat
    assert "Your draft is saved" in chat
    models = _read("js/features/models/models.js")
    assert "sendBtn.disabled = true" not in models


def test_one_calm_no_model_message():
    models = _read("js/features/models/models.js")
    # Neutral chip label, no toast repetition, hero only when it is
    # the one message (setup settled, no banner/panel showing).
    assert "clearSelectedModel('No model yet', '')" in models
    assert "No models available" not in models
    assert "export function syncOnboardingHint()" in models
    assert "sangam:setup-settled" in models
    setup = _read("js/features/setup/setup.js")
    assert "notes, documents and automations already work without AI" in setup
    assert setup.count("sangam:setup-settled") >= 3
    chat = _read("js/features/chat/chat.js")
    # Offline line stays silent with zero models (setup/hero owns
    # it; it also grew the composer past 131px).
    assert "getModels().length === 0 ? null : offlineBoundaryText(" in chat


# ---------------------------------------------------------- defect 2
def test_transcript_plain_first_detail_one_click_deeper():
    runlog = _read("js/shared/runlog.js")
    assert "Chose the tools for this step" in runlog
    assert "text.startsWith('Tools selected for this turn')" in runlog
    assert "plainToolSubject(step.tool_args)" in runlog
    assert "See details" in runlog
    # Raw args no longer ride in the visible tool line.
    assert '<span class="rl-args">${escapeHtml(text.slice(0, 160))}</span>' not in runlog
    message_view = _read("js/features/chat/message_view.js")
    # Tool cards render collapsed; the literal may appear in
    # comments (P51B85-B thinking toggle note), never in code.
    code = "\n".join(
        line for line in message_view.splitlines()
        if not line.lstrip().startswith("//"))
    assert "<details open>" not in code
    assert "toolEl.innerHTML = `<details>" in message_view
    utils = _read("js/shared/utils.js")
    assert "export function plainToolSubject(args)" in utils
    strip = _read("js/features/approvals/strip.js")
    assert "plainToolSubject(item.args_preview)" in strip
    assert "escapeHtml(item.args_preview)" not in strip


# ---------------------------------------------------------- defect 3
def test_inline_card_closes_when_decided_elsewhere():
    runlog = _read("js/shared/runlog.js")
    assert "onLiveEvent" in runlog
    assert "event.approval_id !== step.approval_id" in runlog
    routes = (ROOT / "mainfiles/backend/api_routes/code_agent_routes.py").read_text(
        encoding="utf-8")
    # Inline approve claims the durable row + notifies subscribers,
    # so the strip stops asking (one decision, either surface).
    assert "transition_approval_row(" in routes
    assert 'decision="approved" if payload.approved else "denied"' in routes
    # Streams capture the id before any session expiry can bite.
    assert routes.count("user_id = user.id") == 2


def test_lost_approval_race_does_not_expire_session(tmp_path, monkeypatch):
    """Strip claims first; the waking loop's repeat transition must
    leave already-loaded rows readable (the network-error root)."""
    import backend.models  # noqa: F401
    from backend import hooks
    from backend.config import settings
    from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing
    from backend.models import User

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/q1.db")
    reset_engine_for_testing()

    async def _probe():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with AsyncSessionLocal() as db:
            db.add(User(id="user-q1", username="q1_name",
                        password_salt="00", password_hash="x"))
            await db.commit()
            assert await hooks.record_approval_row(
                db, "appr-q1", "create_note", {"title": "x"})
            user = await db.get(User, "user-q1")
            assert user.id == "user-q1"
            # The strip (another session) claims the row first.
            async with AsyncSessionLocal() as other:
                assert await hooks.transition_approval_row(
                    other, "appr-q1", "approved")
            # The waking loop repeats the transition and loses.
            assert not await hooks.transition_approval_row(
                db, "appr-q1", "approved")
            # Sync read of the loaded row: raised MissingGreenlet
            # before Q1 (rollback expired it), killing the stream.
            return user.id

    assert asyncio.run(_probe()) == "user-q1"
