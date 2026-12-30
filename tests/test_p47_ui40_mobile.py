"""P47-UI40: chat parity continuation (truncated Continue, honest
duration chip, stop feedback, quiet message actions) + unseen-state
sweep (Models/Inspector/Home) + message-actions setting + mobile
poll backoff. Static pins in rounds 17-39 style; behaviour
probe-verified."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


CHAT = _read("js/features/chat/chat.js")
VIEW = _read("js/features/chat/message_view.js")
MODELS = _read("js/features/models/models.js")
INSPECTOR = _read("js/features/inspector/inspector.js")
HOME = _read("js/features/home/home.js")
STRIP = _read("js/features/approvals/strip.js")
CSS = _read("css/style.css")
SCHEMA_JS = _read("js/shared/settings_schema.js")
CORE = _read("js/shared/settings_core.js")
BACKEND = (ROOT / "mainfiles/backend/schema_migration.py").read_text(encoding="utf-8")
SCHEMAS = (ROOT / "mainfiles/backend/schemas.py").read_text(encoding="utf-8")
STREAM = (ROOT / "mainfiles/backend/api_routes/chat_stream_routes.py").read_text(encoding="utf-8")


def test_truncated_reply_is_labelled_and_continuable():
    # Backend flagged generation.truncated since SG-0246; the chat
    # surface never showed it, so a length-cut reply read as complete.
    assert "msg.generation?.truncated" in VIEW
    assert "Stopped at the length limit" in VIEW
    assert "continue-reply-btn" in VIEW


def test_continue_truncated_replaces_saved_reply_not_duplicates():
    # Resume + replace together, guarded by the stored prefix.
    assert "resumeResponse: response" in CHAT
    assert "replaceResponse" in CHAT.split("function continueResponse")[1].split("function runGeneration")[0]
    assert "or self.resume_prefix" not in SCHEMAS
    assert "resume_prefix != (response.content or \"\")" in STREAM


def test_duration_chip_counts_thinking_not_writing():
    # "Thought for Xs" used total generation time incl. writing.
    assert "firstTokenAt" in CHAT
    assert "thinkSeconds" in CHAT
    assert "setThinkingPhase(typingNode, 'done', elapsedSec)" not in CHAT


def test_stop_gives_immediate_feedback():
    assert "Stopping…" in CHAT
    assert "stopBtn.disabled = true" in CHAT.split("function stopGeneration")[1].split("}")[0] or \
        "elements.stopBtn.disabled = true" in CHAT


def test_message_actions_quiet_by_default_and_setting():
    assert "messageActionsVisibility" in SCHEMA_JS
    assert '"messageActionsVisibility"' in CORE
    assert '"messageActionsVisibility"' in BACKEND
    assert "data-message-actions" in CSS


def test_models_provider_refresh_failure_keeps_shown_providers():
    # A failed /providers refresh wiped the known list to [].
    assert "setProviders([])" not in MODELS
    assert "may be out of date" in MODELS
    # Malformed provider rows must not crash the pulse/list.
    assert "Array.isArray(providers)" in MODELS
    assert "typeof p?.id === 'string'" in MODELS or "p && typeof p.id" in MODELS


def test_inspector_live_runs_and_ledger_keep_shown_on_failure():
    assert "data-insp-runs-stale" in INSPECTOR
    assert "data-proof-stale" in INSPECTOR
    assert "Array.isArray(data.runs)" in INSPECTOR
    assert "Array.isArray(ledger.claims)" in INSPECTOR
    assert "blob.size === 0" in INSPECTOR


def test_home_malformed_rows_do_not_stick_loading():
    assert "c && typeof c === 'object'" in HOME
    assert "x && typeof x === 'object'" in HOME


def test_approvals_fallback_poll_backs_off_when_empty():
    # Live events push instantly; the fallback poll on a phone was
    # 4 req/min forever even with nothing pending.
    assert "POLL_EMPTY_MS" in STRIP
    assert "schedulePoll" in STRIP


def test_mobile_targets_for_new_surfaces():
    # Inspector/Home/Models rows and retry buttons floor at 44px on
    # coarse pointers.
    assert ".insp-ev-item" in CSS
    assert "@media (pointer:coarse)" in CSS.replace(" ", "") or "@media (pointer: coarse)" in CSS


def test_resume_plus_replace_schema_contract():
    import sys
    sys.path.insert(0, str(ROOT / "mainfiles"))
    from backend.schemas import ChatStreamRequest
    ok = ChatStreamRequest(
        model="mock::m", chat_id="abc123abc123", regenerate=True,
        replace_response_id="def456def456", resume_prefix="partial",
        messages=[{"role": "user", "content": "hi"}])
    assert ok.resume_prefix == "partial"
    try:
        ChatStreamRequest(
            model="mock::m", chat_id="abc123abc123", regenerate=False,
            replace_response_id="def456def456", resume_prefix="partial",
            messages=[{"role": "user", "content": "hi"}])
    except Exception:
        pass
    else:
        raise AssertionError("replace without regenerate must stay refused")
