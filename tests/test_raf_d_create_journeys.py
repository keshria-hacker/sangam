"""Round AF lane D: create journeys (writing/data/motion/diagrams/
media/research/poster/slides), drafts survive reload whole,
export honesty (no silent cut / empty success), plain errors.

Reproduced in real Chromium (desktop 1280 + phone 390) before
fixing:
- A slides/document edit was dirty but not recoverable by
  default (document draft recovery was opt-in sessionStorage,
  unlike default-on chat drafts) and the edit was gone after
  reload.
- Motion storyboard steps vanished on reload whenever the
  scene words were also kept (the form restore marked the
  scene dirty, and the steps restore refused a dirty scene);
  Add step also allowed more than the 12 steps a render
  accepts, so the refusal only arrived at Render.
- The media-studio "Pause for approval" tick, poster download
  size, writing word target and diagram brand/type/search
  picks reset on reload beside kept words.
- Research plan edits (search/note/skip) were lost on reload.
- Empty export/download replies were saved with a success
  message (documents/slides, research Word/PDF, data report/
  CSV, standalone diagram); a stored data report/CSV that was
  empty or not text downloaded as a 0-byte success or crashed.
- A media pipeline that used up its revisions failed with raw
  "max_revisions" jargon in the gallery.
"""
import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_document_slides_draft_recovery_default_on():
    drafts = _read("js/features/create/document_drafts.js")
    # Default-on like chat drafts: only an explicit Privacy
    # opt-out disables it; kept in localStorage so a reload
    # (and reopening Sangam) brings the edit back.
    assert "localStorage" in drafts
    assert ":preference" in drafts
    assert "'disabled'" in drafts
    # An existing opt-in session snapshot is migrated, not lost.
    assert "sessionStorage" in drafts
    # Reopening from Saved outputs lands in another workspace
    # tab; the draft belongs to the document, not the tab.
    assert "draft.id === id" in drafts
    privacy = _read("js/features/settings/privacy.js")
    assert "Documents draft recovery is on by default" in privacy


def test_motion_steps_survive_with_scene_and_cap_at_twelve():
    motion = _read("js/features/create/motion.js")
    restore = motion.split("wireExtraDraft(bodyEl, 'motion-steps'")[1]
    # Restoring the scene words must not block restoring steps.
    assert "sceneDirty ||" not in restore.split("});")[0]
    assert "stepsTouched" in motion
    # The render accepts at most 12 steps; say so at Add step /
    # before Render instead of only in the server refusal.
    assert "at most 12 storyboard steps" in motion.lower()
    add = motion.split("[data-motion-add-step]")[1].split("renderBtn")[0]
    assert "12" in add


def test_picks_beside_kept_words_survive_reload():
    studio = _read("js/features/media/studio.js")
    assert 'id="studioCheckpoint" name="studio-checkpoint"' in studio
    only = studio.split("wireFormDraft(container, 'media-studio'")[1] \
        .split("});")[0]
    assert "#studioCheckpoint" in only
    assert "#genKey" not in only

    poster = _read("js/features/design/poster-canvas.js")
    assert "wireFormDraft" in poster
    assert "[data-poster-png-scale]" in poster.split(
        "wireFormDraft(bodyEl, 'poster-download'")[1].split("});")[0]

    writing = _read("js/features/create/writing_studio.js")
    fields = writing.split("const draftFields =")[1].split(";")[0]
    assert "[data-ws-word-target]" in fields
    # The polish draft itself stays unstored (its panel promise).
    assert "[data-ws-polish-input]" not in fields

    diagrams = _read("js/features/create/diagrams.js")
    only = diagrams.split("wireFormDraft(bodyEl, 'diagram'")[1] \
        .split("});")[0]
    for field in ("[data-diag-brand]", "[data-diag-type-chooser]",
                  "[data-diag-saved-search]"):
        assert field in only
    # Brand/type options load later: re-apply the kept picks.
    assert "retryFormDraft(bodyEl)" in diagrams


def test_research_plan_edits_kept_across_reload():
    research = _read("js/features/knowledge/research.js")
    assert "research-plan:" in research
    assert "saveExtraDraft" in research
    assert "readExtraDraft" in research
    # Deciding (approve/reject) clears the kept plan edits:
    # the server now holds the decision.
    assert research.count("saveExtraDraft(planDraftKey, null)") >= 1


def test_empty_download_is_never_a_success():
    hub = _read("js/features/create/hub.js")
    assert "blob.size === 0" in hub
    research = _read("js/features/knowledge/research.js")
    assert "blob.size === 0" in research
    data = _read("js/features/create/data_analysis.js")
    assert "blob.size === 0" in data
    diagrams = _read("js/features/create/diagrams.js")
    standalone = diagrams.split("async function exportStandalone")[1] \
        .split("brandCreate")[0]
    assert "blob.size === 0" in standalone


def test_data_report_csv_empty_or_not_text_is_plain_refusal():
    from fastapi import HTTPException

    from backend.api_routes import data_analysis_routes as routes

    async def call(fn, result):
        run = SimpleNamespace(id="run-1", status="done",
                              result_json=json.dumps(result))
        original = routes._get_owned_run

        async def fake(db, run_id, user_id):
            return run

        routes._get_owned_run = fake
        try:
            return await fn("run-1", db=None,
                            user=SimpleNamespace(id="u1"))
        finally:
            routes._get_owned_run = original

    for fn, key in ((routes.download_report, "report"),
                    (routes.download_dataset, "transformed_csv")):
        for bad in ("", "   ", 42, ["a"], {"a": 1}, None):
            try:
                asyncio.run(call(fn, {key: bad}))
            except HTTPException as exc:
                assert exc.status_code == 422, (key, bad)
                assert "nothing to download" in exc.detail.lower()
            else:  # pragma: no cover - failure message below
                raise AssertionError(f"{key}={bad!r} downloaded")
        ok = asyncio.run(call(fn, {key: "a,b\n1,2\n"}))
        assert ok.body == b"a,b\n1,2\n"


def test_media_revision_limit_error_is_plain_words():
    routes = (ROOT / "mainfiles/backend/api_routes"
              / "media_jobs_routes.py").read_text(encoding="utf-8")
    assert "max_revisions ({max_revisions})" not in routes
    assert "was changed too many" in routes
