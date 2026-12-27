"""Round AE lane D: create journeys, drafts survive reload whole.

Reproduced in real Chromium (desktop 1280 + phone 390) before
fixing: beside kept words, the research depth (Deep) and
screenshot switch, data fill/claim column picks (city/area),
media-studio kind/gen-kind/model/service address, image
size/ops prompt/vary/upscale, and diagram box/arrow/brand/
import-format words all reset on reload. The provider keys in
the same forms were correctly never stored. A form draft over
its keep limit was deleted silently with no warning. The
multi-step media gallery showed only the first part of a long
result text with no way to read the rest (the one-job gallery
already offers the full text).
"""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_helper_radio_pending_select_and_too_large_honesty():
    helper = _read("js/shared/inline_editor_back.js")
    # Radio groups keep the checked value, restore by checking.
    assert "el.type === 'radio'" in helper
    assert "defaultChecked" in helper
    # A pick whose options load later (data columns, image
    # style/model, local-edit operation) is held pending and
    # re-applied when the options arrive, not dropped.
    assert "export function retryFormDraft" in helper
    assert "pending" in helper
    # Clearing a prefilled field is a kept change, not a
    # resurrection of the default on reload.
    assert "value !== ''" not in helper.split(
        "function saveFormDraft")[1].split("function restoreFormDraft")[0]
    # Over the keep limit (or storage full) is said plainly,
    # once per change of state, never a silent delete.
    assert "too large to keep on this device" in helper
    # Passwords/files are still never stored.
    assert "'password', 'file', 'hidden'" in helper


def test_research_depth_and_screenshot_pick_kept():
    research = _read("js/features/knowledge/research.js")
    only = research.split("wireFormDraft(form, 'research'")[1] \
        .split("});")[0]
    assert 'input[name="research-depth"]' in only
    assert "[data-pixel-read]" in only


def test_data_column_picks_kept():
    data = _read("js/features/create/data_analysis.js")
    assert 'id="daFillColumn" name="fill-column"' in data
    assert 'id="daClaimColumn" name="claim-column"' in data
    fields = data.split("const draftFields =")[1].split(";")[0]
    assert "#daFillColumn" in fields and "#daClaimColumn" in fields
    # Options only exist after Load: re-apply the kept picks then.
    assert "retryFormDraft(container)" in data


def test_media_studio_kind_model_service_kept_key_never():
    studio = _read("js/features/media/studio.js")
    for name in ('id="studioKind" name="studio-kind"',
                 'id="genKind" name="gen-kind"',
                 'id="genModel" name="gen-model"',
                 'id="genBaseUrl" name="gen-base-url"'):
        assert name in studio
    only = studio.split("wireFormDraft(container, 'media-studio'")[1] \
        .split("});")[0]
    for field in ("#studioKind", "#genKind", "#genModel", "#genBaseUrl"):
        assert field in only
    assert "#genKey" not in only
    assert 'id="genKey"' in studio and 'type="password"' in studio
    # Restored music kind shows the lyrics box again.
    assert "genLyrics').hidden" in studio.split(
        "wireFormDraft(container, 'media-studio'")[1].split("});")[0]


def test_media_local_edit_and_link_words_kept():
    media = _read("js/features/media/media.js")
    assert "wireFormDraft(panel, 'media-local-edit'" in media
    assert "wireFormDraft(panel, 'media-ref2'" in media
    assert "retryFormDraft(panel)" in media


def test_image_picks_and_ops_words_kept_key_never():
    image = _read("js/features/image/image.js")
    only = image.split("wireFormDraft(bodyEl,")[1].split("});")[0]
    for field in ("#studioPrompt", "#studioEngine", "#studioStyle",
                  "#studioSize", "#studioOpenRouterModel",
                  "#opsPrompt", "#opsVaryStrength", "#opsUpscaleFactor"):
        assert field in only
    assert "#studioOpenRouterKey" not in only
    # Style/model options arrive later: re-apply kept picks then.
    assert image.count("retryFormDraft(bodyEl)") >= 2
    # Restore runs inside wireFormDraft and refreshes the
    # generation controls, so it must wire after canGenerate
    # exists (measured: "Cannot access 'canGenerate' before
    # initialization" left the whole Image section unloaded).
    assert image.index("const canGenerate") < \
        image.index("wireFormDraft(bodyEl,")


def test_diagram_builder_brand_import_words_kept():
    diagrams = _read("js/features/create/diagrams.js")
    only = diagrams.split("wireFormDraft(bodyEl, 'diagram'")[1] \
        .split("});")[0]
    for field in ("[data-diag-box]", "[data-diag-from]",
                  "[data-diag-to]", "[data-diag-brand-name]",
                  "[data-diag-brand-accent]",
                  "[data-diag-import-format]"):
        assert field in only
    # Adding a box clears its input; the kept draft must follow,
    # or the already-added name resurrects on reload.
    add_box = diagrams.split("[data-diag-add-box]")[1] \
        .split("[data-diag-add-arrow]")[0]
    assert add_box.index("input.value = ''") < \
        add_box.index("syncFormDraft(bodyEl)")


def test_studio_gallery_long_text_readable_whole():
    studio = _read("js/features/media/studio.js")
    assert "data-studio-result-text" in studio
    assert "studio-full-text-btn" in studio
    assert "See the full text" in studio
    assert "text_truncated" in studio
