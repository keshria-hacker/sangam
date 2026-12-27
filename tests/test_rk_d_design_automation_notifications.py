"""Round K lane D: design customisation, automation builder,
notifications.

Real-Chromium evidence (desktop 1280 + phone 390, isolated backend):
theme/accent/colour-vision apply everywhere and persist, settings
search lands in the one place, AI draft with no model refuses
honestly, templates/automations start off, delete+Undo works, the
toast countdown line is typed and pauses. Five genuine defects were
reproduced and fixed:

1. The Email step offered Draft-or-send but no confirm tick existed
   anywhere in the UI, so send mode could never be saved except by
   hand-editing JSON — while the step text promised a tick.
2. A manual Run-now automation notification claimed it was "the
   scheduled automation"; the auto-disable alert said "Scheduled
   task ... auto-disabled" in jargon.
3. A workflow needs-attention notification with an error repeated
   "Open the run..." twice.
4. Notifications said "Open the run" but had no way to open anything;
   recent workflow runs showed the raw ``awaiting_input`` status, a
   hint naming a "Runs" button that is really "Activity", and rows
   that could not be opened.
5. After typing a custom accent colour, the Soft / Text-on-accent /
   Contrast readout kept showing the previous colour's values until
   the page was reopened (lazy apply landed after the readout read).
"""
import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

FRONTEND = ROOT / "mainfiles/frontend"
WORKFLOWS_JS = (FRONTEND / "js/features/workflows/workflows.js").read_text(
    encoding="utf-8")
NOTIFICATIONS_JS = (
    FRONTEND / "js/features/notifications/notifications.js").read_text(
    encoding="utf-8")
THEME_TOKENS_JS = (
    FRONTEND / "js/features/settings/theme_tokens.js").read_text(
    encoding="utf-8")


def _capture(monkeypatch):
    from backend import notifications

    seen = {}

    async def fake_record(db, user_id, **kwargs):
        seen.update(kwargs)
        return None

    monkeypatch.setattr(notifications, "record_notification", fake_record)
    return notifications, seen


def test_manual_automation_notification_never_claims_scheduled(monkeypatch):
    notifications, seen = _capture(monkeypatch)
    auto = SimpleNamespace(id="a1", name="Ping", user_id="u1")
    asyncio.run(notifications.record_automation_notification(
        None, auto, run_id="r1", ok=True))
    assert seen["body"] == "The automation 'Ping' completed."
    asyncio.run(notifications.record_automation_notification(
        None, auto, run_id="r2", ok=False, detail=""))
    assert seen["body"].startswith("The automation 'Ping' failed.")
    assert "scheduled" not in seen["body"]


def test_workflow_attention_notification_says_open_once(monkeypatch):
    notifications, seen = _capture(monkeypatch)
    run = SimpleNamespace(
        id="r1", workflow_id="w1", user_id="u1",
        status="awaiting_input",
        error="Step 'approve' is waiting for your answer.")
    asyncio.run(notifications.record_workflow_run_notification(
        None, run, "Approve, then save"))
    assert seen["body"].count("Open the run") == 1
    assert "waiting for your answer" in seen["body"]


def test_email_step_has_a_real_confirm_tick():
    from backend.graph_canvas import NODE_CATALOG

    email = next(n for n in NODE_CATALOG if n["type"] == "email")
    fields = {f["name"]: f for f in email["fields"]}
    assert fields["confirm_send"]["kind"] == "checkbox"
    assert fields["confirm_send"]["default"] is False
    assert "send this email by itself" in fields["confirm_send"]["label"]
    assert "advanced settings" not in email["description"]
    # The canvas renderer must render and store the tick as a boolean,
    # or the backend's `confirm_send is True` gate can never pass.
    assert "f.kind === 'checkbox'" in WORKFLOWS_JS
    assert "metaField?.kind === 'checkbox' ? field.checked" in WORKFLOWS_JS
    assert "confirm_send: false" in WORKFLOWS_JS


def test_email_send_still_refused_without_the_tick():
    from backend.workflows import WorkflowError, validate_definition

    definition = {"nodes": [{
        "id": "email", "type": "email",
        "config": {"to": "boss@example.com", "subject": "Hi",
                   "body": "Hello", "mode": "send"}}], "edges": []}
    try:
        validate_definition(definition)
    except WorkflowError as exc:
        assert "Confirm that clearly" in str(exc)
    else:  # pragma: no cover - the refusal is the point
        raise AssertionError("send without confirm_send must refuse")
    definition["nodes"][0]["config"]["confirm_send"] = True
    validate_definition(definition)  # ticked: saves


def test_notifications_can_open_their_workflow_or_automation():
    # RP-C widened Open to every recorded kind (chat, calendar,
    # backup, agent run too); workflow/automation still land in
    # Work on their own sections.
    assert "workflow: ['work', 'workflows', 'Open workflow']" \
        in NOTIFICATIONS_JS
    assert "automation: ['work', 'automations', 'Open automation']" \
        in NOTIFICATIONS_JS
    assert "showToolSection(openTarget[0], openTarget[1])" \
        in NOTIFICATIONS_JS


def test_recent_runs_plain_words_and_openable():
    assert "awaiting_input: 'waiting for your answer'" in WORKFLOWS_JS
    assert "escapeHtml(r.status)" not in WORKFLOWS_JS
    assert "open a workflow’s Runs" not in WORKFLOWS_JS
    assert "wf-recent-open" in WORKFLOWS_JS
    assert "Waiting at step" in WORKFLOWS_JS
    assert "Blocked on" not in WORKFLOWS_JS
    routes = (ROOT / "mainfiles/backend/api_routes"
              / "workflows_routes.py").read_text(encoding="utf-8")
    assert '"workflow_id": workflow_id' in routes


def test_accent_readout_refreshes_after_lazy_apply():
    # Both the picker and the typed-colour path re-read the derived
    # values once the lazy module has applied the new colour.
    assert THEME_TOKENS_JS.count(
        "requestAnimationFrame(() => { updateWarnings(); renderAccent(); })") == 2
    assert THEME_TOKENS_JS.count(
        "setTimeout(() => { updateWarnings(); renderAccent(); }, 350)") == 2
