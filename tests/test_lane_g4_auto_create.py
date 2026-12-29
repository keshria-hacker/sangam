"""Lane G4 (automation builder + code/design/media journeys).

Defects reproduced in a real browser (desktop + 390px, no model and
mock model) at base dde940aec:

1. Image "Make bigger" promised a plain on-device resize, but with
   no image engine it refused demanding an engine — the local
   Pillow fallback was unreachable for the no-model user.
2. Image Describe / Generate with no model/engine returned 503 with
   a plain next step, but the web UI deliberately never shows 5xx
   detail, so users saw "Sangam is not ready for that yet. Try
   again in a moment." Missing setup is now a plain 422.
3. Design preview kept its empty-state words above the finished
   preview; an example click only filled the brief silently.
4. Code Run on the empty editor created an empty hello.py and said
   "Finished (exit code 0)"; a failed run said only "Finished
   (exit code 1)"; stale output survived a "Could not run"; the
   cost estimate said "No provider fits: No usable candidates
   were supplied..".
5. Automation cards showed raw action codes and "1 runs"; media
   gallery showed raw kind codes ("tts"), an "Error:" prefix, and
   truncated the honest failure message mid-sentence at 200 chars.
"""
from __future__ import annotations

import base64
import io
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend" / "js"


def _read(rel: str) -> str:
    return (FE / rel).read_text(encoding="utf-8")


# 8x8 PNG (same fixture shape as batch7).
_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAEklEQVR4nGP8"
    "z4AdMOEQH6QSAM1BAQ/oQeJvAAAAAElFTkSuQmCC")


def test_upscale_without_any_engine_is_labelled_local_resize(monkeypatch, real_pil):
    from backend import image_ops

    monkeypatch.setattr(image_ops, "get_engine", lambda: None)
    images, method = image_ops.upscale(_PNG, factor=2.0)
    assert method == "local resize, not AI upscaling"
    assert real_pil.open(io.BytesIO(images[0].data)).size == (16, 16)


def test_upscale_route_never_refuses_for_lacking_an_engine():
    src = (ROOT / "mainfiles/backend/api_routes/image_routes.py").read_text(
        encoding="utf-8")
    route = src.split('"/image/upscale"')[1].split("@router.post")[0]
    assert "never refused for lacking an engine" in route
    assert "raise HTTPException" not in route


def test_missing_model_or_engine_is_plain_422_not_masked_503():
    src = (ROOT / "mainfiles/backend/api_routes/image_routes.py").read_text(
        encoding="utf-8")
    assert "No model is connected yet, so this picture cannot" in src
    # The two no-engine generate/rerun refusals and the three
    # describe refusals are 422; provider failures stay 503.
    assert src.count("missing setup is 422") == 2
    describe = src.split('"/image/describe"')[1].split("@router.post")[0]
    assert "status_code=503" not in describe
    assert describe.count("status_code=422") == 3


def test_design_preview_empty_state_hides_and_example_explains():
    src = _read("features/design/design-studio.js")
    assert "emptyEl.hidden = hasContent" in src
    assert "Example brief filled in. Press Generate" in src


def test_code_run_empty_plain_errors_and_estimate():
    src = _read("features/code-agent/code-agent.js")
    assert "Write some code first" in src
    assert "Finished — no errors" in src
    assert "Your code hit an error" in src
    assert "humanOut.textContent = ''" in src
    assert "No provider fits: ${" not in src
    assert "No model is connected yet, so there is no cost" in src


def test_automation_and_media_cards_use_plain_labels():
    auto = _read("features/automations/ui.js")
    assert "actionLabel(a.action)" in auto
    assert "plural(a.total_runs || 0, 'run')" in auto
    assert "${escapeHtml(a.action)}" not in auto
    media = _read("features/media/media.js")
    assert "kindLabel(j.kind)" in media
    assert "Error: ${escapeHtml(errorText.slice(0, 600))}" in media
    assert "errorText.slice(0, 600)" in media
    studio = _read("features/media/studio.js")
    assert "kindLabel(j.kind)" in studio
