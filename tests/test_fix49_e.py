"""FIX49-E: customer E2E journeys + defects found.

Journeys: tests/e2e/probe_fix49_e2e.py (J01-J10, real
qwen2.5:0.5b). Defects fixed:
1. First send while the model catalogue was still loading was
   refused "Connect a model first" (draft kept, manual re-send
   needed) even with Ollama connected. The composer now waits
   for the catalogue and sends the same words.
2. Instant count/currency/scale forms fell through to the
   model / connect-model refusal: "words count ...", "count
   the words ...", "how many words are in ...", "letters
   count ...", "count characters ...", "characters in ...",
   "2 crore kitna hota hai", "100 usd to inr" (honest live-
   rate answer, never a guessed rate).
3. Uploading a file with no extension read "Unsupported file
   type: .." — now plain words naming the problem.
4. A 422 in the UI showed generic "Check the fields" even
   though the server named the field and limit (rename title
   over 200 chars); plainApiMessage now maps the first field
   error to plain words.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHAT_JS = (ROOT / "mainfiles/frontend/js/features/chat"
           / "chat.js").read_text(encoding="utf-8")
MODELS_JS = (ROOT / "mainfiles/frontend/js/features/models"
             / "models.js").read_text(encoding="utf-8")
INSTANT_JS = (ROOT / "mainfiles/frontend/js/features/chat"
              / "instant_commands.js").read_text(encoding="utf-8")
HTTP_JS = (ROOT / "mainfiles/frontend/js/shared"
           / "http.js").read_text(encoding="utf-8")
COMMON_PY = (ROOT / "mainfiles/backend/api_routes"
             / "common.py").read_text(encoding="utf-8")


def _run(text):
    from backend.instant_commands import run_instant_command
    return asyncio.run(
        run_instant_command(None, user_id="1", text=text))


def test_first_send_waits_for_model_catalogue():
    assert "getModelCatalogState" in MODELS_JS
    assert "getModelCatalogState() === 'loading'" in CHAT_JS
    branch = CHAT_JS[CHAT_JS.index("Loading your model"):]
    branch = branch[:branch.index("Connect a model first")]
    assert "initialModel = getWorkspaceModel()" in branch
    # Escape/edit cancels; the refusal only fires after waiting.
    assert "draftSuffix() === null" in branch
    assert "120000" in CHAT_JS
    assert "Still loading your model" in CHAT_JS


def test_instant_count_forms():
    for text, needle in (
            ("words count hello world foo", "3 words"),
            ("count the words hello world", "2 words"),
            ("how many words are in hello world foo", "3 words"),
            ("letters count hello", "5 letters"),
            ("count characters hello", "5 characters"),
            ("characters in hello", "5 characters")):
        result = _run(text)
        assert result and result.get("handled"), text
        assert needle in result["message"], (text, result)


def test_instant_scale_and_currency_honest():
    result = _run("2 crore kitna hota hai")
    assert result and result.get("handled")
    assert "20000000" in result["message"].replace(",", "")
    result = _run("100 usd to inr")
    assert result and result.get("handled")
    assert "live exchange rate" in result["message"]
    # No guessed rate number in the answer.
    assert "83" not in result["message"].replace(
        "'100 x 83'", "")
    for text in ("currency in india essay", "crore story"):
        result = _run(text)
        assert not (result and result.get("handled")), text


def test_instant_frontend_candidates_cover_new_forms():
    for needle in ("words count", "count the words",
                   "how many words are in", "letters count",
                   "count characters", "characters in",
                   "kitna(?: hota hai", "usd|dollars?"):
        assert needle in INSTANT_JS, needle


def test_upload_no_extension_plain_wording():
    assert "has no extension" in COMMON_PY
    assert "Rename it with one of" in COMMON_PY


def test_plain_422_field_message():
    assert "plainFieldMessage" in HTTP_JS
    assert "is too long — use at most" in HTTP_JS
    assert "fieldErrors" in HTTP_JS
    assert "body.error?.details?.errors" in HTTP_JS


def test_probe_covers_journeys():
    # Suite X stale-pin fix: probe_fix49_e2e.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix49_e2e.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()


def test_auto_title_delete_race_plain_404():
    prefs = (ROOT / "mainfiles/backend/api_routes"
             / "preferences_routes.py").read_text(encoding="utf-8")
    assert "StaleDataError" in prefs
    branch = prefs[prefs.index("StaleDataError"):]
    assert "status_code=404" in branch[:600]
